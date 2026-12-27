# Top-5 vs. top-10 candidate evidence

Keep top-5 as the default. Across 242 requirements, top-10 corrected 13 decisions
but lost 16 previously correct ones. Seven more changed between incorrect labels.
Five JDs improved, five declined and four tied. Both runs delivered 14 valid reports.

| Metric | Top-5 | Top-10 |
|---|---:|---:|
| Accuracy | 186/242 (76.86%) | 183/242 (75.62%) |
| Partial precision | 42.86% | 37.74% |
| Partial recall | 46.15% | 51.28% |
| Partial F1 | 44.44% | 43.48% |
| Macro F1 | 69.52% | 68.60% |
| Mean seconds | 3.565 | 4.011 |
| p50 seconds | 3.879 | 3.878 |
| p95 seconds | 4.558 | 6.030 |
| Mean retrieval seconds | 0.730 | 1.218 |
| Mean OpenAI seconds | 2.812 | 2.775 |
| Total input tokens | 43,047 | 46,759 |
| Cached input tokens | 0 | 37,632 |
| Total output tokens | 4,672 | 4,701 |
| Estimated USD per JD with reported cache usage | 0.003808 | 0.002202 |
| Estimated USD per JD without caching | 0.003808 | 0.004016 |
| Total estimated USD with reported cache usage | 0.053309 | 0.030822 |

Top-10 identified two more true partial matches (20 vs. 18) and added nine
false positives (33 vs. 24). It cited passages ranked 6–10 in 25 decisions
across seven JDs. For example, JD01 R3 recovered the coursework on page 1,
which ranked eighth. More context also coincided with a shift toward
partial decisions on fully supported requirements (24 vs. 15).

## Per-JD results

Each pair reads top-5 → top-10. A dash indicates no predicted or reference
partial items. Pooled F1 uses all 242 requirements. Per-JD F1 can be volatile
with very few partial items.

| JD | Accuracy % | Partial F1 % | Handler seconds | Estimated USD with cache |
|---|---:|---:|---:|---:|
| JD01 | 73.3 → 80.0 | 0.0 → 0.0 | 4.25 → 5.34 | 0.003518 → 0.002035 |
| JD02 | 88.9 → 94.4 | — → 0.0 | 4.31 → 4.73 | 0.003960 → 0.002221 |
| JD03 | 92.9 → 85.7 | 66.7 → 0.0 | 4.17 → 6.03 | 0.005092 → 0.002838 |
| JD04 | 73.1 → 76.9 | 54.5 → 60.0 | 4.08 → 3.82 | 0.004867 → 0.002776 |
| JD05 | 50.0 → 59.1 | 15.4 → 30.8 | 4.23 → 5.21 | 0.004571 → 0.002505 |
| JD06 | 80.0 → 60.0 | 100.0 → 0.0 | 1.97 → 2.23 | 0.001790 → 0.002002 |
| JD07 | 69.2 → 69.2 | 0.0 → 0.0 | 3.00 → 3.82 | 0.004125 → 0.001645 |
| JD08 | 84.6 → 61.5 | 66.7 → 28.6 | 3.08 → 3.44 | 0.003075 → 0.001650 |
| JD09 | 55.6 → 50.0 | 36.4 → 42.9 | 4.16 → 3.96 | 0.004392 → 0.002253 |
| JD10 | 77.8 → 83.3 | 72.7 → 88.9 | 3.68 → 2.99 | 0.003659 → 0.002016 |
| JD11 | 60.0 → 60.0 | 0.0 → 0.0 | 2.38 → 1.86 | 0.001777 → 0.002017 |
| JD12 | 86.7 → 86.7 | 0.0 → 0.0 | 3.34 → 3.93 | 0.003531 → 0.001754 |
| JD13 | 83.8 → 83.8 | 61.5 → 70.0 | 5.03 → 6.03 | 0.006237 → 0.003825 |
| JD14 | 88.9 → 66.7 | 0.0 → 0.0 | 2.25 → 2.76 | 0.002716 → 0.001286 |

## Controls and limitations

The saved [top-5 baseline](../evidence_ids/report.md) and new top-10 run used
the same synthetic candidate, saved JD analyses, assistant-assigned labels,
evidence-ID prompt, GPT-5.4 mini snapshot, 50/50 RRF and MiniLM reranker.
Only the benchmark's final passage limit changed. All 14 ordered top-five
prefixes matched exactly. The portfolio has ten passages, so top-10 included
every passage. The structured profile was always available. JD15–20 were excluded.

Warm handler timings include database lookup, in-memory Qdrant, reranking,
one API call and validation. Percentiles use inclusive interpolation. Each
setting was measured once per JD at different times. Retrieval time varied
even though the same ten candidates were scored. These data cannot establish
a consistent latency penalty or a general accuracy difference.

Both estimates use the baseline prices per million tokens of $0.75 for
uncached input, $0.075 for cached input and $4.50 for output. The no-cache
column in the [paired CSV](comparison.csv) reprices the observed tokens.
It is a sensitivity calculation. The top-5 baseline incurred no new charges.

Run `python -m backend.tests.benchmarks.matching.benchmark_matching --top-k 10` under the
[baseline setup](../evidence_ids/report.md) for paid calls with existing runs
skipped. Then run `python -m backend.tests.benchmarks.matching.score_matching --top-k 10`
offline with the baseline CSVs and local responses. The scorer checks
requirement digests, labels, model identity and passage counts.

[Per-call usage and timing](metrics.csv) · [Requirement predictions](predictions.csv)
