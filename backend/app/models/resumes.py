from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Text, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db.session import Base


class ResumeTemplate(Base):
    __tablename__ = "resume_templates"

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    template_name: Mapped[str] = mapped_column(Text, unique=True)
    template_data: Mapped[dict] = mapped_column(JSONB)


class Resume(Base):
    __tablename__ = "resumes"
    __table_args__ = (
        CheckConstraint("generation_status IN ('pending', 'processing', 'completed', 'failed')"),
        CheckConstraint(
            "generation_status <> 'completed' OR "
            "(generated_content IS NOT NULL AND generated_at IS NOT NULL)"
        ),
        ForeignKeyConstraint(
            ["user_id", "job_id"],
            ["job_descriptions.user_id", "job_descriptions.id"],
            ondelete="SET NULL (job_id)",
        ),
        Index("resumes_owner_job_idx", "user_id", "job_id"),
        Index("resumes_template_idx", "template_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[UUID | None]
    template_id: Mapped[UUID] = mapped_column(ForeignKey("resume_templates.id", ondelete="RESTRICT"))
    generated_content: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    generation_sources: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    generation_status: Mapped[str] = mapped_column(Text, server_default="pending")
    generation_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
