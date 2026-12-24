from uuid import UUID
from zipfile import BadZipFile

import requests
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from ..models.documents import Document
from ..models.job_descriptions import JobDescription
from ..schemas.candidate_matching import CandidateMatch
from ..schemas.job_descriptions import JDAnalysisRequest, JobDescriptionRead, SavedJDAnalysis
from ..services.candidate_matching import match_candidate
from ..services.DocumentExtractor import TextBlock
from ..services.jd_analyzer import analyze_jd
from ..services.rag.document_loader import load_document
from .dependencies import DatabaseSession
from .documents import UPLOAD_DIRECTORY
from .profiles import CurrentUser

router = APIRouter(prefix="/job-descriptions", tags=["job descriptions"])


@router.post("/analyze", response_model=SavedJDAnalysis)
def analyze_job_description(
    data: JDAnalysisRequest, session: DatabaseSession, user: CurrentUser
) -> SavedJDAnalysis:
    owner_id = user.id
    if data.text is not None:
        blocks = [TextBlock(data.text)]
    else:
        document = session.scalar(
            select(Document).where(
                Document.id == data.document_id,
                Document.user_id == user.id,
                Document.category == "job_description",
            )
        )
        if document is None:
            raise HTTPException(status_code=404, detail="Job description document not found")

        source = (UPLOAD_DIRECTORY / document.file_path).resolve()
        if source.parent != UPLOAD_DIRECTORY.resolve() or not source.is_file():
            raise HTTPException(status_code=404, detail="Document file not found")
        try:
            blocks = load_document(source)
        except (OSError, ValueError, RuntimeError, BadZipFile, KeyError) as exc:
            raise HTTPException(status_code=422, detail="Document could not be read") from exc

    if not any(block.text.strip() for block in blocks):
        raise HTTPException(status_code=422, detail="The job description has no extractable text")
    try:
        analysis = analyze_jd(blocks)
    except requests.Timeout as exc:
        raise HTTPException(status_code=504, detail="JD analyzer timed out") from exc
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(status_code=502, detail="JD analyzer could not return a validated result") from exc

    values = {
        "title": analysis.title or "Untitled job description",
        "description": "\n\n".join(block.text for block in blocks),
        "analysis": analysis.model_dump(mode="json"),
    }
    statement = insert(JobDescription).values(
        user_id=owner_id, source_document_id=data.document_id, **values
    )
    if data.document_id is not None:
        statement = statement.on_conflict_do_update(
            index_elements=[JobDescription.source_document_id],
            set_=values,
            where=JobDescription.user_id == owner_id,
        )
    try:
        job_id = session.scalar(statement.returning(JobDescription.id))
        if job_id is None:
            session.rollback()
            raise HTTPException(status_code=404, detail="Job description document not found")
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="Job description could not be saved") from exc
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(status_code=500, detail="Job description storage failed") from exc
    return SavedJDAnalysis(id=job_id, source_document_id=data.document_id, **analysis.model_dump())


@router.get("/{job_id}", response_model=JobDescriptionRead)
def get_job_description(
    job_id: UUID, session: DatabaseSession, user: CurrentUser
) -> JobDescriptionRead:
    job = session.scalar(
        select(JobDescription).where(
            JobDescription.id == job_id,
            JobDescription.user_id == user.id,
            JobDescription.analysis.is_not(None),
        )
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Job description not found")
    return JobDescriptionRead(
        id=job.id, source_document_id=job.source_document_id,
        description=job.description, **job.analysis,
    )


@router.post("/{job_id}/match", response_model=CandidateMatch)
def match_job_description(
    job_id: UUID, session: DatabaseSession, user: CurrentUser
) -> CandidateMatch:
    """Compare the saved JD with profile and personal document evidence using OpenAI."""
    job = get_job_description(job_id, session, user)
    try:
        return match_candidate(session, user.id, job_id, job)
    except requests.Timeout as exc:
        raise HTTPException(status_code=504, detail="Candidate matching timed out") from exc
    except (requests.RequestException, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Could not validate candidate match") from exc
