"""Keep the generation-time citation map separate from printable resume content."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008_resume_sources"
down_revision = "0007_professional_template"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("resumes", sa.Column("generation_sources", JSONB(), nullable=True))


def downgrade():
    op.drop_column("resumes", "generation_sources")
