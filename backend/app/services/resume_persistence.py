"""Persist each generation attempt in a dedicated request session."""

from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.job_descriptions import JobDescription
from ..models.resumes import Resume, ResumeTemplate
from ..schemas.resumes import ResumeGenerateRequest, ResumeRead
from .errors import MissingResumeData, ResumeGenerationError, ResumeGenerationTimeout
from .resumes import generate_resume


class ResumeStorageError(RuntimeError):
    """A generation state could not be committed."""


def _failure_message(error: Exception) -> str:
    # Provider messages, validation errors and SQL parameters may contain private data.
    if isinstance(error, ResumeGenerationTimeout):
        return "Resume generation timed out."
    if isinstance(error, MissingResumeData):
        return "Required candidate or job information is missing."
    if isinstance(error, SQLAlchemyError):
        return "Resume storage failed."
    if isinstance(error, ResumeGenerationError):
        return "Resume generation or validation failed."
    return "Unable to complete resume generation."


def generate_and_save_resume(
    session: Session, user_id: UUID, request: ResumeGenerateRequest, *, llm_review: bool = False,
) -> ResumeRead:
    """Own the session's transactions. Each call creates a new, independent attempt."""
    resume_id = None
    try:
        job = session.scalar(select(JobDescription.id).where(
            JobDescription.id == request.job_id,
            JobDescription.user_id == user_id,
            JobDescription.analysis.is_not(None),
        ))
        if job is None:
            raise LookupError("Analyzed job description not found")
        if session.get(ResumeTemplate, request.template_id) is None:
            raise LookupError("Resume template not found")

        resume_id = session.execute(
            insert(Resume).values(user_id=user_id, job_id=job, template_id=request.template_id,
                                  generation_status="pending").returning(Resume.id)
        ).scalar_one()
        session.commit()

        attempt = update(Resume).where(Resume.id == resume_id, Resume.user_id == user_id)
        session.execute(
            attempt.where(Resume.generation_status == "pending")
            .values(generation_status="processing").returning(Resume.id)
        ).scalar_one()
        session.commit()

        result = generate_resume(session, user_id, job, llm_review=llm_review)
        sources = {
            "citations": result.citations,
            "evidence": {
                key: source.model_dump(mode="json", exclude={"quote"})
                for key, source in result.evidence.items()
            },
        }
        saved = session.execute(
            attempt.where(Resume.generation_status == "processing")
            .values(generation_status="completed", generated_at=func.clock_timestamp(),
                    generated_content=result.content.model_dump(mode="json"),
                    generation_sources=sources, generation_error=None)
            .returning(Resume)
        ).scalar_one()
        response = ResumeRead.model_validate(saved)
        session.commit()
        return response
    except Exception as error:
        session.rollback()
        if resume_id is not None:
            try:
                # A lost commit acknowledgement must never overwrite a completed resume.
                session.execute(
                    update(Resume).where(
                        Resume.id == resume_id, Resume.user_id == user_id,
                        Resume.generation_status.in_(("pending", "processing")),
                    ).values(generation_status="failed", generation_error=_failure_message(error))
                )
                session.commit()
            except SQLAlchemyError as recovery_error:
                session.rollback()
                raise ResumeStorageError("Could not record the failed attempt") from recovery_error
        if isinstance(error, SQLAlchemyError):
            raise ResumeStorageError("Could not save resume") from error
        raise
