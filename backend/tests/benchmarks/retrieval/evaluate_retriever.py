"""Compare retrieval methods on the original PDFs or the expanded development set."""

import argparse
import csv
import json
from pathlib import Path
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from backend.tests.benchmarks.paths import FIXTURES
from backend.app.services.rag.chunker import chunk_blocks
from backend.app.services.rag.document_loader import load_document
from backend.app.services.rag.embedder import get_embedder
from backend.app.services.rag.pipeline import SearchChunk, fuse_candidates
from backend.app.services.rag.retriever import lexical_indices, rerank_chunks
from backend.app.services.rag.vector_store import VECTOR_SIZE

# Each case lists (page, source quote) pairs for facts the answer should cover.
CASES = [
    (1, "skills", "Which programming libraries and data tools should the AI & Machine Learning Engineer know?",
     [(1, "PyTorch, TensorFlow, Scikit-learn"), (1, "SQL/NoSQL")]),
    (1, "requirements", "What academic background and production experience does the AI & Machine Learning Engineer need?",
     [(1, "Tốt nghiệp Đại học trở lên"), (1, "phát triển và triển khai các mô hình")]),
    (2, "skills", "Generative AI & LLM Engineer cần biết những framework và cơ sở dữ liệu vector nào?",
     [(1, "LangChain, LlamaIndex"), (1, "Qdrant, Milvus, Pinecone")]),
    (2, "requirements", "What backend development and document processing experience is expected of the Generative AI & LLM Engineer?",
     [(1, "backend/API bất đồng bộ"), (1, "xử lý dữ liệu đa định dạng")]),
    (3, "skills", "Which vision libraries and model evaluation metrics should the Computer Vision Engineer know?",
     [(1, "OpenCV, PyTorch, Torchvision"), (1, "mAP, IoU, MOTA")]),
    (3, "requirements", "Computer Vision Engineer cần học ngành nào và có kinh nghiệm thực tế với những khó khăn nào của dữ liệu ảnh?",
     [(1, "Khoa học Máy tính, Kỹ thuật Điện tử Viễn thông"), (1, "ánh sáng yếu")]),
    (4, "skills", "Which infrastructure-as-code and observability tools are listed for the MLOps & AI Infrastructure Engineer?",
     [(1, "Terraform hoặc Ansible"), (1, "Prometheus, Grafana, OpenTelemetry")]),
    (4, "requirements", "What background and hands-on cloud or container experience is expected of the MLOps & AI Infrastructure Engineer?",
     [(1, "DevOps, Cloud Infrastructure hoặc MLOps"), (1, "Docker, Kubernetes và ít nhất một nền tảng đám mây")]),
    (5, "skills", "Senior AI Research Engineer cần biết những kỹ năng toán học và công cụ lập trình nào?",
     [(1, "tối ưu hóa phi tuyến"), (1, "Python và PyTorch")]),
    (5, "requirements", "What degree or equivalent experience and evidence of research impact are required of the Senior AI Research Engineer?",
     [(1, "Bằng Thạc sĩ hoặc Tiến sĩ"), (1, "kinh nghiệm nghiên cứu ứng dụng tương đương"),
      (1, "dự án mã nguồn mở có tầm ảnh hưởng hoặc công bố khoa học")]),
]


def development_cases(directory: Path):
    root = directory / "jd_corpus"
    rows = json.loads((root / "retrieval_labels.json").read_text(encoding="utf-8"))
    expected = {(f"JD{n:02d}", topic) for n in range(6, 15) for topic in ("skills", "requirements")}
    cases = []
    for row in rows:
        jd, topic = row["jd"], row["topic"]
        if (jd, topic) not in expected:
            raise ValueError(f"Unexpected or duplicate development case: {jd} {topic}")
        expected.remove((jd, topic))
        text = load_document(root / "development" / f"{jd}.txt")[0].text
        evidence = []
        for item in row["evidence"]:
            start, end, quote = item["start"], item["end"], item["quote"]
            if (not quote or not 0 <= start < end <= len(text)
                    or text[start:end] != quote or text.count(quote) != 1
                    or text.count("\n", 0, start) + 1 != item["line"]):
                raise ValueError(f"Evidence no longer matches {jd}: {item['id']}")
            evidence.append((None, quote))
        if not evidence or len(set(evidence)) != len(evidence):
            raise ValueError(f"Missing or duplicate evidence: {jd} {topic}")
        cases.append((int(jd[2:]), topic, row["query"], evidence))
    if expected:
        raise ValueError(f"Missing development cases: {sorted(expected)}")
    return cases


