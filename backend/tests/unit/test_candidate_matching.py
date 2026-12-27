import json
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import numpy as np

from backend.app.schemas.job_descriptions import JDAnalysis
from backend.app.services import candidate_matching as matcher
from backend.app.services.rag import pipeline, retriever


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

    def test_independent_queries_share_one_evaluation(self):
        session = Mock()
        session.scalar.return_value = None
        user_id = uuid4()
        chunk = pipeline.SearchChunk(text="Python", document_id=uuid4(), chunk_id=uuid4())
        self.model.return_value = json.dumps({"decisions": [
            {"requirement_id": f"R{i}", "status": "unsupported", "evidence_ids": []}
            for i in range(1, 8)
        ]})
        with patch.object(matcher, "hybrid_search_many", return_value=[chunk]) as search:
            matcher.match_candidate(session, user_id, uuid4(), self.analysis)
        search.assert_called_once_with(session, user_id,
            ["Python", "SQL", "Go", "3 years", "BSc", "PMP", "Tiếng Anh"], category="personal")
        self.model.assert_called_once()

    @patch.dict(os.environ, RERANKER_BACKEND="torch")
    def test_repeated_queries_and_overlapping_hits(self):
        session = Mock()
        doc_id = uuid4()
        rows = [Mock(id=uuid4(), document_id=doc_id, page_number=i, chunk_content=text,
                     qdrant_point_id=None) for i, text in enumerate(["Python SQL", "Python", "SQL"])]
        session.scalars.return_value.all.return_value = rows
        with patch.object(retriever, "_get_reranker") as model:
            predict = model.return_value.predict
            predict.return_value.tolist.return_value = [1, 1, 1, 1]
            chunks = pipeline.hybrid_search_many(session, uuid4(), ["Python", "SQL", "Python"])
        session.scalars.assert_called_once()
        predict.assert_called_once()
        self.assertEqual(predict.call_args.args[0], [
            ("Python", "Python"), ("Python", "Python SQL"), ("SQL", "SQL"), ("SQL", "Python SQL")
        ])
        self.assertEqual([c.text for c in chunks], ["Python", "Python SQL", "SQL"])

    @patch.dict(os.environ, RERANKER_BACKEND="torch")
    def test_batched_ranking_keeps_independent_limits_and_empty_groups(self):
        a, b, c = [pipeline.SearchChunk(text=text, chunk_id=uuid4(), document_id=uuid4())
                   for text in ("a", "b", "c")]
        with patch.object(retriever, "_get_reranker") as model:
            self.assertEqual(retriever.rerank_many([("empty", [])], 1), [[]])
            model.assert_not_called()
            model.return_value.predict.return_value.tolist.return_value = [0.1, 0.2, 0.9, 0.9, 0.8]
            groups = [("first", [a, b]), ("empty", []), ("last", [c, b, a])]
            self.assertEqual(retriever.rerank_many(groups, 1), [[b], [], [c]])

    @patch.dict(os.environ, RERANKER_BACKEND="onnx")
    @patch.object(retriever, "RERANK_BATCH_SIZE", 2)
    def test_onnx_restores_pair_order_across_batches(self):
        a, b, c = [pipeline.SearchChunk(text=t, chunk_id=uuid4(), document_id=uuid4())
                   for t in ("a", "bbbb", "cc")]
        tokenizer = Mock(side_effect=lambda pairs, **kwargs: {"pairs": pairs})
        session = Mock()
        session.run.side_effect = lambda _, inputs: [
            np.array([[len(text)] for _, text in inputs["pairs"]], dtype=np.float32)
        ]
        with patch.object(retriever, "_onnx_reranker", return_value=(tokenizer, session)), \
                patch.object(retriever, "_get_reranker") as torch_model:
            groups = [("x", [a, b]), ("empty", []), ("long query", [c, a, b])]
            self.assertEqual(retriever.rerank_many(groups, 2), [[b, a], [], [b, c]])
            self.assertEqual(session.run.call_count, 3)
            self.assertEqual(retriever.rerank_chunks("x", [a, c], 1), [c])
            torch_model.assert_not_called()

    def test_date_evidence_resolves_original_fields_on_same_record(self):
        source = matcher.Source("experience", uuid4(), {
            "description": "Built APIs", "start_date": "2021-01-01", "end_date": "2024-01-01",
        })
        requirement = matcher.requirements(self.analysis)[3]
        self.model.return_value = json.dumps({"decisions": [
            {"requirement_id": "R1", "status": "matched", "evidence_ids": ["E2", "E3", "E1"]}
        ]})
        context = matcher._compare(uuid4(), {"R1": requirement}, [source])
        result, = context.report.results
        self.assertEqual(context.field_names["E2"], "start_date")
        self.assertEqual(context.decisions["R1"].evidence_ids, ["E2", "E3", "E1"])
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
                matcher._compare(uuid4(), {"R1": requirement}, [self.source])
