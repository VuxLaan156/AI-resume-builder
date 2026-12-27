"""Exercise the registered resume routes against rollback-only PostgreSQL data."""
import json
import os
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

import requests
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.dependencies import hash_password
from backend.app.db.session import get_engine, get_session
from backend.app.main import app
from backend.app.models.documents import Document, DocumentChunk
from backend.app.models.job_descriptions import JobDescription
from backend.app.models.profile import Profile, User
from backend.app.models.resumes import Resume, ResumeTemplate


@unittest.skipUnless(os.getenv("JD_TEST_POSTGRES") == "1", "requires migrated PostgreSQL")
class ResumeAPITests(unittest.TestCase):
    def setUp(self):
        connection = self.enterContext(get_engine().connect())
        self.addCleanup(connection.begin().rollback)

        def sessions():
            with Session(connection, join_transaction_mode="create_savepoint") as session:
                yield session

        self.enterContext(patch.dict(app.dependency_overrides, {get_session: sessions}))
        self.client = self.enterContext(TestClient(app))
        self.db = self.enterContext(Session(connection, join_transaction_mode="create_savepoint"))
        self.owner, other = uuid4(), uuid4()
        password = hash_password("test")
        for uid in (self.owner, other):
            self.db.add(User(id=uid, username=uid.hex, email=f"{uid}@example.org", password_hash=password))
        self.db.flush()
        self.auth = (self.owner.hex, "test")
        self.other = (other.hex, "test")
        self.job, self.alternate = uuid4(), uuid4()
        self.db.add_all([
            Profile(user_id=self.owner, summary="Python", contact_info={"full_name": "Mai"}),
            JobDescription(id=self.job, user_id=self.owner, title="Developer", description="Python",
                           analysis={"required_skills": [{"name": "Python", "source_quote": "Python"}]}),
            ResumeTemplate(id=self.alternate, template_name=uuid4().hex, template_data={}),
        ])
        self.template = self.db.scalar(select(ResumeTemplate.id).where(
            ResumeTemplate.template_name == "Professional"))
        self.db.commit()
        self.payload = {"job_id": str(self.job), "template_id": str(self.template)}
        self.match = self.enterContext(patch("backend.app.services.candidate_matching.structured_response"))
        self.match.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "matched", "evidence_ids": ["E1"]},
        ]})
        self.draft = self.enterContext(patch("backend.app.services.resumes.structured_response"))
        self.draft.return_value = json.dumps({"summary": [], "skills": [
            {"text": "Python", "evidence_ids": ["E1"]},
        ]})
        self.review = self.enterContext(patch("backend.app.services.resume_validation.structured_response"))

    def generate(self, suffix=""):
        response = self.client.post("/resumes/generate" + suffix, auth=self.auth, json=self.payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_all_routes_require_authentication(self):
        url = f"/resumes/{uuid4()}"
        for method, path in [("GET", "/resume-templates"), ("POST", "/resumes/generate"),
                             ("GET", "/resumes"), ("GET", url), ("PATCH", url), ("DELETE", url)]:
            with self.subTest(method=method, path=path):
                self.assertEqual(self.client.request(method, path, json={}).status_code, 401)

    def test_generate_edit_reload_and_delete(self):
        templates = self.client.get("/resume-templates", auth=self.auth).json()
        self.assertIn(str(self.template), [t["id"] for t in templates])
        saved = self.generate()
        self.review.assert_not_called()
        self.assertNotIn("generation_sources", saved)
        self.assertNotIn("user_id", saved)
        self.assertEqual(self.client.get("/resumes", auth=self.auth).json(), [saved])
        url = "/resumes/" + saved["id"]
        changed = self.client.patch(url, auth=self.auth, json={"template_id": str(self.alternate)})
        self.assertEqual(changed.json(), saved | {"template_id": str(self.alternate)})
        self.assertTrue(self.db.get(Resume, UUID(saved["id"])).generation_sources)
        self.db.commit()
        content = saved["generated_content"] | {"summary": "Edited"}
        edited = self.client.patch(url, auth=self.auth, json={"generated_content": content})
        self.assertEqual(edited.json(), changed.json() | {"generated_content": content})
        self.assertEqual(self.client.get(url, auth=self.auth).json(), edited.json())
        self.assertIsNone(self.db.get(Resume, UUID(saved["id"])).generation_sources)
        self.db.commit()
        self.draft.assert_called_once()
        deleted = self.client.delete(url, auth=self.auth)
        self.assertEqual((deleted.status_code, deleted.content), (204, b""))
        self.assertEqual(self.client.get(url, auth=self.auth).status_code, 404)

    def test_owner_isolation_and_opt_in_review(self):
        self.review.return_value = '{"verdicts":[{"claim_id":"skills.0","supported":true}]}'
        saved = self.generate("?llm_review=true")
        self.review.assert_called_once()
        url = "/resumes/" + saved["id"]
        self.assertEqual(self.client.get("/resumes", auth=self.other).json(), [])
        for method, path, body in [
            ("GET", url, None), ("DELETE", url, None), ("PATCH", url, {"template_id": str(self.alternate)}),
            ("POST", "/resumes/generate", self.payload),
        ]:
            with self.subTest(method=method):
                self.assertEqual(self.client.request(method, path, auth=self.other, json=body).status_code, 404)
        self.assertEqual(self.client.get(url, auth=self.auth).json(), saved)
        self.match.assert_called_once()

    def test_invalid_updates_leave_resume_unchanged(self):
        saved = self.generate()
        url = "/resumes/" + saved["id"]
        for payload, code in [({}, 422), ({"template_id": None}, 422), ({"generated_content": {}}, 422),
                              ({"user_id": str(uuid4())}, 422), ({"template_id": str(uuid4())}, 404)]:
            with self.subTest(payload=payload):
                self.assertEqual(self.client.patch(url, auth=self.auth, json=payload).status_code, code)
        self.assertEqual(self.client.get(url, auth=self.auth).json(), saved)

    def test_active_generation_cannot_be_changed_or_deleted(self):
        rid = uuid4()
        self.db.add(Resume(id=rid, user_id=self.owner, template_id=self.template, generation_status="processing"))
        self.db.commit()
        url = f"/resumes/{rid}"
        self.assertEqual(self.client.patch(url, auth=self.auth, json={"template_id": str(self.alternate)}).status_code, 409)
        self.assertEqual(self.client.delete(url, auth=self.auth).status_code, 409)

    def test_timeout_is_redacted_and_failed_attempt_can_be_deleted(self):
        self.draft.side_effect = requests.Timeout("sensitive provider message")
        response = self.client.post("/resumes/generate", auth=self.auth, json=self.payload)
        self.assertEqual(response.status_code, 504)
        self.assertNotIn("sensitive", response.text)
        failed, = self.client.get("/resumes", auth=self.auth).json()
        self.assertEqual(failed["generation_status"], "failed")
        self.assertNotIn("sensitive", failed["generation_error"])
        self.assertEqual(self.client.delete("/resumes/" + failed["id"], auth=self.auth).status_code, 204)

    def assert_failed_attempt(self, status, suffix=""):
        response = self.client.post("/resumes/generate" + suffix, auth=self.auth, json=self.payload)
        self.assertEqual(response.status_code, status, response.text)
        failed, = self.client.get("/resumes", auth=self.auth).json()
        self.assertEqual(failed["generation_status"], "failed")
        self.assertTrue(failed["generation_error"])
        self.assertIsNone(failed["generated_content"])
        self.assertIsNone(failed["generated_at"])
        self.assertNotIn("private-marker", response.text)
        self.assertNotIn("private-marker", json.dumps(failed))
        return failed

    def test_invalid_generation_references_never_start_an_attempt(self):
        for field in ("job_id", "template_id"):
            for value, expected in [(str(uuid4()), 404), ("bad-id", 422)]:
                with self.subTest(field=field, value=value):
                    response = self.client.post("/resumes/generate", auth=self.auth,
                                                json=self.payload | {field: value})
                    self.assertEqual(response.status_code, expected)
        self.assertEqual(self.client.get("/resumes", auth=self.auth).json(), [])
        self.match.assert_not_called()
        self.draft.assert_not_called()

    def test_empty_profile_and_unindexed_document_cannot_supply_evidence(self):
        profile = self.db.scalar(select(Profile).where(Profile.user_id == self.owner))
        profile.summary = None
        doc = Document(user_id=self.owner, category="personal", processing_status="pending",
                       file_name="cv.txt", file_path=uuid4().hex)
        self.db.add(doc)
        self.db.flush()
        self.db.add(DocumentChunk(document_id=doc.id, chunk_order=0, chunk_content="Python"))
        self.db.commit()
        self.assert_failed_attempt(422)
        self.match.assert_not_called()
        self.draft.assert_not_called()

    def test_missing_name_blocks_drafting_without_inventing_contact_details(self):
        profile = self.db.scalar(select(Profile).where(Profile.user_id == self.owner))
        profile.contact_info = {"full_name": "  "}
        self.db.commit()
        self.assert_failed_attempt(422)
        self.draft.assert_not_called()

    def test_unsupported_match_stops_before_drafting(self):
        self.match.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "unsupported", "evidence_ids": []},
        ]})
        self.assert_failed_attempt(422, "?llm_review=true")
        self.draft.assert_not_called()
        self.review.assert_not_called()

    def test_unknown_citation_fails_before_optional_review(self):
        self.draft.return_value = json.dumps({"summary": [], "skills": [
            {"text": "private-marker", "evidence_ids": ["E999"]},
        ]})
        self.assert_failed_attempt(502, "?llm_review=true")
        self.review.assert_not_called()

    def test_malformed_draft_then_retry_preserves_failed_history(self):
        self.draft.side_effect = ["private-marker: invalid JSON", self.draft.return_value]
        failed = self.assert_failed_attempt(502)
        saved = self.generate()
        self.assertNotEqual(saved["id"], failed["id"])
        self.assertEqual(saved["generation_status"], "completed")
        self.assertEqual(saved["generated_content"]["skills"], ["Python"])
        self.assertEqual(self.client.get("/resumes/" + failed["id"], auth=self.auth).json(), failed)
        # PostgreSQL now() is shared by savepoints in the outer test transaction.
        expected = sorted([saved, failed], key=lambda row: (row["created_at"], row["id"]), reverse=True)
        self.assertEqual(self.client.get("/resumes", auth=self.auth).json(), expected)

    def test_rejected_optional_review_does_not_publish_draft(self):
        self.review.return_value = json.dumps({"verdicts": [
            {"claim_id": "skills.0", "supported": False},
        ]})
        failed = self.assert_failed_attempt(502, "?llm_review=true")
        self.review.assert_called_once()
        self.assertEqual(self.client.patch("/resumes/" + failed["id"], auth=self.auth,
                                           json={"template_id": str(self.alternate)}).status_code, 409)
