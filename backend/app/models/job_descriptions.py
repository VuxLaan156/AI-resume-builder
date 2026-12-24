from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ..db.session import Base


class JobDescription(Base):
    __tablename__ = "job_descriptions"
    __table_args__ = (
        UniqueConstraint("user_id", "id"),
        CheckConstraint("source_category = 'job_description'"),
        ForeignKeyConstraint(
            ["user_id", "source_document_id", "source_category"],
            ["documents.user_id", "documents.id", "documents.category"],
            ondelete="SET NULL (source_document_id)",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source_document_id: Mapped[UUID | None] = mapped_column(unique=True)
    source_category: Mapped[str] = mapped_column(Text, server_default="job_description")
    title: Mapped[str] = mapped_column(Text)
    company_name: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    requirements: Mapped[str | None] = mapped_column(Text)
    analysis: Mapped[dict | None] = mapped_column(JSONB)
