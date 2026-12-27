# Retrieval on 5 and 14 development JDs

## Final top-five results with weighted RRF

On the same 14 development JDs, 28 bilingual queries and 60 evidence
labels, reranking 15 candidates recovered 11 more items across seven
queries than reranking 10. No previously recovered item was lost.
The weights stayed at 50% BM25+ and 50% semantic throughout.

| Method | Evidence Recall@5 | Hit@5 | MRR@5 | Mean CPU time/query |
|---|---:|---:|---:|---:|
| Hybrid without reranking, 15-candidate run | 29/60 (48.3%) | 17/28 | 0.339 | 53.49 ms |
| [Rerank 10](retrieval_14jd_k10.csv) | 44/60 (73.3%) | 23/28 | 0.489 | 7.17 s |
| [Rerank 15](retrieval_14jd_k15.csv) | 55/60 (91.7%) | 27/28 | 0.570 | 20.35 s |

All 112 query-method rows were checked per run. The three methods without
reranking returned identical rankings across runs. All five missing quotes
were outside the first 15 fused candidates. The 91.7% figure was verified
against the returned top five, independently of candidate recall.

These are development results. JD15–20 remain reserved. Timing is from
separate single passes, and even the unchanged methods ran slower during
the second pass. The entire latency increase cannot be attributed to the
candidate count. The app now uses [MiniLM with 15 candidates](reranker_comparison.md).

Reproduce this historical BGE run at commit `b45ec71` in PowerShell from the project root. The
override is local to this benchmark process.

```powershell
$env:HF_HUB_OFFLINE='1'
$env:OMP_NUM_THREADS='4'
@'
from functools import partial
from pathlib import Path
from backend.tests import evaluate_retriever as e
root = Path("backend/tests")
e.fuse_candidates = partial(e.fuse_candidates, limit=15, lexical_weight=0.5)
e.evaluate(root, False, root / "retrieval_14jd_k15.csv", include_development=True)
'@ | .\.venv\Scripts\python.exe -u -X utf8 -
```

## Original 10-candidate comparison

Hybrid search with reranking retrieved **44 of 60 evidence items (73.3%)** on
the expanded set. Its recall on the original questions stayed at 17/21 in
both search pools. It found 27/39 items on the new questions.

## Matched runs

Both runs used 10 fused candidates and returned five chunks. The original
set has 10 queries over 26 chunks. The expanded set has 28 queries over
70 chunks. The six final-test JDs were excluded.

| Method | Evidence Recall@5, 5 → 14 JDs | Hit@5, 5 → 14 | MRR@5, 5 → 14 | Mean ms/query, 5 → 14 |
|---|---:|---:|---:|---:|
| BM25+ | 18/21 (85.7%) → 29/60 (48.3%) | 10/10 → 16/28 | .545 → .351 | 3.63 → 8.18 |
| Semantic | 7/21 (33.3%) → 28/60 (46.7%) | 5/10 → 17/28 | .270 → .374 | 22.50 → 26.63 |
| Hybrid | 11/21 (52.4%) → 29/60 (48.3%) | 8/10 → 17/28 | .400 → .339 | 26.18 → 34.87 |
| Hybrid + rerank | 17/21 (81.0%) → 44/60 (73.3%) | 10/10 → 23/28 | .695 → .489 | 7,813.19 → 7,166.88 |

[Five-JD results](retrieval_5jd_k10.csv) and [14-JD results](retrieval_14jd_k10.csv)
include the top five chunks and missed quotes. The five-JD rerun reproduced
all first relevant ranks and missed quotes in the [earlier 10-candidate run](retrieval_results_10.csv).
The [historical 90.5% result](retrieval_report.md) used 20 candidates.

## What changed

Evidence counts below all use the 14-JD search pool. The final two columns
split the 18 new questions by whether the query and posting languages match.

| Method | Original 10 | New 18 | Same language, 9 | Cross-language, 9 |
|---|---:|---:|---:|---:|
| BM25+ | 10/21 | 19/39 | 15/20 | 4/19 |
| Semantic | 7/21 | 21/39 | 8/20 | 13/19 |
| Hybrid | 10/21 | 19/39 | 15/20 | 4/19 |
| Hybrid + rerank | 17/21 | 27/39 | 17/20 | 10/19 |

