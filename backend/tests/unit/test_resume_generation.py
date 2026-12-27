import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import requests

from backend.app.schemas.candidate_matching import Requirement
from backend.app.schemas.job_descriptions import JDAnalysis
from backend.app.services import candidate_matching as matcher
from backend.app.services.errors import MissingResumeData, ResumeGenerationError, ResumeGenerationTimeout
from backend.app.services.resumes import ResumeInputs, generate_resume_draft


class ResumeGenerationTests(unittest.TestCase):
    def setUp(self):
        requirement = Requirement(category="skill", text="Python", level="required",
                                  source_quote="Python required")
        sources = [
            matcher.Source("experience", uuid4(), {"description": "Built Python APIs"}),
            matcher.Source("project", uuid4(), {"description": "Created Python reports"}),
            matcher.Source("summary", uuid4(), {"summary": "Unselected field"}),
        ]
        response = {"decisions": [
            {"requirement_id": "R1", "status": "matched", "evidence_ids": ["E1", "E2"]},
        ]}
        with patch.object(matcher, "structured_response", return_value=json.dumps(response)):
            match = matcher._compare(uuid4(), {"R1": requirement}, sources)
        self.inputs = ResumeInputs(JDAnalysis(title="Engineer"), match, {"phone": "private-phone"})
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="test-key"))
        self.post = self.enterContext(patch("backend.app.services.rag.llm.requests.post"))
        self.response = self.post.return_value.__enter__.return_value
        self.draft = {
            "summary": [{"text": "Builds Python APIs.", "evidence_ids": ["E1"]}],
            "skills": [{"text": "Python", "evidence_ids": ["E1", "E2"]}],
            "experience": [{"record": "S1", "bullets": [
                {"text": "Built Python APIs", "evidence_ids": ["E1"]}]}],
            "projects": [{"record": "S2", "bullets": [
                {"text": "Created Python reports", "evidence_ids": ["E2"]}]}],
        }
        self.reply = {
            "summary": self.draft["summary"], "skills": self.draft["skills"],
            "experience_S1": self.draft["experience"][0]["bullets"],
            "projects_S2": self.draft["projects"][0]["bullets"],
        }

    def generate(self, text):
        self.response.json.return_value = {
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
        }
        return generate_resume_draft(self.inputs)

    def test_one_structured_request_preserves_claims_and_citations(self):
        result = self.generate(json.dumps(self.reply))
        self.assertEqual(result.model_dump(), self.draft)
        self.post.assert_called_once()
        body = self.post.call_args.kwargs["json"]
        self.assertFalse(body["store"])
        self.assertTrue(body["text"]["format"]["strict"])
        self.assertEqual(body["text"]["format"]["name"], "resume_draft")
        self.assertNotIn("private-phone", body["input"])
        self.assertNotIn("Unselected field", body["input"])

    def test_no_supported_evidence_skips_request(self):
        self.inputs.matching.decisions["R1"].status = "unsupported"
        with self.assertRaises(MissingResumeData):
            generate_resume_draft(self.inputs)
        self.post.assert_not_called()

    def test_timeout_and_provider_failure(self):
        for error, expected in [(requests.Timeout(), ResumeGenerationTimeout),
                                (requests.HTTPError(), ResumeGenerationError)]:
            with self.subTest(error=error), self.assertRaises(expected):
                self.post.side_effect = error
                generate_resume_draft(self.inputs)

    def test_rejects_incomplete_malformed_and_empty_drafts(self):
        self.response.json.return_value = {"status": "incomplete"}
        with self.assertRaises(ResumeGenerationError):
            generate_resume_draft(self.inputs)
        for raw in ("bad json", "{}", json.dumps(dict.fromkeys(self.reply, [])),
                    json.dumps(self.reply | {"summary": self.reply["summary"] * 4})):
            with self.subTest(raw=raw), self.assertRaises(ResumeGenerationError):
                self.generate(raw)

    def test_rejects_unselected_duplicate_and_misassigned_citations(self):
        for record, ids in [("S1", ["E3"]), ("S1", ["E1", "E1"]),
                            ("S1", ["E2"]), ("S2", ["E2"]), ("S9", ["E1"])]:
            bullets = [{"text": "Built APIs", "evidence_ids": ids}]
            with self.subTest(record=record, ids=ids), self.assertRaises(ResumeGenerationError):
                self.generate(json.dumps(self.reply | {f"experience_{record}": bullets}))

    def test_empty_slots_are_omitted_without_reassigning_other_bullets(self):
        result = self.generate(json.dumps(self.reply | {"experience_S1": []}))
        self.assertEqual(result.experience, [])
        self.assertEqual(result.projects[0].record, "S2")
