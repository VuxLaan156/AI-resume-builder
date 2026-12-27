"""PostgreSQL tests with real savepoints, mocked provider calls and outer rollback."""

import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.db.session import get_engine
from backend.app.models.job_descriptions import JobDescription
from backend.app.models.profile import Profile, User
from backend.app.models.resumes import Resume, ResumeTemplate
from backend.app.schemas.resumes import ResumeGenerateRequest, ResumeRead
from backend.app.services import resume_persistence as store
from backend.app.services.errors import ResumeGenerationTimeout


@unittest.skipUnless(os.getenv("JD_TEST_POSTGRES") == "1", "requires migrated PostgreSQL")
class ResumePersistenceTests(unittest.TestCase):
    def setUp(self):
        self.connection = get_engine().connect()
        self.addCleanup(self.connection.close)
        self.addCleanup(self.connection.begin().rollback)
        self.session = self.enterContext(self.new_session())
        self.owner = uuid4()
        self.other = uuid4()
        for uid in (self.owner, self.other):
            self.session.add(User(id=uid, username=uid.hex, email=f"{uid}@example.org",
                                  password_hash="test"))
        self.session.flush()
        job = JobDescription(id=uuid4(), user_id=self.owner, title="Developer", description="Python",
                             analysis={"required_skills": [{"name": "Python", "source_quote": "Python"}]})
        self.session.add_all([job, Profile(user_id=self.owner, summary="Private source: Python",
                                          contact_info={"full_name": "Mai"})])
        template = self.session.execute(select(ResumeTemplate.id).where(
            ResumeTemplate.template_name == "Professional"
        )).scalar_one()
        self.request = ResumeGenerateRequest(job_id=job.id, template_id=template)
        self.session.commit()
        self.match = self.enterContext(patch("backend.app.services.candidate_matching.structured_response"))
        self.match.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "matched", "evidence_ids": ["E1"]},
        ]})
        self.draft = self.enterContext(patch("backend.app.services.resumes.structured_response"))
        self.draft.return_value = json.dumps({"summary": [], "skills": [
            {"text": "Python", "evidence_ids": ["E1"]},
        ]})
        self.review = self.enterContext(patch("backend.app.services.resume_validation.structured_response"))

    def new_session(self):
        return Session(self.connection, join_transaction_mode="create_savepoint")

    def save(self, **options):
        return store.generate_and_save_resume(self.session, self.owner, self.request, **options)

    def rows(self):
        with self.new_session() as reader:
            return reader.scalars(select(Resume).where(Resume.user_id == self.owner)).all()

    def test_committed_states_and_read_back(self):
        statuses = []
        commit = self.session.commit

        def observe():
            commit()
            statuses.append(self.rows()[0].generation_status)

        with patch.object(self.session, "commit", side_effect=observe):
            result = self.save()
        self.assertEqual(statuses, ["pending", "processing", "completed"])
        row, = self.rows()
        self.assertEqual(ResumeRead.model_validate(row), result)
        self.assertEqual(result.generated_content.skills, ["Python"])
        self.assertEqual(result.job_id, self.request.job_id)
        self.assertEqual(result.template_id, self.request.template_id)
        self.assertIsNotNone(result.generated_at.tzinfo)
        self.assertIsNone(result.generation_error)
        self.assertEqual(row.generation_sources["citations"], {"skills.0": ["E1"]})
        self.assertNotIn("quote", row.generation_sources["evidence"]["E1"])
        self.assertNotIn("citations", row.generated_content)
        self.review.assert_not_called()

    def test_invalid_references_do_not_create_rows_or_call_model(self):
        for uid, request in [
            (self.other, self.request),
            (self.owner, self.request.model_copy(update={"job_id": uuid4()})),
            (self.owner, self.request.model_copy(update={"template_id": uuid4()})),
        ]:
            with self.assertRaises(LookupError):
                store.generate_and_save_resume(self.session, uid, request)
        self.assertEqual(self.rows(), [])
        self.match.assert_not_called()

    def test_failed_review_preserves_prior_resume_and_redacts_error(self):
        first = self.save()
        self.review.side_effect = ResumeGenerationTimeout("private provider details")
        with self.assertRaises(ResumeGenerationTimeout):
            self.save(llm_review=True)
        self.review.assert_called_once()
        saved = {row.id: row for row in self.rows()}
        self.assertEqual(ResumeRead.model_validate(saved.pop(first.id)), first)
        failed, = saved.values()
        self.assertEqual(failed.generation_status, "failed")
        self.assertEqual(failed.generation_error, "Resume generation timed out.")
        self.assertIsNone(failed.generated_content)
        self.assertIsNone(failed.generated_at)
        self.assertIsNone(failed.generation_sources)

    def test_rollback_partial_write_and_recover_after_commit_failure(self):
        commit = self.session.commit
        calls = 0

        def fail_completion():
            nonlocal calls
            calls += 1
            if calls == 3:
                raise OperationalError("write", {}, RuntimeError("database unavailable"))
            commit()

        with patch.object(self.session, "commit", side_effect=fail_completion):
            with self.assertRaises(store.ResumeStorageError):
                self.save()
        row, = self.rows()
        self.assertEqual(row.generation_status, "failed")
        self.assertIsNone(row.generated_content)
        self.assertIsNone(row.generation_sources)
        self.assertEqual(self.save().generation_status, "completed")

    def test_lost_acknowledgement_does_not_overwrite_completed_row(self):
        commit = self.session.commit
        calls = 0

        def lose_acknowledgement():
            nonlocal calls
            calls += 1
            commit()
            if calls == 3:
                raise OperationalError("commit", {}, RuntimeError("connection lost"))

        with patch.object(self.session, "commit", side_effect=lose_acknowledgement):
            with self.assertRaises(store.ResumeStorageError):
                self.save()
        row, = self.rows()
        self.assertEqual(row.generation_status, "completed")
        self.assertIsNone(row.generation_error)
        self.assertEqual(row.generated_content["skills"], ["Python"])
