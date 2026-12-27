"""PostgreSQL collection tests. All rows roll back and model calls are mocked."""

import json
import os
import unittest
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy.orm import Session

from backend.app.db.session import get_engine
from backend.app.models.achievements import Achievement
from backend.app.models.certifications import Certification
from backend.app.models.documents import Document, DocumentChunk
from backend.app.models.education import Education
from backend.app.models.experience import Experience
from backend.app.models.job_descriptions import JobDescription
from backend.app.models.profile import Profile, User
from backend.app.models.projects import Project
from backend.app.models.skill import Skill
from backend.app.services.errors import MissingResumeData, ResumeGenerationError
from backend.app.services.prompts.resume import DraftClaim, ResumeDraft
from backend.app.services.resume_validation import validate_and_assemble
from backend.app.services.resumes import collect_resume_inputs, generate_resume


@unittest.skipUnless(os.getenv("JD_TEST_POSTGRES") == "1", "requires migrated PostgreSQL")
class ResumeInputTests(unittest.TestCase):
    def setUp(self):
        self.session = self.enterContext(Session(get_engine()))
        self.owner, self.other = uuid4(), uuid4()
        for uid in (self.owner, self.other):
            self.session.add(User(id=uid, username=uid.hex, email=f"{uid}@example.org",
                                  password_hash="test"))
        self.session.flush()
        self.job = JobDescription(
            id=uuid4(), user_id=self.owner, title="Developer", description="Python",
            analysis={"required_skills": [{"name": "Python", "source_quote": "Python"}]},
        )
        self.session.add(self.job)
        self.session.flush()
        self.model = self.enterContext(patch("backend.app.services.candidate_matching.structured_response"))
        self.rank = self.enterContext(patch("backend.app.services.rag.pipeline.rerank_chunks",
                                            side_effect=lambda query, rows, k: rows[:k]))

    def document(self, owner, text, category="personal", status="completed"):
        doc = Document(user_id=owner, category=category, processing_status=status,
                       file_name="test.txt", file_path=str(uuid4()))
        self.session.add(doc)
        self.session.flush()
        chunk = DocumentChunk(document_id=doc.id, chunk_order=0, chunk_content=text, page_number=3)
        self.session.add(chunk)
        self.session.flush()
        return chunk

    def collect(self):
        return collect_resume_inputs(self.session, self.owner, self.job.id)

    def test_only_owned_professional_evidence_and_one_match(self):
        profile = Profile(user_id=self.owner, summary="Developer",
                          contact_info={"full_name": "Private name", "notes": "hidden"})
        self.session.add_all([profile, Profile(user_id=self.other, summary="hidden")])
        self.session.flush()
        pid = profile.id
        self.session.add_all([
            Skill(profile_id=pid, skill_name="Python"),
            Experience(profile_id=pid, job_title="Engineer", company_name="Lab",
                       start_date=date(2023, 1, 1)),
            Project(profile_id=pid, project_name="Search"),
            Education(profile_id=pid, degree="BSc", institution="College"),
            Certification(profile_id=pid, name="Cloud", issuing_body="Lab"),
            Achievement(profile_id=pid, title="Award"),
        ])
        self.document(self.other, "Python hidden")
        self.document(self.owner, "Python hidden", status="pending")
        self.document(self.owner, "Python hidden", category="job_description")
        chunk = self.document(self.owner, "Python project")
        self.model.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "matched", "evidence_ids": ["E2"]},
        ]})
        inputs = self.collect()
        self.model.assert_called_once()
        self.rank.assert_called_once()
        payload = str(self.model.call_args.kwargs["inputs"])
        self.assertNotIn("Private name", payload)
        self.assertNotIn("hidden", payload)
        self.assertEqual(inputs.contact_info, {"full_name": "Private name"})
        ctx = inputs.matching
        self.assertEqual(ctx.report.matched, 1)
        key, = ctx.decisions["R1"].evidence_ids
        self.assertEqual(ctx.evidence[key].quote, "Python")
        self.assertEqual(ctx.field_names[key], "skill_name")
        self.assertEqual({e.source_type for e in ctx.evidence.values()}, {
            "summary", "skill", "experience", "project", "education",
            "certification", "achievement", "document",
        })
        doc, = [e for e in ctx.evidence.values() if e.source_type == "document"]
        self.assertEqual((doc.chunk_id, doc.page_number), (chunk.id, 3))

    def test_documents_without_profile(self):
        self.document(self.owner, "Python project")
        self.model.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "partial", "evidence_ids": ["E1"]},
        ]})
        inputs = self.collect()
        self.assertEqual(inputs.contact_info, {})
        self.assertEqual(inputs.matching.report.partial, 1)

    def test_unknown_or_other_users_job(self):
        for uid, job_id in [(self.other, self.job.id), (self.owner, uuid4())]:
            with self.assertRaises(LookupError):
                collect_resume_inputs(self.session, uid, job_id)
        self.model.assert_not_called()

    def test_missing_evidence_and_empty_analysis(self):
        with self.assertRaisesRegex(MissingResumeData, "profile"):
            self.collect()
        self.job.analysis = {}
        with self.assertRaisesRegex(MissingResumeData, "requirements"):
            self.collect()
        self.model.assert_not_called()

    def prepare_experience(self):
        profile = Profile(user_id=self.owner, contact_info={"full_name": "Mai", "phone": "private"})
        self.session.add(profile)
        self.session.flush()
        self.experience = Experience(
            profile_id=profile.id, job_title="Developer", company_name="Example",
            start_date=date(2022, 4, 1), end_date=date(2024, 1, 1),
            description="Reduced Python runtime by 20%",
        )
        self.session.add_all([
            self.experience,
            Education(profile_id=profile.id, institution="College", degree="BSc"),
            Certification(profile_id=profile.id, name="Cloud", issuing_body="Lab"),
            Achievement(profile_id=profile.id, title="Award", description="Won 2nd place"),
        ])
        self.model.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "matched", "evidence_ids": ["E5"]},
        ]})
        return ResumeDraft.model_validate({
            "summary": [], "skills": [], "projects": [],
            "experience": [{"record": "S1", "bullets": [
                {"text": "Reduced Python runtime by 20%", "evidence_ids": ["E5"]},
            ]}],
        })

    @patch("backend.app.services.resume_validation.structured_response")
    @patch("backend.app.services.resumes.structured_response")
    def test_generate_uses_database_facts_and_keeps_citations_separate(self, draft_model, review):
        draft = self.prepare_experience().model_dump()
        draft_model.return_value = json.dumps({
            "summary": [], "skills": [], "experience_S1": draft["experience"][0]["bullets"],
        })
        path = "experience.0.bullets.0"
        review.return_value = json.dumps({"verdicts": [{"claim_id": path, "supported": True}]})
        result = generate_resume(self.session, self.owner, self.job.id)
        review.assert_not_called()
        reviewed = generate_resume(self.session, self.owner, self.job.id, llm_review=True)
        self.assertEqual(reviewed, result)
        self.assertEqual(result.content.personal_information.phone, "private")
        entry, = result.content.experience
        self.assertEqual((entry.company_name, entry.job_title), ("Example", "Developer"))
        self.assertEqual((entry.start_date, entry.end_date), (date(2022, 4, 1), date(2024, 1, 1)))
        self.assertEqual(entry.bullets, ["Reduced Python runtime by 20%"])
        self.assertEqual(result.content.education[0].degree, "BSc")
        self.assertEqual(result.content.certifications[0].name, "Cloud")
        self.assertEqual(result.content.achievements[0].description, "Won 2nd place")
        self.assertEqual(result.citations, {path: ["E5"]})
        self.assertEqual(result.evidence["E5"].source_id, self.experience.id)
        self.assertNotIn("E5", result.content.model_dump_json())
        review.assert_called_once()
        self.assertNotIn("private", str(review.call_args.kwargs["inputs"]))

    @patch("backend.app.services.resume_validation.structured_response")
    def test_reject_changed_metric_and_stale_profile_before_review(self, review):
        draft = self.prepare_experience()
        context = self.collect().matching
        bullet = draft.experience[0].bullets[0]
        for text in ("Reduced Python runtime by 30%", "Reduced Python runtime by 20 hours"):
            bullet.text = text
            for enabled in (False, True):
                with self.subTest(llm_review=enabled), self.assertRaisesRegex(ResumeGenerationError, "quantity"):
                    validate_and_assemble(self.session, self.owner, context, draft, llm_review=enabled)
        bullet.text = "Reduced Python runtime by 20%"
        self.experience.description = "Changed"
        with self.assertRaisesRegex(ResumeGenerationError, "Profile evidence"):
            validate_and_assemble(self.session, self.owner, context, draft)
        review.assert_not_called()

    @patch("backend.app.services.resume_validation.structured_response")
    def test_reject_another_owners_evidence_even_with_matching_text(self, review):
        draft = self.prepare_experience()
        context = self.collect().matching
        self.session.add(Profile(user_id=self.other, contact_info={"full_name": "Other"}))
        with self.assertRaisesRegex(ResumeGenerationError, "Profile evidence"):
            validate_and_assemble(self.session, self.other, context, draft)
        foreign = self.document(self.other, "Python")
        context.evidence["E5"] = context.evidence["E5"].model_copy(update={
            "source_type": "document", "source_id": foreign.document_id,
            "chunk_id": foreign.id, "page_number": 3, "quote": "Python",
        })
        draft.experience = []
        draft.skills = [DraftClaim(text="Python", evidence_ids=["E5"])]
        with self.assertRaisesRegex(ResumeGenerationError, "Document evidence"):
            validate_and_assemble(self.session, self.owner, context, draft)
        review.assert_not_called()

    @patch("backend.app.services.resume_validation.structured_response")
    def test_document_must_still_be_completed_at_review_time(self, review):
        self.session.add(Profile(user_id=self.owner, contact_info={"full_name": "Mai"}))
        chunk = self.document(self.owner, "Used Python")
        self.model.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "matched", "evidence_ids": ["E1"]},
        ]})
        context = self.collect().matching
        draft = ResumeDraft(summary=[], skills=[DraftClaim(text="Python", evidence_ids=["E1"])],
                            experience=[], projects=[])
        result = validate_and_assemble(self.session, self.owner, context, draft)
        self.assertEqual(result.evidence["E1"].chunk_id, chunk.id)
        self.session.get(Document, chunk.document_id).processing_status = "pending"
        with self.assertRaisesRegex(ResumeGenerationError, "Document evidence"):
            validate_and_assemble(self.session, self.owner, context, draft)
        review.assert_not_called()

    @patch("backend.app.services.resume_validation.structured_response")
    def test_optional_review_can_reject_after_mandatory_checks(self, review):
        draft = self.prepare_experience()
        context = self.collect().matching
        review.return_value = json.dumps({"verdicts": [
            {"claim_id": "experience.0.bullets.0", "supported": False},
        ]})
        with self.assertRaisesRegex(ResumeGenerationError, "Unsupported claim"):
            validate_and_assemble(self.session, self.owner, context, draft, llm_review=True)
        review.assert_called_once()

    @patch("backend.app.services.resume_validation.structured_response")
    def test_direct_assembly_rejects_empty_drafts_and_duplicate_citations(self, review):
        draft = self.prepare_experience()
        context = self.collect().matching
        draft.experience[0].bullets[0].evidence_ids = ["E5", "E5"]
        with self.assertRaisesRegex(ResumeGenerationError, "Repeated citation"):
            validate_and_assemble(self.session, self.owner, context, draft)
        draft.experience = []
        with self.assertRaisesRegex(ResumeGenerationError, "Empty resume draft"):
            validate_and_assemble(self.session, self.owner, context, draft)
        review.assert_not_called()
