import json
import unittest
from unittest.mock import patch

import requests

from backend.app.services.errors import ResumeGenerationError, ResumeGenerationTimeout
from backend.app.services.resume_validation import _review


class ResumeReviewTests(unittest.TestCase):
    def setUp(self):
        self.model = self.enterContext(patch("backend.app.services.resume_validation.structured_response"))
        self.claims = [
            {"claim_id": "skills.0", "text": "SQL", "sources": [{"value": "Built SQL reports"}]},
            {"claim_id": "summary.0", "text": "Three years of SQL",
             "sources": [{"value": "Built SQL reports"}]},
        ]

    def test_rejects_unsupported_duration_and_incomplete_or_ambiguous_reviews(self):
        first = {"claim_id": "skills.0", "supported": True}
        second = {"claim_id": "summary.0", "supported": False}
        for verdicts in ([first, second], [first], [first, first],
                         [first, dict(first, claim_id="unknown")],
                         [first, dict(second, supported="true")]):
            with self.subTest(verdicts=verdicts), self.assertRaises(ResumeGenerationError):
                self.model.return_value = json.dumps({"verdicts": verdicts})
                _review(self.claims)

    def test_review_failure_never_accepts_a_draft(self):
        for failure, error in [(requests.Timeout(), ResumeGenerationTimeout),
                               (requests.HTTPError(), ResumeGenerationError),
                               (ValueError(), ResumeGenerationError)]:
            with self.subTest(failure=failure), self.assertRaises(error):
                self.model.side_effect = failure
                _review(self.claims)
