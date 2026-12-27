"""Run against migrated PostgreSQL with JD_TEST_POSTGRES=1. All writes roll back."""
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api import job_descriptions as api
from backend.app.api.dependencies import get_current_user
from backend.app.db.session import get_engine, get_session
from backend.app.models.documents import Document, DocumentChunk
from backend.app.models.job_descriptions import JobDescription
from backend.app.models.profile import Profile, User
from backend.app.models.skill import Skill
from backend.app.schemas.job_descriptions import JDAnalysis


@unittest.skipUnless(os.getenv("JD_TEST_POSTGRES") == "1", "requires migrated PostgreSQL")
class JobPersistenceTests(unittest.TestCase):
    def setUp(self):
        connection = get_engine().connect()
        self.addCleanup(connection.close)
        transaction = connection.begin()
        self.addCleanup(transaction.rollback)

        def session_factory():
            return Session(connection, join_transaction_mode="create_savepoint")

        self.session = session_factory()
        self.addCleanup(self.session.close)
        self.users = [
            User(id=uuid4(), username=uuid4().hex, email=f"{uuid4()}@example.org", password_hash="test")
            for _ in range(2)
        ]
        self.session.add_all(self.users)
        self.session.flush()
        self.user = self.users[0]

        def sessions():
            with session_factory() as session:
                yield session

        app = FastAPI()
        app.include_router(api.router)
        app.dependency_overrides[get_session] = sessions
        app.dependency_overrides[get_current_user] = lambda: self.user
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        analyzer = patch.object(api, "analyze_jd", return_value=JDAnalysis())
        self.analyze = analyzer.start()
        self.addCleanup(analyzer.stop)

    def test_text_round_trip_and_ownership(self):
        text = "Kỹ sư Python, 2.5 years"
        self.analyze.return_value = JDAnalysis.model_validate({
            "experience_requirements": [{
                "text": text, "source_quote": text, "level": "required",
                "min_years": "2.5", "page_number": 1,
            }]
        })
        response = self.client.post("/job-descriptions/analyze", json={"text": text})
        self.assertEqual(response.status_code, 200)
        saved = response.json()
        self.assertIsNone(saved["title"])
        self.assertIsNone(saved["source_document_id"])
        self.assertEqual(saved["experience_requirements"][0]["min_years"], "2.5")
        url = f"/job-descriptions/{saved['id']}"
        self.assertEqual(self.client.get(url).json(), {**saved, "description": text})
        self.user = self.users[1]
        self.assertEqual(self.client.get(url).status_code, 404)

    @patch("backend.app.services.rag.pipeline.rerank_many",
           side_effect=lambda groups, k: [rows[:k] for _, rows in groups])
    @patch("backend.app.services.candidate_matching.structured_response")
    def test_match_is_owner_scoped_and_cites_only_candidate_data(self, model, rerank):
        self.analyze.return_value = JDAnalysis.model_validate({
            "required_skills": [{"name": "Python", "source_quote": "Python required"}],
            "experience_requirements": [{"text": "3 years SQL", "source_quote": "3 years SQL",
                                         "level": "required", "min_years": 3}],
        })
        saved = self.client.post("/job-descriptions/analyze", json={"text": "Python and SQL"}).json()
        url = f"/job-descriptions/{saved['id']}/match"
        self.user = self.users[1]
        self.assertEqual(self.client.post(url).status_code, 404)
        self.user = self.users[0]
        model.assert_not_called()
        for user in self.users:
            profile = Profile(user_id=user.id, contact_info={"phone": "private"})
            self.session.add(profile)
            self.session.flush()
            skill = Skill(profile_id=profile.id, skill_name="Python" if user == self.user else "private")
            self.session.add(skill)
            if user == self.user:
                own_skill = skill
            for category, status in [("personal", "completed"), ("job_description", "completed"),
                                     ("personal", "pending")]:
                doc = Document(user_id=user.id, category=category, processing_status=status,
                               file_name="cv.txt", file_path=str(uuid4()))
                self.session.add(doc)
                self.session.flush()
                allowed = user == self.user and category == "personal" and status == "completed"
                chunk = DocumentChunk(document_id=doc.id, chunk_order=0, page_number=2,
                                      chunk_content="Used SQL" if allowed else "SQL private")
                self.session.add(chunk)
                if allowed:
                    own_chunk = chunk
        self.session.flush()
        model.return_value = json.dumps({"decisions": [
            {"requirement_id": "R2", "status": "partial",
             "evidence_ids": ["E2"]},
            {"requirement_id": "R1", "status": "matched",
             "evidence_ids": ["E1"]},
        ]})
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("private", str(model.call_args.kwargs["inputs"]))
        self.assertEqual([(q, len(rows)) for q, rows in rerank.call_args.args[0]],
                         [("Python", 0), ("3 years SQL", 1)])
        data = response.json()
        self.assertEqual((data["matched"], data["partial"], data["unsupported"]), (1, 1, 0))
        skill_result, experience = data["results"]
        self.assertEqual(skill_result["evidence"][0]["source_id"], str(own_skill.id))
        self.assertEqual(experience["evidence"][0], {
            "source_type": "document", "source_id": str(own_chunk.document_id),
            "chunk_id": str(own_chunk.id), "page_number": 2, "quote": "Used SQL",
        })
        model.return_value = '{"decisions":[]}'
        self.assertEqual(self.client.post(url).status_code, 502)

    def test_document_reanalysis_and_failed_retry(self):
        with TemporaryDirectory() as folder, patch.object(api, "UPLOAD_DIRECTORY", Path(folder)):
            path = Path(folder) / "job.txt"
            path.write_text("Engineer", encoding="utf-8")
            doc = Document(user_id=self.user.id, file_name=path.name, file_path=path.name,
                           category="job_description")
            self.session.add(doc)
            self.session.flush()
            body = {"document_id": str(doc.id)}
            self.user = self.users[1]
            self.assertEqual(self.client.post("/job-descriptions/analyze", json=body).status_code, 404)
            self.analyze.assert_not_called()
            self.user = self.users[0]
            first = self.client.post("/job-descriptions/analyze", json=body).json()
            self.analyze.return_value = JDAnalysis(
                title="Engineer", title_evidence={"source_quote": "Engineer"}
            )
            second = self.client.post("/job-descriptions/analyze", json=body).json()
            self.assertEqual(first["id"], second["id"])
            self.assertEqual(second["source_document_id"], str(doc.id))
            self.analyze.side_effect = ValueError("invalid extraction")
            self.assertEqual(self.client.post("/job-descriptions/analyze", json=body).status_code, 502)
            job = self.session.get(JobDescription, UUID(first["id"]))
            self.assertEqual(job.title, "Engineer")
            self.assertEqual(job.analysis["title_evidence"]["source_quote"], "Engineer")

    def test_invalid_input_and_failed_analysis_leave_no_records(self):
        url = "/job-descriptions/analyze"
        self.assertEqual(self.client.post(url, json={"text": " "}).status_code, 422)
        self.analyze.side_effect = api.requests.Timeout()
        self.assertEqual(self.client.post(url, json={"text": "Engineer"}).status_code, 504)
        count = select(func.count()).select_from(JobDescription).where(JobDescription.user_id == self.user.id)
        self.assertEqual(self.session.scalar(count), 0)
