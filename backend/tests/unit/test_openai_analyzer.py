import json
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user
from backend.app.api.job_descriptions import router
from backend.app.db.session import get_session
from backend.app.services import jd_analyzer as analyzer


class OpenAIAnalyzerTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.db = Mock(spec=Session)
        self.db.scalar.return_value = uuid4()
        app.dependency_overrides[get_session] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: Mock(id=uuid4())
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="test-key"))
        self.post = self.enterContext(patch("backend.app.services.structured_response.requests.post"))
        self.response = self.post.return_value.__enter__.return_value

    def analyze(self, content):
        self.response.json.return_value = {
            "status": "completed",
            "output": [{"type": "reasoning"}, {"type": "message", "content": [content]}],
        }
        return self.client.post("/job-descriptions/analyze", json={
            "text": "Engineer\nResponsibilities:\nBuild APIs.\nRequirements:\nPython"
        })

    def test_openai_request_and_evidence(self):
        data = analyzer.JDAnalysis().model_dump()
        data.update(title="Engineer", title_evidence={"source_id": "S1"},
                    required_skills=[{"name": "Python", "source_id": "S3"}])
        response = self.analyze({"type": "output_text", "text": json.dumps(data)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["required_skills"][0]["source_quote"], "Requirements:\nPython")
        self.db.commit.assert_called_once()
        args, kwargs = self.post.call_args
        self.assertEqual(args[0], "https://api.openai.com/v1/responses")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        body = kwargs["json"]
        self.assertEqual(body["model"], "gpt-5.4-mini")
        self.assertFalse(body["store"])
        self.assertTrue(body["text"]["format"]["strict"])
        schema = body["text"]["format"]["schema"]
        self.assertEqual(schema["$defs"]["SourceId"]["enum"], ["S1", "S3"])
        for obj in [schema, *schema["$defs"].values()]:
            if "properties" in obj:
                self.assertEqual(set(obj["required"]), set(obj["properties"]))

    def test_filtered_citations_and_refusals_are_not_saved(self):
        data = {"required_skills": [{"name": "APIs", "source_id": "S2"}]}
        self.assertEqual(self.analyze({"type": "output_text", "text": json.dumps(data)}).status_code, 502)
        self.assertEqual(self.analyze({"type": "refusal"}).status_code, 502)
        self.db.commit.assert_not_called()

    def test_incomplete_response_is_not_saved(self):
        self.response.json.side_effect = [{"status": "incomplete"}]
        self.assertEqual(self.analyze({}).status_code, 502)
        self.db.commit.assert_not_called()