def load_corpus(directory: Path, queries=CASES):
    chunks = []
    document_ids = {}
    for number in sorted({case[0] for case in queries}):
        pattern = (f"JD {number} - *.pdf" if number <= 5
                   else f"jd_corpus/development/JD{number:02d}.txt")
        sources = sorted(directory.glob(pattern))
        if len(sources) != 1:
            raise ValueError(f"Expected exactly one {pattern} in {directory}")
        source = sources[0]
        document_id = uuid5(NAMESPACE_URL, source.name)
        document_ids[number] = document_id
        for order, block in enumerate(chunk_blocks(load_document(source))):
            chunks.append(
                SearchChunk(
                    chunk_id=uuid5(document_id, str(order)),
                    document_id=document_id,
                    text=block.text,
                    page_number=block.page_number,
                )
            )
    return chunks, document_ids


def normalize(text: str) -> str:
    return " ".join(text.casefold().split())


CUTOFFS = (5, 10, 15, 20)
LEXICAL_PERCENTAGES = (50, 60, 40, 30, 70)


def report_candidates(rows, output: Path | None, sweep: bool = False) -> None:
    columns = ([f"rank_{p}_{100-p}" for p in LEXICAL_PERCENTAGES]
               if sweep else ["first_fusion_rank"])
    if output is not None:
        with output.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["jd", "topic", "evidence", *columns])
            writer.writerows(rows)
    for index, column in enumerate(columns, 3):
        if sweep:
            print(f"\nBM25+ / Semantic: {column.removeprefix('rank_').replace('_', '/')}")
        for k in CUTOFFS:
            found = sum(row[index] is not None and row[index] <= k for row in rows)
            print(f"Candidate recall@{k}: {found}/{len(rows)} ({found / len(rows):.1%})")


