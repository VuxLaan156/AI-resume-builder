"""Offline comparison using the synthetic portfolio, cached models and in-memory Qdrant."""
import argparse
import csv
import os
from time import perf_counter
from unittest.mock import Mock, patch
from uuid import uuid4

from qdrant_client import QdrantClient

from .benchmark_matching import ROOT, DocumentChunk, dataset, matcher, pipeline, seed, vector_store


def compare_batches(session, user_id, jd, texts, batch_first, onnx=False):
    def sequential(groups, limit):
        return [pipeline.rerank_chunks(q, chunks, limit) for q, chunks in groups]

    methods = [("sequential", sequential), ("batched", pipeline.rerank_many)]
    if onnx:
        methods = [("torch", pipeline.rerank_many), ("onnx", pipeline.rerank_many)]
    rankings, merged = {}, {}
    row = dict(jd=jd, queries=len(set(texts)))
    for name, method in (reversed(methods) if batch_first else methods):
        def capture(groups, limit):
            start = perf_counter()
            result = method(groups, limit)
            row[name + "_rerank_s"] = round(perf_counter() - start, 4)
            rankings[name] = [[c.chunk_id for c in hits] for hits in result]
            return result

        backend = name if onnx else "torch"
        with patch.dict(os.environ, RERANKER_BACKEND=backend), patch.object(pipeline, "rerank_many", capture):
            start = perf_counter()
            hits = pipeline.hybrid_search_many(session, user_id, texts, category="personal")
            row[name + "_total_s"] = round(perf_counter() - start, 4)
            merged[name] = [c.chunk_id for c in hits]
    old, new = (name for name, _ in methods)
    if len(rankings[old]) != row["queries"] or any(len(group) != 5 for group in rankings[old]):
        raise ValueError(f"Missing top-five rankings for {jd}")
    if rankings[old] != rankings[new] or merged[old] != merged[new]:
        raise ValueError(f"Ordered evidence changed for {jd}")
    row["pages"] = " ".join(str(c.page_number) for c in hits)
    return row


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--batch", action="store_true")
    modes.add_argument("--onnx", action="store_true")
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch

    torch.set_num_threads(4)
    if args.onnx or args.batch:
        os.environ["RERANKER_BACKEND"] = "torch"
    jobs = dataset()
    session = Mock()
    client = QdrantClient(":memory:")
    rows = []
    try:
        with patch.object(vector_store, "get_vector_store", return_value=client):
            user = seed(session)
            # The seed inserts one portfolio. Supply its rows without PostgreSQL.
            chunks = [call.args[0] for call in session.add.call_args_list
                      if isinstance(call.args[0], DocumentChunk)]
            document_id = uuid4()
            for chunk in chunks:
                chunk.document_id = document_id
            session.scalars.return_value.all.return_value = chunks
            if args.onnx:
                with patch.dict(os.environ, RERANKER_BACKEND="onnx"):
                    pipeline.rerank_chunks("Python", [
                        pipeline.SearchChunk(text="Python", document_id=document_id, chunk_id=uuid4())
                    ], 1)
                with (ROOT / "per_requirement" / "metrics.csv").open(encoding="utf-8-sig") as f:
                    saved = {r["jd"]: r["pages"] for r in csv.DictReader(f)}
            for jd, analysis in jobs.items():
                texts = [r.text.strip() for r in matcher.requirements(analysis)]
                if args.batch or args.onnx:
                    row = compare_batches(session, user.id, jd, texts, len(rows) % 2, args.onnx)
                    if args.onnx and saved[jd] != row["pages"]:
                        raise ValueError(f"Merged evidence differs from saved matching input for {jd}")
                    rows.append(row)
                    print(row, flush=True)
                    continue
                combined = " ".join([analysis.title or "", *texts]).strip()
                row = dict(jd=jd, queries=len(set(texts)))
                for label, queries in (("combined", [combined]), ("split", texts)):
                    start = perf_counter()
                    hits = pipeline.hybrid_search_many(session, user.id, queries, category="personal")
                    row[label + "_s"] = round(perf_counter() - start, 4)
                    row[label + "_pages"] = " ".join(str(c.page_number) for c in hits)
                rows.append(row)
                print(row, flush=True)
    finally:
        client.close()
    output = ROOT / "per_requirement"
    output.mkdir(exist_ok=True)
    filename = "batch.csv" if args.batch else "retrieval.csv"
    if args.onnx:
        filename = "onnx.csv"
    with (output / filename).open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
