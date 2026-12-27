from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from .job_descriptions import Qualification

MatchStatus = Literal["matched", "partial", "unsupported"]


class Requirement(Qualification):
    category: Literal["skill", "experience", "education", "certification", "language"]


class CandidateEvidence(BaseModel):
    source_type: Literal[
        "summary", "skill", "experience", "project", "education",
        "certification", "achievement", "document",
    ]
    source_id: UUID
    chunk_id: UUID | None = None
    page_number: int | None = None
    quote: str


class RequirementMatch(BaseModel):
    requirement: Requirement
    status: MatchStatus
    evidence: list[CandidateEvidence]


class CandidateMatch(BaseModel):
    job_id: UUID
    matched: int
    partial: int
    unsupported: int
    results: list[RequirementMatch]
