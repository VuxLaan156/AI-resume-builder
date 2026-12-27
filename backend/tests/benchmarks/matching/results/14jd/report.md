# Candidate–JD matching benchmark

This is the original quote-based baseline. See the [evidence ID comparison](evidence_ids/report.md)
for the subsequent run with the same candidate and labels.

The endpoint returned 11 of 14 reports. It delivered 152 correct decisions out of
242 extracted requirements (62.81%). Three rejected reports account for 41
unanswered requirements, including 27 correct raw classifications. Citation
formatting is the first reliability issue to fix.

| Scope | Correct | Accuracy | Macro F1 |
|---|---:|---:|---:|
| All requirements, including unanswered | 152/242 | 62.81% | 60.69% |
| Only the 11 accepted reports | 152/201 | 75.62% | 67.54% |
| GPT statuses before validation, diagnostic only | 179/242 | 73.97% | 66.39% |

Accuracy weights each requirement equally. Averaging the 14 JD accuracies
equally gives 58.11%. The most frequent reference class, unsupported, accounts
for 121 of 242 requirements. The partial class is the weakest on accepted
reports (42.67% F1, compared with 71.15% matched and 88.79% unsupported).

| Reference / delivered | Matched | Partial | Unsupported | No report |
|---|---:|---:|---:|---:|
| Matched | 37 | 18 | 3 | 24 |
| Partial | 6 | 16 | 12 | 5 |
| Unsupported | 3 | 7 | 99 | 12 |

## Per-JD results

Raw counts include decisions that failed evidence validation. The last
column is estimated USD for matching only. All calls incurred cost.

| JD | Role | Raw correct | Delivered accuracy | Seconds | USD |
|---|---|---:|---:|---:|---:|
| 01 | AI & ML | 12/15 | 80.0% | 6.210 | 0.005344 |
| 02 | Generative AI & LLM | 16/18 | Rejected | 6.085 | 0.005241 |
| 03 | Computer vision | 26/28 | 92.9% | 4.537 | 0.005405 |
| 04 | MLOps | 18/26 | 69.2% | 4.907 | 0.005770 |
| 05 | AI research | 13/22 | 59.1% | 5.908 | 0.006937 |
| 06 | Payment accountant | 4/5 | 80.0% | 1.966 | 0.001541 |
| 07 | Pastry chef | 9/13 | 69.2% | 2.824 | 0.004079 |
| 08 | Testing consultation lead | 7/13 | 53.8% | 4.789 | 0.003695 |
| 09 | Quality engineer | 8/18 | Rejected | 4.565 | 0.004764 |
| 10 | Import/export specialist | 13/18 | 72.2% | 3.850 | 0.004184 |
| 11 | Quantity surveyor | 3/5 | Rejected | 1.391 | 0.001613 |
| 12 | Field sample officer | 13/15 | 86.7% | 2.459 | 0.003440 |
| 13 | Firmware/software | 31/37 | 83.8% | 4.458 | 0.007914 |
| 14 | Air export agent | 6/9 | 66.7% | 2.017 | 0.003106 |

| Stage in seconds | Mean | p50 | p95 |
|---|---:|---:|---:|
| Matching handler | 3.998 | 4.497 | 6.129 |
| Hybrid search and reranking | 1.173 | 1.341 | 2.179 |
| OpenAI request | 2.808 | 2.587 | 4.547 |

The 14 sequential calls took 55.97 seconds inside the handler. Inclusive
percentiles are indicative with this sample size. GPT-5.4 mini (2026-03-17,
default tier) used 38,231 input tokens, zero cached tokens and 7,635 output
tokens. At [OpenAI standard rates](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
of $0.75 input, $0.075 cached input and $4.50 output per million tokens,
estimated cost was $0.063031 total or $0.004502 per attempted JD. Account
adjustments, local compute and prior JD extraction are excluded.

## Error analysis

- JD02 R7 added an ellipsis before Qdrant. JD09 R18 joined two date fields
  with JSON labels. JD11 R4 included the graduation date field name. These
  quotes fail exact substring checks and invalidate their entire report.
  A follow-up experiment could return field or passage IDs and resolve the
  original text server-side while retaining strict verification.
- JD01 R3 missed math coursework on portfolio page 1. Retrieval selected pages
  9, 5, 4, 10 and 6. The model had no access to that passage.
- JD01 R9 shows label ambiguity. The reference treats ONNX and INT8 as
  sufficient examples of inference optimization. The model called this partial.
  Independent review is especially useful for examples and grouped criteria.

## Protocol and limits

Base commit cfacad0. One synthetic bilingual ML engineer with three years of
experience, structured PostgreSQL records and ten pre-chunked portfolio
passages. The benchmark invokes the production FastAPI handler directly,
including saved analysis lookup, hybrid search, GPT and validation. It uses
rollback-only PostgreSQL records, in-memory Qdrant, warmed local embedding
and reranking models, 50/50 RRF, up to 15 candidates and five returned
passages. Ten available passages cap the shortlist at ten. Timings exclude
startup, indexing, authentication, HTTP routing and response serialization.

[Reference labels](labels.csv) were assigned by the coding assistant before
the calls against the [full candidate](candidate.json), without independent
human review. Matched requires evidence for necessary conditions, partial
requires some relevant evidence, and unsupported means no positive evidence.
OR alternatives can satisfy an item individually. The unit is one saved
extraction entry, including overlapping skill and experience entries. This
measures agreement on saved requirements, not extraction quality, citation
relevance or hiring suitability. One profile and many unrelated roles limit
generalization. JD15–20 were excluded.

## Reproduction

The baseline CSVs are frozen. The current benchmark runs the evidence ID
matcher and writes to a separate directory. See the comparison for commands.
Raw responses and the text review CSV remain local to avoid committing employer text.

See [per-call metrics](metrics.csv) and [requirement decisions](predictions.csv).
