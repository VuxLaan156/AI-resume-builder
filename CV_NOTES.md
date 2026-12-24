# AI Resume Builder

## CV bullets

- Improved job description extraction with section-aware prompts and filtering in Python. On five Vietnamese job descriptions, GPT-5.4 mini recovered 98.8% of 162 manually labeled facts, up from 82.7%. Recall with the correct requirement level rose from 71.6% to 97.5%.
- Built a bilingual retrieval benchmark with 28 queries across 14 job descriptions. Improved evidence Recall@5 from 48.3% to 91.7% by reranking 15 hybrid search candidates with a cross-encoder.

## Interview context

The extraction work covered English and Vietnamese heading detection, requirements spanning page breaks, filtering job duties and preserving alternatives. Three regression tests passed. The evaluation compared one run per revision on the same five documents used for tuning. The final run captured 160 of 162 facts and classified 158 correctly. These are development-set recall figures. Production uses NVIDIA and its accuracy remains unverified.

The [14-JD benchmark](backend/tests/retrieval_comparison.md) used BM25+, multilingual MiniLM, Qdrant and equal-weight reciprocal rank fusion. Hybrid search alone recovered 29 of 60 labels. BGE reranking recovered 44 with 10 candidates and 55 with 15 candidates. Mean CPU latency was 7.17 and 20.35 seconds per query respectively in separate runs. Production retained the 10-candidate cutoff. The six reserved test JDs were excluded.

See [extraction results](backend/tests/extraction_report.md) and [retrieval results](backend/tests/retrieval_report.md). Branch `feature/candidate-recall` includes commits `a4fed75` and `49b9719`.
