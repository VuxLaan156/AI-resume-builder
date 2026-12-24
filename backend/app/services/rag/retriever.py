from __future__ import annotations

import re
from collections.abc import Sequence
from functools import cache
from typing import TYPE_CHECKING
from unicodedata import normalize

from rank_bm25 import BM25Plus
if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder

from ..DocumentExtractor import TextBlock

RERANKER_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
RERANK_CANDIDATES = 15


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", normalize("NFC", text).casefold())

@cache
def _get_reranker() -> CrossEncoder:
    from sentence_transformers import CrossEncoder

    return CrossEncoder(RERANKER_MODEL)


def retrieve_chunks(
    query: str,
    chunks: Sequence[TextBlock],
    *,
    candidate_k: int = RERANK_CANDIDATES,
    top_k: int = 5,
) -> list[TextBlock]:
    """Rerank lexical matches from chunks already scoped to the current user."""
    if not 0 < top_k <= candidate_k:
        raise ValueError("Expected 0 < top_k <= candidate_k")
    indices = lexical_indices(query, chunks, candidate_k)
    return rerank_chunks(query, [chunks[index] for index in indices], top_k)


def lexical_indices(query: str, chunks: Sequence[TextBlock], limit: int) -> list[int]:
    query_tokens = _tokenize(query)
    if not query_tokens or not chunks:
        return []

    corpus = [_tokenize(chunk.text) for chunk in chunks]
    query_terms = set(query_tokens)
    matching_indices = [
        index for index, tokens in enumerate(corpus)
        if not query_terms.isdisjoint(tokens)
    ]
    if not matching_indices:
        return []

    scores = BM25Plus(corpus).get_scores(query_tokens)
    matching_indices.sort(key=lambda index: scores[index], reverse=True)
    return matching_indices[:limit]


def rerank_chunks[T: TextBlock](query: str, candidates: Sequence[T], limit: int) -> list[T]:
    if not candidates:
        return []
    ranking = _get_reranker().rank(
        query, [chunk.text for chunk in candidates], top_k=limit
    )
    return [candidates[result["corpus_id"]] for result in ranking]
