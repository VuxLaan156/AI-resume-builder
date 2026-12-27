"""Paired CPU reranker benchmark. Uses only JD01–14 and cached models."""
import csv
import json
from pathlib import Path
from time import perf_counter

import torch
from qdrant_client import QdrantClient, models
from sentence_transformers import CrossEncoder

from backend.tests.benchmarks.paths import FIXTURES
from . import evaluate_retriever as ev

RESULTS = Path(__file__).parent / "results"
MODELS = {
    "MiniLM": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
    "BGE": "BAAI/bge-reranker-v2-m3",
}


def main():
    torch.set_num_threads(4)
    queries = ev.CASES + ev.development_cases(FIXTURES)
    chunks, docs = ev.load_corpus(FIXTURES, queries)
    by_id = {str(c.chunk_id): c for c in chunks}
    jd = {v: k for k, v in docs.items()}
    names = {c.chunk_id: f"JD{jd[c.document_id]}-C{i}" for i, c in enumerate(chunks, 1)}
    assert (len(docs), len(chunks), len(queries)) == (14, 70, 28)
    languages = {(int(r["jd"][2:]), r["topic"]): r["language"] for r in
                 json.loads((FIXTURES / "jd_corpus/retrieval_labels.json").read_text(encoding="utf8"))}
    with (FIXTURES / "jd_corpus/manifest.csv").open(encoding="utf8") as stream:
        doc_lang = {int(r["id"][2:]): r["language"] for r in csv.DictReader(stream)
                    if r["split"] == "development"}
    print("Loading cached encoders", torch.__version__, torch.get_num_threads(), flush=True)
    embedder = ev.get_embedder()
    vectors = embedder.embed_documents([c.text for c in chunks])
    encoders = {name: CrossEncoder(model, device="cpu", local_files_only=True)
                for name, model in MODELS.items()}
    client = QdrantClient(":memory:")
    client.create_collection("evaluation", vectors_config=models.VectorParams(
        size=ev.VECTOR_SIZE, distance=models.Distance.COSINE))
    client.upsert("evaluation", points=[models.PointStruct(id=str(c.chunk_id), vector=v)
                                         for c, v in zip(chunks, vectors, strict=True)])
    print("Warming up", flush=True)
    embedder.embed_query(queries[0][2])
    for encoder in encoders.values():
        encoder.rank(queries[0][2], [c.text for c in chunks[:15]], top_k=5)
    with (RESULTS / "rerankers_14jd_k15.csv").open("w", encoding="utf8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["jd", "topic", "query_lang", "doc_lang", "model", "candidate_found",
                         "found", "total", "first_rank", "retrieval_ms", "rerank_ms", "total_ms",
                         "candidates", "top5", "missed"])
        for i, (n, topic, query, evidence) in enumerate(queries):
            lang = languages.get((n, topic), "vi" if (n, topic) in {
                (2, "skills"), (3, "requirements"), (5, "skills")} else "en")
            labels = {q: {c.chunk_id for c in chunks if c.document_id == docs[n]
                          and c.page_number == p and ev.normalize(q) in ev.normalize(c.text)}
                      for p, q in evidence}
            assert all(labels.values())
            start = perf_counter()
            lexical = [chunks[j] for j in ev.lexical_indices(query, chunks, 20)]
            points = client.query_points("evaluation", query=embedder.embed_query(query), limit=20).points
            semantic = [by_id[str(point.id)] for point in points]
            pool = ev.fuse_candidates(lexical, semantic, limit=15, lexical_weight=0.5)
            shared = (perf_counter() - start) * 1000
            assert len(pool) == 15
            ids = [c.chunk_id for c in pool]
            available = sum(not s.isdisjoint(ids) for s in labels.values())
            for name in (list(encoders) if i % 2 == 0 else list(reversed(encoders))):
                start = perf_counter()
                ranks = encoders[name].rank(query, [c.text for c in pool], top_k=5)
                top = [ids[r["corpus_id"]] for r in ranks]
                elapsed = (perf_counter() - start) * 1000
                missed = [q for q, s in labels.items() if s.isdisjoint(top)]
                first = next((j for j, cid in enumerate(top, 1)
                              if any(cid in s for s in labels.values())), None)
                found = len(labels) - len(missed)
                writer.writerow([n, topic, lang, doc_lang.get(n, "vi"), name, available, found,
                                 len(labels), first, round(shared, 3), round(elapsed, 3),
                                 round(shared+elapsed, 3), " ".join(names[x] for x in ids),
                                 " ".join(names[x] for x in top), " | ".join(missed)])
                out.flush()
                print(i+1, name, found, "/", len(labels), round(elapsed), "ms", flush=True)
    client.close()


if __name__ == "__main__":
    main()
