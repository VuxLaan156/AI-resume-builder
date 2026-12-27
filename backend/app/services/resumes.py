"""Collect candidate evidence and generate an in-memory resume draft."""

from dataclasses import dataclass, field
from uuid import UUID

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.job_descriptions import JobDescription
from ..models.profile import Profile
from ..schemas.job_descriptions import JDAnalysis
from ..schemas.resumes import PersonalInformation
from .candidate_matching import MatchContext, match_with_evidence
from .errors import MissingResumeData, ResumeGenerationError, ResumeGenerationTimeout
from .prompts.resume import ResumeDraft, build_resume_prompt, parse_resume_draft
from .resume_validation import ValidatedResume, validate_and_assemble
from .structured_response import structured_response


@dataclass(frozen=True)
class ResumeInputs:
    analysis: JDAnalysis
    matching: MatchContext
    # Only for local assembly after drafting. Never send this object to the model.
    contact_info: dict = field(repr=False)


def collect_resume_inputs(session: Session, user_id: UUID, job_id: UUID) -> ResumeInputs:
    """Use the authenticated user ID and a saved analysis, never client-supplied evidence."""
    saved = session.scalar(
        select(JobDescription.analysis).where(
            JobDescription.id == job_id,
            JobDescription.user_id == user_id,
            JobDescription.analysis.is_not(None),
        )
    )
    if saved is None:
        raise LookupError("Analyzed job description not found")

    analysis = JDAnalysis.model_validate(saved)
    matching = match_with_evidence(session, user_id, job_id, analysis)
    if not matching.report.results:
        raise MissingResumeData("The saved job analysis has no requirements")
    if not matching.evidence:
        raise MissingResumeData("Add professional profile details or index a personal document")

    # Document-only candidates can still be evaluated. Do not guess a missing name.
    contact = session.scalar(select(Profile.contact_info).where(Profile.user_id == user_id)) or {}
    return ResumeInputs(
        analysis=analysis,
        matching=matching,
        contact_info={key: contact[key] for key in PersonalInformation.model_fields if key in contact},
    )


def generate_resume(
    session: Session, user_id: UUID, job_id: UUID, *, llm_review: bool = False,
) -> ValidatedResume:
    """Always validate locally. Opt in to a separate semantic review after local checks."""
    data = collect_resume_inputs(session, user_id, job_id)
    if not str(data.contact_info.get("full_name") or "").strip():
        raise MissingResumeData("Add a full name to the profile before generating a resume")
    draft = generate_resume_draft(data)
    return validate_and_assemble(session, user_id, data.matching, draft, llm_review=llm_review)


def generate_resume_draft(data: ResumeInputs) -> ResumeDraft:
    """Draft from an existing match without repeating retrieval or writing to storage."""
    request = build_resume_prompt(data)
    try:
        raw = structured_response(**request)
    except requests.Timeout as exc:
        raise ResumeGenerationTimeout("Resume generation timed out") from exc
    except (requests.RequestException, ValueError) as exc:
        raise ResumeGenerationError("Resume generation request failed") from exc

    try:
        draft = parse_resume_draft(raw, request["inputs"]["evidence"])
    except ValueError as exc:
        raise ResumeGenerationError("Invalid resume draft format") from exc
    _check_draft_references(draft, request["inputs"]["evidence"])
    return draft


def _check_draft_references(draft: ResumeDraft, evidence: dict) -> None:
    """Check request-local references. Factual support still needs separate review."""
    if not (draft.summary or draft.skills or draft.experience or draft.projects):
        raise ResumeGenerationError("Empty resume draft")
    if len(draft.summary) > 3:
        raise ResumeGenerationError("Too many summary claims")

    def check(ids: list[str], kind: str | None = None, record: str | None = None) -> None:
        if len(ids) != len(set(ids)) or any(key not in evidence for key in ids):
            raise ResumeGenerationError("Unknown or repeated citation")
        if record and any(
            evidence[key]["record"] != record or evidence[key]["type"] != kind for key in ids
        ):
            raise ResumeGenerationError("Citation belongs to another record or section")

    for claim in draft.summary + draft.skills:
        check(claim.evidence_ids)
    for kind, entries in (("experience", draft.experience), ("project", draft.projects)):
        for entry in entries:
            for bullet in entry.bullets:
                check(bullet.evidence_ids, kind, entry.record)
