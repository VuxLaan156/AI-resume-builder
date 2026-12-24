# AI Resume Builder

## CV bullets

- Improved job description extraction with section-aware prompts and filtering in Python. On five Vietnamese job descriptions, GPT-5.4 mini recovered 98.8% of 162 manually labeled facts, up from 82.7%. Recall with the correct requirement level rose from 71.6% to 97.5%.
- Cut mean CPU retrieval latency by 91% (15.92 s to 1.43 s) by switching from BGE to multilingual MiniLM, achieving 85% evidence Recall@5 across 28 English and Vietnamese development queries on 14 job descriptions.

## Interview context

The extraction work covered English and Vietnamese heading detection, requirements spanning page breaks, filtering job duties and preserving alternatives. Three regression tests passed. The evaluation compared one run per revision on the same five documents used for tuning. The final run captured 160 of 162 facts and classified 158 correctly. These are development-set recall figures. The JD API now defaults to GPT-5.4 mini.

The [paired CPU benchmark](backend/tests/reranker_comparison.md) compared both cross-encoders on the same 15 candidates per query, using 50/50 reciprocal rank fusion of BM25+ and Qdrant semantic search. MiniLM recovered 51 of 60 evidence items versus BGE’s 55, a 6.7 percentage point drop. Both found 31 of 34 cross-language items. MiniLM reached 92.9% Hit@5, 0.585 MRR@5 and 1.99 s p95. The app now reranks 15 candidates with MiniLM and returns five.

The 91% reduction compares BGE and MiniLM at the same cutoff in a paired experiment, not the old 10-candidate deployment. Latency includes search and reranking after warm-up. It excludes model loading, database reads and generation. Each query ran once per model. Six reserved test JDs remain unevaluated.

See [extraction results](backend/tests/extraction_report.md) and [retrieval results](backend/tests/retrieval_report.md). Branch `feature/candidate-recall` includes commits `a4fed75` and `49b9719`.
