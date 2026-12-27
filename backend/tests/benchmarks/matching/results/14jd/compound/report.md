# Compound requirements and top-5 evidence

The revised prompt asks the model to check each mandatory component independently,
group alternatives and combine the checks into one decision. The output schema
still records one status per requirement, so the individual checks are unobserved.

| Metric | [Original top 5](../evidence_ids/report.md) | Compound prompt |
| --- | ---: | ---: |
| Correct decisions | 186/242 (76.86%) | 179/242 (73.97%) |
| Macro F1 | 69.52% | 67.20% |
| Partial recall | 18/39 (46.15%) | 20/39 (51.28%) |
| Partial F1 | 44.44% | 45.98% |
| Matched recall | 58/82 (70.73%) | 50/82 (60.98%) |
| Estimated cost | $0.05331 | $0.05426 |

Both runs used gpt-5.4-mini-2026-03-17, the same synthetic candidate and
reference labels, and identical ordered retrieval results for all 14 JDs.
All reports passed validation. Of 32 changed decisions, 10 became correct,
17 became incorrect and 5 switched between incorrect labels.

JD01 R8 and R12 both stayed unsupported despite the AWS EC2 experience.
The reference assigns partial credit for cloud deployment because orchestration
is missing. One run per prompt cannot separate prompt effects from run variation.
The reference labels have no independent human review.

See [predictions](predictions.csv) and [per-JD comparisons](comparison.csv).
Run `python -m backend.tests.benchmarks.matching.benchmark_matching --compound`
for paid calls, skipping saved responses. Run
`python -m backend.tests.benchmarks.matching.score_matching --compound`
to rescore locally.
