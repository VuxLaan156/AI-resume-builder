from __future__ import annotations

import os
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
RERANKER_REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
RERANK_BATCH_SIZE = 32
RERANK_CANDIDATES = 15


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", normalize("NFC", text).casefold())

@cache
def _get_reranker() -> CrossEncoder:
    from sentence_transformers import CrossEncoder

    return CrossEncoder(RERANKER_MODEL, revision=RERANKER_REVISION)


@cache
def _onnx_reranker():
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download
    from transformers import AutoTokenizer

    path = hf_hub_download(RERANKER_MODEL, "onnx/model.onnx", revision=RERANKER_REVISION)
    tokenizer = AutoTokenizer.from_pretrained(RERANKER_MODEL, revision=RERANKER_REVISION)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = ort.InferenceSession(path, sess_options=options, providers=["CPUExecutionProvider"])
    return tokenizer, session


def _onnx_scores(pairs: list[tuple[str, str]]) -> list[float]:
    tokenizer, session = _onnx_reranker()
    # Group similar lengths to limit padding, then restore query and candidate order.
    order = sorted(range(len(pairs)), key=lambda i: len(pairs[i][0]) + len(pairs[i][1]), reverse=True)
    scores = [0.0] * len(pairs)
    for start in range(0, len(order), RERANK_BATCH_SIZE):
        indices = order[start:start + RERANK_BATCH_SIZE]
        inputs = tokenizer([pairs[i] for i in indices], padding=True, truncation=True,
                           max_length=512, return_tensors="np", return_token_type_ids=False)
        logits, = session.run(["logits"], dict(inputs))
        for index, score in zip(indices, logits[:, 0], strict=True):
            scores[index] = float(score)
    return scores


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
    return rerank_many([(query, candidates)], limit)[0]


def rerank_many[T: TextBlock](groups: Sequence[tuple[str, Sequence[T]]], limit: int) -> list[list[T]]:
    """Score pairs in shared inference batches, preserving each query's tie order."""
    pairs = [(query, chunk.text) for query, chunks in groups for chunk in chunks]
    if not pairs:
        return [[] for _ in groups]
    backend = os.getenv("RERANKER_BACKEND", "onnx")
    if backend == "onnx":
        scores = _onnx_scores(pairs)
    elif backend == "torch":
        scores = _get_reranker().predict(pairs, batch_size=RERANK_BATCH_SIZE, show_progress_bar=False,
                                         convert_to_tensor=True).tolist()
    else:
        raise ValueError("RERANKER_BACKEND must be torch or onnx")
    if len(scores) != len(pairs):
        raise ValueError("Expected one reranker score per query and passage")
    ranked = []
    offset = 0
    for _, chunks in groups:
        end = offset + len(chunks)
        indices = sorted(range(offset, end), key=scores.__getitem__, reverse=True)
        ranked.append([chunks[i - offset] for i in indices[:limit]])
        offset = end
    return ranked
