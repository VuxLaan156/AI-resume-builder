# Reranker contribution on five job descriptions

## Candidate recall before reranking

Across ten queries, the first fused rank of each [evidence quote](candidate_recall.csv)
determines whether the reranker gets to see it. Each quote counts once, even if
several chunks contain it. A blank rank means no match in the first 20.

| Candidates | Evidence before reranking | Evidence in the earlier reranked top 5 |
|---:|---:|---:|
| 5 | 11/21 (52.4%) | No run |
| 10 | 17/21 (81.0%) | [17/21](retrieval_results_10.csv) |
| 15 | 18/21 (85.7%) | [16/21](retrieval_results_15.csv) |
| 20 | 21/21 (100%) | [19/21](retrieval_results.csv) |

At the original limit of 10, all four misses occurred before reranking.
JD 2's backend requirement ranked 11th, JD 3's vision libraries ranked 16th,
and two JD 5 education or experience quotes ranked 18th. With 20 candidates,
the reranker dropped both JD 5 skills quotes from rank 7 out of the top five.

Run the candidate benchmark without loading the reranker.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.retrieval.evaluate_retriever --candidates-only --output backend/tests/benchmarks/retrieval/results/candidate_recall.csv
```

## Earlier benchmark with 20 candidates

Reranking recovered **8 additional evidence items** across six queries.
Evidence Recall@5 rose from 11/21 to 19/21 (+38.1 percentage points)
and MRR@5 rose by 0.225. Four queries had unchanged evidence coverage.
No query lost a labeled fact. The cost was **21.37 seconds extra per
query** on this CPU.

| Method | Skills | Requirements | Evidence Recall@5 | Hit@5 | MRR@5 | Mean latency |
|---|---:|---:|---:|---:|---:|---:|
| BM25+ | 9/10 | 9/11 | 18/21 (85.7%) | 10/10 | 0.545 | 3.08 ms |
| Semantic | 2/10 | 5/11 | 7/21 (33.3%) | 5/10 | 0.270 | 30.86 ms |
| Hybrid | 5/10 | 6/11 | 11/21 (52.4%) | 8/10 | 0.400 | 33.99 ms |
| Hybrid + rerank | 8/10 | 11/11 | 19/21 (90.5%) | 9/10 | 0.625 | 21,403.97 ms |

## Where the ranking changed

- For JD 4 requirements, the chunk containing both facts moved from
  fusion rank 8 to reranked rank 4. This was the only new query hit.
- For JD 5 skills, BM25+ ranked the chunk covering nonlinear optimization
  and Python with PyTorch third. Fusion placed it seventh. The reranker
  saw it but left it outside the top five. Both hybrid paths missed both facts.
- For JD 2 skills, the first relevant chunk stayed first, yet reranking
  recovered the missing framework names from fusion rank 8. MRR alone
  would miss this gain.

BM25+ is a strong choice for interactive skills lookup. Reranked hybrid
retrieval covered all 11 requirements and may justify the delay for batch
extraction. Its overall advantage over BM25+ was only one net fact.
Validate on more JDs and target hardware before changing production defaults.
The labels measure selected source facts, not generated answer quality.

## Method and reproduction

Ten English and Vietnamese queries searched all 26 chunks from five PDFs.
Each JD had one skills query and one requirements query. A label matches
a quote on the specified JD page, counted once even across overlapping
chunks. Recall pools all 21 labels. Hit@5 counts queries with any matching
chunk. MRR@5 averages the reciprocal first matching rank, with zero for misses.

BM25+ and multilingual MiniLM cosine search in in-memory Qdrant each
returned up to 20 chunks. Both hybrid paths shared the same reciprocal
rank fusion (k=60). One took the first five directly. The other used
BAAI/bge-reranker-v2-m3 to select five from the same top 20.

One timed pass per query after a warm-up on an Intel Core i7-13620H,
PyTorch 2.15.0 CPU, four OpenMP threads. Both hybrid estimates include
the same serial lexical search, query embedding, vector search and fusion
time plus their own selection step. Timings exclude model loading, corpus
indexing, database reads and generation. They are indicative on this machine.

[Per-query results](retrieval_results.csv) include ranks, missed quotes and
latency. JDn-Cm identifies JD n and the one-based chunk index m across the
full corpus in JD order. The current default is [MiniLM with 15 candidates](reranker_comparison.md).
Use commit `b45ec71` and cached models to reproduce the historical 10-candidate BGE results.

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:OMP_NUM_THREADS = "4"
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.retrieval.evaluate_retriever --output backend/tests/benchmarks/retrieval/results/retrieval_results_10.csv
```
