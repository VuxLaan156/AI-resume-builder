import unittest
from unittest.mock import patch
from uuid import UUID

from backend.app.services.rag.pipeline import SearchChunk, fuse_candidates, rank_hybrid


class WeightedRRFTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c = [
            SearchChunk(chunk_id=UUID(int=i), document_id=UUID(int=0), text=str(i))
            for i in range(1, 4)
        ]

    def test_shared_candidate_accumulates_and_ties_keep_lexical_order(self):
        a, b, c = self.a, self.b, self.c
        self.assertEqual(fuse_candidates([a, c], [b, c]), [c, a, b])

    @patch("backend.app.services.rag.pipeline.rerank_chunks")
    def test_hybrid_default_reranks_fifteen_equal_weight_candidates(self, rerank):
        chunks = [SearchChunk(chunk_id=UUID(int=i), document_id=UUID(int=0), text=str(i))
                  for i in range(40)]
        rank_hybrid("test", chunks[::2], chunks[1::2])
        rerank.assert_called_once_with("test", chunks[:15], 5)

    def test_weight_changes_order_before_truncation(self):
        a, b = self.a, self.b
        for weight, expected in [(0.3, b), (0.4, b), (0.5, a), (0.6, a), (0.7, a)]:
            with self.subTest(weight=weight):
                result = fuse_candidates([a, b], [b, a], lexical_weight=weight, limit=1)
                self.assertEqual(result, [expected])

    def test_zero_weight_excludes_unmatched_chunks(self):
        self.assertEqual(fuse_candidates([self.a], [self.b], lexical_weight=1), [self.a])
        self.assertEqual(fuse_candidates([self.a], [self.b], lexical_weight=0), [self.b])

    def test_invalid_weights(self):
        for weight in (-0.1, 1.1, float("nan")):
            with self.assertRaises(ValueError):
                fuse_candidates([], [], lexical_weight=weight)
