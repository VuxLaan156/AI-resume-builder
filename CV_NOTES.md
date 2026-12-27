# AI Resume Builder — CV achievements

**Python · FastAPI · PostgreSQL · SQLAlchemy · Qdrant · BM25+ · multilingual MiniLM · GPT-5.4 mini**

Built a backend that extracts job requirements, searches English and Vietnamese documents, and links candidate matches to supporting profile fields or document passages.

## CV bullets

- Increased the number of drafts passing deterministic validation from **2/14 to 13/14** on a development set by revising the prompt and restricting each work or project entry to its own evidence IDs, eliminating **59** record and section assignment errors.
- Raised job requirement extraction recall from **82.7% to 98.8%** across 162 manually labeled facts in five Vietnamese job descriptions by detecting section boundaries, preserving complete clauses, and filtering out job duties.
- Cut mean CPU search latency by **91%** (15.92 s to 1.43 s) by replacing BGE with multilingual MiniLM for reranking, achieving **85% Recall@5** across 28 English and Vietnamese development queries.
- Replaced model-copied quotes with server-verified evidence IDs and revised the matching prompt, increasing valid reports from **11/14 to 14/14** and reducing estimated matching API cost by **15.4%** on a single-profile benchmark.

### Alternative bullet for backend roles

- Built authenticated FastAPI endpoints for job analysis and candidate matching, persisted validated results and citations in PostgreSQL JSONB, and enabled users to reopen saved analyses without another model call.

## Before and after

| Metric | Baseline | Revised | Change |
|---|---:|---:|---:|
| Facts extracted | 134/162 | 160/162 | 26 more facts |
| Facts extracted with the correct requirement level | 116/162 | 158/162 | 42 more correct |
| Mean CPU search time | 15.918 s | 1.434 s | 91.0% lower |
| Cross-language evidence recovered in the top five | 31/34 | 31/34 | 91.2% in both runs |
| Overall evidence Recall@5 | 91.7% | 85.0% | 6.7 percentage points lower |
| Valid matching reports | 11/14 | 14/14 | 3 more reports |
| Delivered decisions agreeing with reference labels | 152/242 | 186/242 | 34 more correct |
| End-to-end matching macro F1 | 60.69% | 69.52% | 8.83 percentage points higher |
| Matching output tokens across 14 jobs | 7,635 | 4,672 | 38.8% fewer |
| Estimated matching API cost per job | $0.004502 | $0.003808 | 15.4% lower |

Each comparison uses its own development benchmark. The extraction, retrieval, and matching scores measure different tasks.

## Interview context

### Resume generation and evaluation

The [default validation benchmark](backend/tests/benchmarks/resume/assigned/quality.md)
used the same 14 jobs and one synthetic candidate before and after the change.
All 217 revised citation references resolved. The 13 assembled resumes preserved
91 checked profile fields, including dates, employers and education.
Five of 172 accepted claims still lacked sufficient cited support in an
assistant audit. The rejected draft used the digit 3 where its source said
“three”. Acceptance measures backend validation and assembly, not a hiring outcome.

The assistant scored 70 of 82 reference-matched requirements as represented
across the 14 jobs. This counts the rejected job as zero. Scores are development
estimates without independent human review. Mean draft latency was 2.245 seconds
and estimated drafting cost was $0.00238 per attempt, excluding retrieval,
matching and optional review.

### Why evidence IDs helped

The model sometimes altered a quote while copying it, causing the validator to reject the whole report. The revised matcher asks for evidence IDs and resolves them to original text on the server. Of the 34 additional correct decisions, 29 came from the three previously rejected reports. Before validation, agreement rose from 73.97% to 76.86%. The main gain was delivering more usable reports.

The [matching baseline](backend/tests/benchmarks/matching/results/14jd/report.md) used one synthetic bilingual candidate and 14 job descriptions. A coding assistant assigned the 242 reference labels without independent human review. Rejected reports received zero credit. The [evidence ID comparison](backend/tests/benchmarks/matching/results/14jd/evidence_ids/report.md) changed both the prompt and citation format. Cost estimates cover matching only, excluding extraction and local compute.

### Why return five passages

In the [five versus ten passage experiment](backend/tests/benchmarks/matching/results/14jd/top10/report.md), doubling the evidence corrected 13 decisions but lost 16 previously correct ones. Keeping five passages gave higher agreement (76.86% versus 75.62%) and lower mean handler time (3.57 s versus 4.01 s).

### Extraction and retrieval trade-offs

The extraction work covered English and Vietnamese heading detection, requirements spanning page breaks, filtering job duties and preserving alternatives. Three regression tests passed. The evaluation compared one run per revision on the same five documents used for tuning. The final run captured 160 of 162 facts and classified 158 correctly. These are development-set recall figures. The JD API now defaults to GPT-5.4 mini.

The [paired CPU benchmark](backend/tests/benchmarks/retrieval/results/reranker_comparison.md) compared both cross-encoders on the same 15 candidates per query, using 50/50 reciprocal rank fusion of BM25+ and Qdrant semantic search. MiniLM recovered 51 of 60 evidence items versus BGE’s 55, a 6.7 percentage point drop. Both found 31 of 34 cross-language items. MiniLM reached 92.9% Hit@5, 0.585 MRR@5 and 1.99 s p95. The app now reranks 15 candidates with MiniLM and returns five.

The 91% reduction compares BGE and MiniLM at the same cutoff in a paired experiment, not the old 10-candidate deployment. Latency includes search and reranking after warm-up. It excludes model loading, database reads and generation. Each query ran once per model. Six reserved test JDs remain unevaluated.

See [extraction results](backend/tests/benchmarks/extraction/results/extraction_report.md) and [retrieval results](backend/tests/benchmarks/retrieval/results/retrieval_report.md). Branch `feature/candidate-recall` includes commits `a4fed75` and `49b9719`.
