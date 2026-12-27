import unittest
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import ValidationError

from backend.app.models.resumes import Resume, ResumeTemplate
from backend.app.schemas.resumes import (
    ResumeContent, ResumeExperience, ResumeGenerateRequest, ResumeRead,
    ResumeTemplateRead, ResumeUpdate,
)


class ResumeSchemaTests(unittest.TestCase):
    def test_content_round_trip_without_layout(self):
        content = ResumeContent(
            personal_information={"full_name": " Lan "},
            experience=[dict(job_title="Engineer", company_name="Example",
                             start_date="2024-01-01", bullets=["Built an API"])],
        )
        self.assertEqual(content.personal_information.full_name, "Lan")
        self.assertEqual(ResumeContent.model_validate_json(content.model_dump_json()), content)
        self.assertNotIn("template_id", content.model_dump())

    def test_invalid_experience(self):
        for fields in ({"bullets": [" "]}, {"end_date": "2023-01-01"}):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                ResumeExperience(job_title="Engineer", company_name="Example",
                                 start_date="2024-01-01", **fields)

    def test_request_forbids_owner_override(self):
        with self.assertRaises(ValidationError):
            ResumeGenerateRequest(job_id=uuid4(), template_id=uuid4(), user_id=uuid4())

    def test_template_change_preserves_omitted_content(self):
        template_id = uuid4()
        update = ResumeUpdate(template_id=template_id)
        self.assertEqual(update.model_dump(exclude_unset=True), {"template_id": template_id})
        for changes in ({}, {"template_id": None}, {"generated_content": None}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                ResumeUpdate(**changes)

    def test_read_orm_records_and_require_completed_content(self):
        template = ResumeTemplate(id=uuid4(), template_name="Professional", template_data={})
        self.assertEqual(ResumeTemplateRead.model_validate(template).id, template.id)
        record = Resume(id=uuid4(), template_id=template.id, generation_status="pending",
                        created_at=datetime.now(timezone.utc))
        self.assertIsNone(ResumeRead.model_validate(record).generated_content)
        record.generation_status = "completed"
        with self.assertRaises(ValidationError):
            ResumeRead.model_validate(record)
        record.generated_at = record.created_at
        record.generated_content = {"personal_information": {"full_name": "Lan"}}
        self.assertEqual(ResumeRead.model_validate(record).generation_status, "completed")