Adding competing documents reduced BM25+ coverage on the same questions
from 18 to 10 items. Reranking held coverage steady but MRR fell from .695
to .645. On the new cross-language queries, semantic retrieval alone found
three more items than the reranked system. The language groups ask different
questions, so this is descriptive rather than a controlled translation test.

## Where evidence was lost

| Fused candidates | 5 JDs | 14 JDs |
|---:|---:|---:|
| 5 | 11/21 | 29/60 |
| 10 | 17/21 | 44/60 |
| 15 | 18/21 | 55/60 |
| 20 | 21/21 | 55/60 |

[Five-JD candidate ranks](candidate_recall.csv) and
[14-JD candidate ranks](candidate_recall_14jd.csv) measure coverage before
reranking. The 16 missed quotes on 14 JDs exactly match those missing from
the first 10 fused candidates. Eleven ranked 11–15 and five fell outside
the first 20. The follow-up run above reached the 91.7% upper bound at 15.

## Weighted reciprocal rank fusion

Candidate recall before reranking, pooled over 60 evidence items from 28
queries on 14 development JDs. Weights are BM25+ / semantic. Parentheses
show percentage-point changes from equal weights using unrounded counts.

| Weights | Recall@10 | Recall@15 | Recall@20 |
|---|---:|---:|---:|
| 50/50 | 44/60 · 73.3% | 55/60 · 91.7% | 55/60 · 91.7% |
| 60/40 | 38/60 · 63.3% (−10.0) | 40/60 · 66.7% (−25.0) | 41/60 · 68.3% (−23.3) |
| 40/60 | 45/60 · 75.0% (+1.7) | 50/60 · 83.3% (−8.3) | 51/60 · 85.0% (−6.7) |
| 30/70 | 43/60 · 71.7% (−1.7) | 50/60 · 83.3% (−8.3) | 51/60 · 85.0% (−6.7) |
| 70/30 | 38/60 · 63.3% (−10.0) | 40/60 · 66.7% (−25.0) | 41/60 · 68.3% (−23.3) |

The [per-evidence ranks](weighted_rrf_14jd.csv) reproduce all 60 saved
baseline ranks, including blanks for evidence outside the top 20. At 10,
40/60 gained four items from JD05 and JD09 but lost three from JD03, JD09
and JD13. At 15, equal weights covered every item recovered by the other
settings plus at least five more. This motivated the 15-candidate run above.

Each query reused the same two top-20 lists across weights. Each list adds
its weight divided by (60 + one-based rank) for each returned chunk.
Ties retain insertion order, lexical first. A 60/40 split already gives a
rank-20 match from the heavier list more weight than a rank-1 match from
the lighter list alone (0.60/80 > 0.40/61). This limits interleaving of
single-list candidates. Neither reranking nor generation ran in this sweep.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.retrieval.evaluate_retriever --include-development --weight-sweep --output backend/tests/benchmarks/retrieval/results/weighted_rrf_14jd.csv
```

## Protocol

One timed pass per query after warm-up, CPU, PyTorch 2.15.0, four OpenMP
threads. BM25+ and multilingual MiniLM with in-memory Qdrant each return
up to 20 chunks. Reciprocal rank fusion uses constant 60. BGE reranker v2-m3
selects the final five. Timings exclude model loading, indexing and generation.
Recall pools distinct labeled quotes per query. Hit counts queries with any
matching chunk. MRR averages reciprocal first matching rank, zero for a miss.

Use commit `b45ec71` for these historical BGE commands with cached models and local development snapshots.

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:OMP_NUM_THREADS = "4"
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.retrieval.evaluate_retriever --include-development --output backend/tests/benchmarks/retrieval/results/retrieval_14jd_k10.csv
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.retrieval.evaluate_retriever --output backend/tests/benchmarks/retrieval/results/retrieval_5jd_k10.csv
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.retrieval.evaluate_retriever --include-development --candidates-only --output backend/tests/benchmarks/retrieval/results/candidate_recall_14jd.csv
```
