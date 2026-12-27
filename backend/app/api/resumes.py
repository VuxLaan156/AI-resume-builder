from uuid import UUID

import requests
from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.resumes import Resume, ResumeTemplate
from ..schemas.resumes import ResumeGenerateRequest, ResumeRead, ResumeTemplateRead, ResumeUpdate
from ..services.errors import MissingResumeData, ResumeGenerationError, ResumeGenerationTimeout
from ..services.resume_persistence import ResumeStorageError, generate_and_save_resume
from .dependencies import DatabaseSession
from .profiles import CurrentUser

router = APIRouter(tags=["resumes"])


def _owned_resume(session: Session, user_id: UUID, resume_id: UUID, *, lock: bool = False) -> Resume:
    query = select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id)
    resume = session.scalar(query.with_for_update() if lock else query)
    if resume is None:
        raise HTTPException(status_code=404, detail="Resume not found")
    return resume


@router.post("/resumes/generate", response_model=ResumeRead, status_code=201)
def generate_resume(
    data: ResumeGenerateRequest, session: DatabaseSession, user: CurrentUser, llm_review: bool = False,
) -> ResumeRead:
    """Generate and save a resume. Set llm_review=true for an additional paid factual review."""
    try:
        return generate_and_save_resume(session, user.id, data, llm_review=llm_review)
    except LookupError as exc:
        raise HTTPException(404, "Analyzed job description or resume template not found") from exc
    except MissingResumeData as exc:
        raise HTTPException(422, str(exc)) from exc
    except (ResumeGenerationTimeout, requests.Timeout) as exc:
        raise HTTPException(504, "Resume generation timed out") from exc
    except (ResumeGenerationError, requests.RequestException, ValueError) as exc:
        raise HTTPException(502, "Could not generate a validated resume") from exc
    except ResumeStorageError as exc:
        raise HTTPException(500, "Could not save resume") from exc


@router.get("/resumes", response_model=list[ResumeRead])
def list_resumes(session: DatabaseSession, user: CurrentUser):
    """List the caller's attempts, including failed and in-progress generations."""
    return session.scalars(
        select(Resume).where(Resume.user_id == user.id)
        .order_by(Resume.created_at.desc(), Resume.id.desc())
    ).all()


@router.get("/resumes/{resume_id}", response_model=ResumeRead)
def get_resume(resume_id: UUID, session: DatabaseSession, user: CurrentUser):
    return _owned_resume(session, user.id, resume_id)


@router.patch("/resumes/{resume_id}", response_model=ResumeRead)
def update_resume(
    resume_id: UUID, data: ResumeUpdate, session: DatabaseSession, user: CurrentUser,
) -> ResumeRead:
    """Change the template or replace the full content of a completed resume."""
    try:
        resume = _owned_resume(session, user.id, resume_id, lock=True)
        if resume.generation_status != "completed":
            raise HTTPException(409, "Only completed resumes can be edited")
        if data.template_id is not None:
            if session.get(ResumeTemplate, data.template_id) is None:
                raise HTTPException(404, "Resume template not found")
            resume.template_id = data.template_id
        if data.generated_content is not None:
            content = data.generated_content.model_dump(mode="json")
            if content != resume.generated_content:
                # Edited claims can no longer be attributed to the original evidence paths.
                resume.generation_sources = None
                resume.generated_content = content
        result = ResumeRead.model_validate(resume)
        session.commit()
        return result
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(500, "Could not update resume") from exc


@router.delete("/resumes/{resume_id}", status_code=204)
def delete_resume(resume_id: UUID, session: DatabaseSession, user: CurrentUser):
    try:
        resume = _owned_resume(session, user.id, resume_id, lock=True)
        if resume.generation_status in ("pending", "processing"):
            raise HTTPException(409, "Resume generation is still in progress")
        session.delete(resume)
        session.commit()
        return Response(status_code=204)
    except SQLAlchemyError as exc:
        session.rollback()
        raise HTTPException(500, "Could not delete resume") from exc


@router.get("/resume-templates", response_model=list[ResumeTemplateRead])
def list_templates(session: DatabaseSession, user: CurrentUser):
    return session.scalars(select(ResumeTemplate).order_by(ResumeTemplate.template_name)).all()
