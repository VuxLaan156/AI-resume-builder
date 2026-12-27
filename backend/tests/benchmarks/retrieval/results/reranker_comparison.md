# MiniLM versus BGE at 15 candidates

MiniLM cut mean search time by 91.0% and recovered four fewer evidence items
than BGE. It met the development targets of 85% evidence recall and mean
latency under two seconds. BGE recovered all 55 labels available in the pool.

| Metric | Multilingual MiniLM | BGE v2-m3 |
|---|---:|---:|
| Evidence Recall@5 | 51/60 (85.0%) | 55/60 (91.7%) |
| Hit@5 | 26/28 (92.9%) | 27/28 (96.4%) |
| MRR@5 | 0.585 | 0.570 |
| Cross-language evidence, 16 queries | 31/34 (91.2%) | 31/34 (91.2%) |
| Same-language evidence, 12 queries | 20/26 (76.9%) | 24/26 (92.3%) |
| Mean reranking alone | 1.398 s | 15.881 s |
| Mean search including reranking | 1.434 s | 15.918 s |
| Median search | 1.477 s | 16.623 s |
| p95 search | 1.990 s | 18.627 s |

MiniLM was faster on all 28 queries. Its slightly higher MRR means the first
useful passage ranked better on average, even though the top five contained
less evidence overall. Both models missed the same five items outside the
candidate pool. MiniLM also dropped the following facts present in BGE's top five.

| Query | Evidence dropped by MiniLM |
|---|---|
| JD05 skills | Nonlinear optimization and Python/PyTorch |
| JD08 requirements | Preferred ISO/IEC 17025 certification or strong knowledge |
| JD13 requirements | Eligibility for fresh graduates and candidates with up to two years of experience |

## Method and checks

The [paired run](rerankers_14jd_k15.csv) used 70 chunks from JD01–14.
JD15–20 stayed reserved. BM25+ and multilingual MiniLM embeddings in Qdrant
each supplied up to 20 results. Reciprocal rank fusion used equal weights
and a rank constant of 60. Both cross-encoders ranked the same ordered
15 candidates for each question and returned five. The encoders were
warmed up, timed sequentially and alternated first position on successive
queries. Each ran once per query on CPU with four PyTorch threads.

The shared search stage averaged 36.74 ms. Total search adds that query's
shared time to each reranker measurement. It excludes model loading, indexing,
database reads and LLM generation. Percentiles use linear interpolation.
With only 28 queries, tail latency and small quality differences are provisional.
This measures retrieval on development job descriptions, not résumé generation.

All 28 candidate lists matched between models. BGE also reproduced the full
ordered top five for every query in the [previous run](retrieval_14jd_k15.csv).
That run averaged 20.35 s. The 11.1× speed comparison uses only the paired
measurements above to avoid mixing machine conditions.

## Reproduction

From the repository root, with the local development text files, original
PDFs and cached model weights, run the following in PowerShell. This rewrites
the paired CSV.

```powershell
$env:HF_HUB_OFFLINE='1'
$env:OMP_NUM_THREADS='4'
.\.venv\Scripts\python.exe -u -X utf8 -m backend.tests.benchmarks.retrieval.compare_rerankers
```

PyTorch 2.15.0+cpu and sentence-transformers 6.3.0 were used. Cached revisions:

- `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` at `1427fd652930e4ba29e8149678df786c240d8825`
- `BAAI/bge-reranker-v2-m3` at `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`