def evaluate(directory: Path, lexical_only: bool, output: Path | None = None,
             candidates_only: bool = False, include_development: bool = False,
             weight_sweep: bool = False) -> None:
    candidates_only = candidates_only or weight_sweep
    queries = CASES + development_cases(directory) if include_development else CASES
    chunks, document_ids = load_corpus(directory, queries)
    cases = []
    for number, topic, query, evidence in queries:
        labels = {}
        for page, quote in evidence:
            matching = {
                chunk.chunk_id
                for chunk in chunks
                if chunk.document_id == document_ids[number]
                and chunk.page_number == page
                and normalize(quote) in normalize(chunk.text)
            }
            if not matching:
                raise ValueError(f"Evidence quote missing for JD {number}, page {page}: {quote!r}")
            labels[quote] = matching
        cases.append((number, topic, query, labels))

    methods = ["BM25+"] if lexical_only else ["BM25+", "Semantic", "Hybrid", "Hybrid + rerank"]
    rows = []
    names = {doc: number for number, doc in document_ids.items()}
    chunk_names = {c.chunk_id: f"JD{names[c.document_id]}-C{i}" for i, c in enumerate(chunks, 1)}
    results = {method: [] for method in methods}
    by_id = {str(chunk.chunk_id): chunk for chunk in chunks}
    if not lexical_only:
        print("Embedding the evaluation corpus...", flush=True)
    qdrant = QdrantClient(":memory:") if not lexical_only else None
    try:
        if qdrant is not None:
            embedder = get_embedder()
            vectors = embedder.embed_documents([chunk.text for chunk in chunks])
            qdrant.create_collection(
                "evaluation",
                vectors_config=models.VectorParams(size=VECTOR_SIZE, distance=models.Distance.COSINE),
            )
            qdrant.upsert(
                "evaluation",
                points=[
                    models.PointStruct(id=str(chunk.chunk_id), vector=vector)
                    for chunk, vector in zip(chunks, vectors, strict=True)
                ],
            )

            print("Warming up models...", flush=True)
            embedder.embed_query(cases[0][2])
            if not candidates_only:
                rerank_chunks(cases[0][2], chunks[:20], 5)

        print(f"{len(cases)} queries | {len(chunks)} chunks | {len(document_ids)} JDs")
        for number, topic, query, labels in cases:
            print(f"\nJD {number} | {topic} | {query}", flush=True)
            start = perf_counter()
            lexical = [chunks[index] for index in lexical_indices(query, chunks, 20)]
            lexical_end = perf_counter()
            rankings = {"BM25+": lexical}
            elapsed = {"BM25+": lexical_end - start}
            if qdrant is not None:
                semantic_start = perf_counter()
                points = qdrant.query_points(
                    "evaluation", query=embedder.embed_query(query), limit=20
                ).points
                semantic = [by_id[str(point.id)] for point in points]
                semantic_end = perf_counter()
                if candidates_only:
                    # Keep retrieval fixed across weights, including tie order.
                    rankings_by_weight = [
                        fuse_candidates(lexical, semantic, limit=max(CUTOFFS), lexical_weight=p / 100)
                        for p in (LEXICAL_PERCENTAGES if weight_sweep else (50,))
                    ]
                    for quote, ids in labels.items():
                        ranks = [
                            next((i for i, c in enumerate(fused, 1) if c.chunk_id in ids), None)
                            for fused in rankings_by_weight
                        ]
                        rows.append((number, topic, quote, *ranks))
                    continue
                fused = fuse_candidates(lexical, semantic)
                fusion_end = perf_counter()
                baseline = fused[:5]
                baseline_end = perf_counter()
                reranked = rerank_chunks(query, fused, 5)
                rerank_end = perf_counter()
                rankings["Semantic"] = semantic
                rankings["Hybrid"] = baseline
                rankings["Hybrid + rerank"] = reranked
                elapsed["Semantic"] = semantic_end - semantic_start
                # Charge both paths for the same sequential retrieval and fusion.
                shared = elapsed["BM25+"] + (fusion_end - semantic_start)
                elapsed["Hybrid"] = shared + (baseline_end - fusion_end)
                elapsed["Hybrid + rerank"] = shared + (rerank_end - baseline_end)
                for quote, ids in labels.items():
                    positions = [i for i, c in enumerate(fused, 1) if c.chunk_id in ids]
                    print(f"  Fusion ranks {positions}: {quote}")

            for method, ranking in rankings.items():
                ranked_ids = [chunk.chunk_id for chunk in ranking[:5]]
                relevant = set().union(*labels.values())
                rank = next(
                    (i for i, chunk_id in enumerate(ranked_ids, 1) if chunk_id in relevant),
                    None,
                )
                missed = [quote for quote, ids in labels.items() if ids.isdisjoint(ranked_ids)]
                found = len(labels) - len(missed)
                ms = elapsed[method] * 1000
                rr = 1 / rank if rank else 0
                results[method].append((topic, rr, found, len(labels), ms))
                top = [chunk_names[c] for c in ranked_ids]
                rows.append([
                    number, topic, method, rank, found, len(labels),
                    round(found / len(labels), 6), round(rr, 6), round(ms, 3),
                    *top, *([""] * (5 - len(top))), " | ".join(missed),
                ])
                print(f"  {method:16} first={rank or 'miss'} | evidence={found}/{len(labels)} | {ms:.2f} ms")
                if missed:
                    print(f"    Missing evidence: {'; '.join(missed)}")

        if candidates_only:
            report_candidates(rows, output, weight_sweep)
            return

        if output is not None:
            with output.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(["jd", "topic", "method", "first_rank", "found", "total",
                                 "recall_at_5", "rr_at_5", "latency_ms", "top1", "top2",
                                 "top3", "top4", "top5", "missed"])
                writer.writerows(rows)

        for group in ("skills", "requirements", "overall"):
            print(f"\n{group.title()}")
            for method, records in results.items():
                scores = [record for record in records if group in (record[0], "overall")]
                _, reciprocal_ranks, found, expected, times = zip(*scores)
                hits = sum(rr > 0 for rr in reciprocal_ranks)
                mrr = sum(reciprocal_ranks) / len(scores)
                evidence = sum(found)
                total = sum(expected)
                print(
                    f"  {method:16} Hit@5 {hits}/{len(scores)} | MRR@5 {mrr:.3f}"
                    f" | Evidence recall@5 {evidence}/{total} ({evidence / total:.0%})"
                    f" | Mean latency {sum(times) / len(scores):.2f} ms"
                )
    finally:
        if qdrant is not None:
            qdrant.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=FIXTURES)
    parser.add_argument("--output", type=Path, help="Save evaluation results as CSV.")
    parser.add_argument("--include-development", action="store_true",
                        help="Include JD06–JD14 alongside the original five PDFs.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--lexical-only", action="store_true", help="Run BM25 without loading models.")
    mode.add_argument("--candidates-only", action="store_true",
                      help="Measure evidence recall at fusion ranks 5, 10, 15 and 20 without reranking.")
    mode.add_argument("--weight-sweep", action="store_true",
                      help="Compare five BM25+/semantic RRF weights before reranking.")
    args = parser.parse_args()
    evaluate(args.directory, args.lexical_only, args.output, args.candidates_only,
             args.include_development, args.weight_sweep)
