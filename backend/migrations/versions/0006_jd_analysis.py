"""Keep the complete validated JD analysis alongside the source text."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_jd_analysis"
down_revision = "0005_chunk_pages"
branch_labels = None
depends_on = None


def upgrade():
    # Pre-existing job descriptions may not have been analyzed yet.
    op.add_column("job_descriptions", sa.Column("analysis", JSONB(), nullable=True))


def downgrade():
    op.drop_column("job_descriptions", "analysis")
