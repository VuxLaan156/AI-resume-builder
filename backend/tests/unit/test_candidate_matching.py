import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.app.schemas.job_descriptions import JDAnalysis
from backend.app.services import candidate_matching as matcher


class MatchingTests(unittest.TestCase):
    def setUp(self):
        self.analysis = JDAnalysis.model_validate({
            "required_skills": [{"name": "Python", "source_quote": "Must know Python"}],
            "preferred_skills": [{"name": "SQL", "source_quote": "SQL preferred"}],
            "unspecified_skills": [{"name": "Go", "source_quote": "Go"}],
            **{f"{kind}_requirements": [{"text": text, "source_quote": text, "level": "required"}]
               for kind, text in [("experience", "3 years"), ("education", "BSc"),
                                  ("certification", "PMP"), ("language", "Tiếng Anh")]},
        })
        self.source = matcher.Source("skill", uuid4(), {"skill_name": "Python"})
        self.model = self.enterContext(patch.object(matcher, "structured_response"))

    def test_no_evidence_preserves_every_requirement_and_level(self):
        with patch.object(matcher, "_sources", return_value=[]):
            report = matcher.match_candidate(None, uuid4(), uuid4(), self.analysis)
        self.assertEqual(report.unsupported, 7)
        self.assertEqual([r.requirement.level for r in report.results[:3]],
                         ["required", "preferred", "unspecified"])
        self.assertEqual(report.results[-1].requirement.text, "Tiếng Anh")
        self.model.assert_not_called()

    def test_empty_analysis_skips_retrieval(self):
        with patch.object(matcher, "_sources") as sources:
            report = matcher.match_candidate(None, uuid4(), uuid4(), JDAnalysis())
        sources.assert_not_called()
        self.model.assert_not_called()
        self.assertEqual(report.results, [])

    def test_date_evidence_resolves_original_fields_on_same_record(self):
        source = matcher.Source("experience", uuid4(), {
            "description": "Built APIs", "start_date": "2021-01-01", "end_date": "2024-01-01",
        })
        requirement = matcher.requirements(self.analysis)[3]
        self.model.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "matched", "evidence_ids": ["E2", "E3", "E1"]}
        ]})
        result, = matcher._compare({"R1": requirement}, [source])
        self.assertEqual([e.quote for e in result.evidence],
                         ["2021-01-01", "2024-01-01", "Built APIs"])
        self.assertTrue(all(e.source_id == source.record_id for e in result.evidence))
        records = self.model.call_args.kwargs["inputs"]["sources"]
        self.assertEqual(records[0]["fields"]["E2"], {"field": "start_date", "value": "2021-01-01"})

    def test_rejects_unverifiable_decisions(self):
        requirement = matcher.requirements(self.analysis)[0]
        valid = {"requirement_id": "R1", "status": "matched",
                 "evidence_ids": ["E1"]}
        for decisions in (
            [], [valid, valid], [dict(valid, requirement_id="R2")],
            [dict(valid, status="unsupported")], [dict(valid, evidence_ids=[])],
            [dict(valid, evidence_ids=["E2"])],
            [dict(valid, evidence_ids=["E1", "E1"])],
            [dict(valid, evidence_ids=["Python"])],
            [dict(valid, quote="Python")],
        ):
            self.model.return_value = json.dumps({"decisions": decisions})
            with self.subTest(decisions=decisions), self.assertRaises(ValueError):
                matcher._compare({"R1": requirement}, [self.source])
