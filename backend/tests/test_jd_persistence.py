"""Run against migrated PostgreSQL with JD_TEST_POSTGRES=1. All writes roll back."""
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
from backend.app.models.documents import Document
from backend.app.models.job_descriptions import JobDescription
from backend.app.models.profile import User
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
