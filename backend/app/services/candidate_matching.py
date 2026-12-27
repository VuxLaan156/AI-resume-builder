from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.achievements import Achievement
from ..models.certifications import Certification
from ..models.education import Education
from ..models.experience import Experience
from ..models.profile import Profile
from ..models.projects import Project
from ..models.skill import Skill
from ..schemas.candidate_matching import (
    CandidateEvidence, CandidateMatch, Requirement, RequirementMatch,
)
from ..schemas.job_descriptions import JDAnalysis
from .prompts.matching import Decision, Decisions, build_matching_prompt
from .rag.pipeline import hybrid_search_many
from .structured_response import structured_response


def requirements(analysis: JDAnalysis) -> list[Requirement]:
    result = []
    for level in ("required", "preferred", "unspecified"):
        for skill in getattr(analysis, f"{level}_skills"):
            result.append(Requirement(
                category="skill", level=level, text=skill.name,
                source_quote=skill.source_quote, page_number=skill.page_number,
            ))
    for category in ("experience", "education", "certification", "language"):
        for item in getattr(analysis, f"{category}_requirements"):
            result.append(Requirement(
                category=category, level=item.level, text=item.text,
                source_quote=item.source_quote, page_number=item.page_number,
            ))
    return result


# Explicit allowlist keeps contact and authentication fields out of the request.
_SECTIONS = (
    ("skill", Skill, ("skill_name", "proficiency")),
    ("experience", Experience, ("job_title", "company_name", "start_date", "end_date", "description")),
    ("project", Project, ("project_name", "description")),
    ("education", Education, ("degree", "institution", "graduation_date")),
    ("certification", Certification, ("name", "issuing_body", "issue_date")),
    ("achievement", Achievement, ("title", "description", "achievement_date")),
)


@dataclass(frozen=True)
class Source:
    kind: str
    record_id: UUID
    fields: dict[str, str]
    chunk_id: UUID | None = None
    page_number: int | None = None

    def resolve(self, field: str) -> CandidateEvidence:
        return CandidateEvidence(
            source_type=self.kind, source_id=self.record_id, chunk_id=self.chunk_id,
            page_number=self.page_number, quote=self.fields[field],
        )


def profile_sources(session: Session, profile: Profile | None) -> list[Source]:
    """Read professional fields for matching and subsequent source checks."""
    sources = []
    if profile:
        if profile.summary and profile.summary.strip():
            sources.append(Source("summary", profile.id, {"summary": profile.summary}))
        for kind, model, fields in _SECTIONS:
            rows = select(model).where(model.profile_id == profile.id).order_by(model.id)
            for row in session.scalars(rows.execution_options(populate_existing=True)):
                values = {
                    field: str(value) for field in fields
                    if (value := getattr(row, field)) is not None and str(value).strip()
                }
                if values:
                    sources.append(Source(kind, row.id, values))
    return sources


def _sources(session: Session, user_id: UUID, queries: list[str]) -> list[Source]:
    profile = session.scalar(select(Profile).where(Profile.user_id == user_id))
    sources = profile_sources(session, profile)
    for chunk in hybrid_search_many(session, user_id, queries, category="personal"):
        sources.append(Source(
            "document", chunk.document_id, {"text": chunk.text},
            chunk_id=chunk.chunk_id, page_number=chunk.page_number,
        ))
    return sources


@dataclass(frozen=True)
class MatchContext:
    """Internal evidence and decisions share one request-local ID namespace."""

    report: CandidateMatch
    evidence: dict[str, CandidateEvidence]
    field_names: dict[str, str]
    decisions: dict[str, Decision]


def _compare(job_id: UUID, items: dict[str, Requirement], sources: list[Source]) -> MatchContext:

    # IDs are local to this request. Only the server maps them back to stored values.
    evidence_by_id = {}
    field_names = {}
    records = []
    for source in sources:
        fields = {}
        for field, value in source.fields.items():
            evidence_id = f"E{len(evidence_by_id) + 1}"
            evidence_by_id[evidence_id] = source.resolve(field)
            field_names[evidence_id] = field
            fields[evidence_id] = {"field": field, "value": value}
        records.append({"type": source.kind, "fields": fields})

    if records and items:
        raw = structured_response(**build_matching_prompt(items, records))
        decisions = Decisions.model_validate_json(raw).decisions
    else:
        decisions = [
            Decision(requirement_id=key, status="unsupported", evidence_ids=[]) for key in items
        ]
    by_id = {d.requirement_id: d for d in decisions}
    if len(decisions) != len(items) or by_id.keys() != items.keys():
        raise ValueError("Expected one decision per requirement")

    results = []
    for key, requirement in items.items():
        decision = by_id[key]
        ids = decision.evidence_ids
        if bool(ids) != (decision.status != "unsupported"):
            raise ValueError("Evidence inconsistent with status")
        if len(set(ids)) != len(ids) or any(key not in evidence_by_id for key in ids):
            raise ValueError("Duplicate or unknown evidence ID")
        evidence = [evidence_by_id[key] for key in ids]
        results.append(RequirementMatch(
            requirement=requirement, status=decision.status, evidence=evidence,
        ))
    report = CandidateMatch(
        job_id=job_id, results=results,
        matched=sum(r.status == "matched" for r in results),
        partial=sum(r.status == "partial" for r in results),
        unsupported=sum(r.status == "unsupported" for r in results),
    )
    return MatchContext(report, evidence_by_id, field_names, {key: by_id[key] for key in items})


def match_with_evidence(
    session: Session, user_id: UUID, job_id: UUID, analysis: JDAnalysis,
) -> MatchContext:
    items = {f"R{i}": item for i, item in enumerate(requirements(analysis), 1)}
    queries = [item.text.strip() for item in items.values() if item.text.strip()]
    candidates = _sources(session, user_id, queries) if items else []
    return _compare(job_id, items, candidates)


def match_candidate(session: Session, user_id: UUID, job_id: UUID, analysis: JDAnalysis) -> CandidateMatch:
    return match_with_evidence(session, user_id, job_id, analysis).report
