"""Seed the Professional resume layout without replacing a custom template."""

from alembic import op

revision = "0007_professional_template"
down_revision = "0006_jd_analysis"
branch_labels = None
depends_on = None

TEMPLATE_ID = "157dfb9e-0489-44d3-8ea8-2b906be03d83"


def upgrade():
    op.execute(
        f"""
        INSERT INTO resume_templates (id, template_name, template_data)
        VALUES ('{TEMPLATE_ID}', 'Professional', '{{
            "font_family": "Arial",
            "font_size": 11,
            "primary_color": "#1E293B",
            "page_size": "A4",
            "layout": "single-column",
            "sections": ["summary", "skills", "experience", "projects",
                         "education", "certifications", "achievements"]
        }}'::jsonb)
        ON CONFLICT (template_name) DO NOTHING
        """
    )


def downgrade():
    # The foreign key prevents removal while a resume still uses this template.
    op.execute(f"DELETE FROM resume_templates WHERE id = '{TEMPLATE_ID}'")
