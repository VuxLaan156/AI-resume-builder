"""Check cited sources and assemble printable content from the owner's records."""

import re
from dataclasses import dataclass
from uuid import UUID

import requests
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.documents import Document, DocumentChunk
from ..models.profile import Profile
from ..schemas.candidate_matching import CandidateEvidence
from ..schemas.resumes import PersonalInformation, ResumeContent
from .candidate_matching import MatchContext, profile_sources
from .errors import MissingResumeData, ResumeGenerationError, ResumeGenerationTimeout
from .prompts.resume import ResumeDraft
from .prompts.resume_validation import Review, build_review_prompt
from .structured_response import structured_response


@dataclass(frozen=True)
class ValidatedResume:
    content: ResumeContent
    # Paths refer to summary sentences, skills and bullets in display order.
    citations: dict[str, list[str]]
    evidence: dict[str, CandidateEvidence]


def _review(claims: list[dict]) -> None:
    try:
        response = structured_response(**build_review_prompt(claims))
        verdicts = Review.model_validate_json(response).verdicts
    except requests.Timeout as exc:
        raise ResumeGenerationTimeout("Resume evidence review timed out") from exc
    except (requests.RequestException, ValueError) as exc:
        raise ResumeGenerationError("Could not validate the evidence review") from exc
    expected = {claim["claim_id"] for claim in claims}
    if len(verdicts) != len(expected) or {v.claim_id for v in verdicts} != expected:
        raise ResumeGenerationError("Missing, unknown or duplicate review verdict")
    for verdict in verdicts:
        if not verdict.supported:
            raise ResumeGenerationError(f"Unsupported claim at {verdict.claim_id}")


def _check_documents(session: Session, user_id: UUID, evidence: dict[str, CandidateEvidence]) -> None:
    documents = [item for item in evidence.values() if item.source_type == "document"]
    if not documents:
        return
    rows = session.execute(
        select(DocumentChunk.id, DocumentChunk.document_id, DocumentChunk.page_number,
               DocumentChunk.chunk_content)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(Document.user_id == user_id, Document.category == "personal",
               Document.processing_status == "completed",
               DocumentChunk.id.in_([item.chunk_id for item in documents]))
    )
    current = {tuple(row) for row in rows}
    for item in documents:
        if (item.chunk_id, item.source_id, item.page_number, item.quote) not in current:
            raise ResumeGenerationError("Document evidence changed or is unavailable")


# Compare literal quantities before semantic review checks units and context.
_NUMBER = re.compile(r"[+−-]?[$€£]?\d+(?:[.,]\d+)*(?:\s*[%‰])?")


def validate_and_assemble(
    session: Session, user_id: UUID, context: MatchContext, draft: ResumeDraft,
    *, llm_review: bool = False,
) -> ValidatedResume:
    """Recheck a structurally validated draft against current, owner-scoped data."""
    if not (draft.summary or draft.skills or draft.experience or draft.projects):
        raise ResumeGenerationError("Empty resume draft")
    profile = session.scalar(select(Profile).where(Profile.user_id == user_id)
                             .execution_options(populate_existing=True))
    if profile is None:
        raise MissingResumeData("Profile required for resume assembly")
    try:
        contact = PersonalInformation.model_validate({
            key: value for key, value in profile.contact_info.items()
            if key in PersonalInformation.model_fields
        })
    except ValidationError as exc:
        raise MissingResumeData("Check the name and contact fields in your profile") from exc

    records = {(row.kind, row.record_id): row.fields for row in profile_sources(session, profile)}
    allowed = {key for decision in context.decisions.values() if decision.status != "unsupported"
               for key in decision.evidence_ids}
    citations = {}
    evidence = {}
    claims = []

    def check(path, claim, record=None):
        if len(claim.evidence_ids) != len(set(claim.evidence_ids)):
            raise ResumeGenerationError("Repeated citation")
        fields = []
        for key in claim.evidence_ids:
            item = context.evidence.get(key)
            if item is None or key not in allowed or key not in context.field_names:
                raise ResumeGenerationError("Unknown or unselected evidence")
            field = context.field_names[key]
            identity = (item.source_type, item.source_id)
            if record is not None and identity != record:
                raise ResumeGenerationError("Bullet cites a different record")
            if item.source_type != "document" and records.get(identity, {}).get(field) != item.quote:
                raise ResumeGenerationError("Profile evidence changed or is unavailable")
            fields.append({"type": item.source_type, "field": field, "value": item.quote})
            evidence[key] = item
        numbers = {n for f in fields for n in _NUMBER.findall(f["value"])}
        if not numbers.issuperset(_NUMBER.findall(claim.text)):
            raise ResumeGenerationError(f"Unsupported quantity at {path}")
        citations[path] = list(claim.evidence_ids)
        if llm_review:
            claims.append({"claim_id": path, "text": claim.text, "sources": fields})
        return claim.text

    def entries(section, kind, items):
        result = []
        seen = set()
        for i, entry in enumerate(items):
            first = context.evidence.get(entry.bullets[0].evidence_ids[0])
            if first is None or first.source_type != kind or first.source_id in seen:
                raise ResumeGenerationError("Invalid or repeated resume record")
            seen.add(first.source_id)
            identity = (kind, first.source_id)
            bullets = [check(f"{section}.{i}.bullets.{j}", bullet, identity)
                       for j, bullet in enumerate(entry.bullets)]
            # Titles, employers and dates come from PostgreSQL, never from the draft.
            headings = {k: v for k, v in records[identity].items() if k != "description"}
            result.append({**headings, "bullets": bullets})
        return result

    def section(kind):
        return [values for (source_type, _), values in records.items() if source_type == kind]

    content = ResumeContent(
        personal_information=contact,
        summary=" ".join(check(f"summary.{i}", c) for i, c in enumerate(draft.summary)) or None,
        skills=[check(f"skills.{i}", c) for i, c in enumerate(draft.skills)],
        experience=entries("experience", "experience", draft.experience),
        projects=entries("projects", "project", draft.projects),
        education=section("education"),
        certifications=section("certification"),
        achievements=section("achievement"),
    )
    _check_documents(session, user_id, evidence)
    if llm_review:
        _review(claims)
    return ValidatedResume(content, citations, evidence)
