# Evidence IDs and revised prompt vs. copied quotes

All 14 reports passed validation. The matcher delivered 34 more correct
decisions, 29 from the three previously rejected reports and five net from
the other 11. Every JD retrieved the identical five portfolio passages in
the same order. The scorer verified the model version, requirement digests
and reference labels against the [baseline](../report.md).

| Metric | Baseline | Evidence IDs |
|---|---:|---:|
| Reports accepted | 11/14 | 14/14 |
| Delivered accuracy across requirements | 152/242 (62.81%) | 186/242 (76.86%) |
| Accuracy before validation | 179/242 (73.97%) | 186/242 (76.86%) |
| Accuracy on the 11 common accepted JDs | 152/201 (75.62%) | 157/201 (78.11%) |
| End-to-end macro F1 | 60.69% | 69.52% |
| Partial F1 before validation | 41.38% | 44.44% |
| Mean handler seconds | 3.998 | 3.565 |
| p50 seconds | 4.497 | 3.879 |
| p95 seconds | 6.129 | 4.558 |
| Mean retrieval seconds | 1.173 | 0.730 |
| Mean API seconds | 2.808 | 2.812 |
| Input tokens | 38,231 | 43,047 |
| Output tokens | 7,635 | 4,672 |
| Estimated USD per JD | 0.004502 | 0.003808 |
| Estimated USD total | 0.063031 | 0.053309 |

Handler latency fell 10.8%, almost entirely due to faster measured retrieval
despite unchanged code and results. Mean API time was effectively flat. These
single runs cannot establish a prompt speedup. Estimated cost fell 15.4%
because lower output usage outweighed the longer input. Both runs used the
same standard rates ($0.75 input and $4.50 output per million tokens, no
cached tokens), excluding prior extraction and local compute.

## Per-JD comparison

Correct counts use all extracted requirements and give zero credit for a
rejected report. Each time and cost pair is baseline → new.

| JD | Correct / total | Seconds | Estimated USD |
|---|---|---|---|
| 01 | 12 → 11 / 15 | 6.21 → 4.25 | 0.005344 → 0.003518 |
| 02 | rejected → 16 / 18 | 6.09 → 4.31 | 0.005241 → 0.003960 |
| 03 | 26 → 26 / 28 | 4.54 → 4.17 | 0.005405 → 0.005092 |
| 04 | 18 → 19 / 26 | 4.91 → 4.08 | 0.005770 → 0.004867 |
| 05 | 13 → 11 / 22 | 5.91 → 4.23 | 0.006937 → 0.004571 |
| 06 | 4 → 4 / 5 | 1.97 → 1.97 | 0.001541 → 0.001790 |
| 07 | 9 → 9 / 13 | 2.82 → 3.00 | 0.004079 → 0.004125 |
| 08 | 7 → 11 / 13 | 4.79 → 3.08 | 0.003695 → 0.003075 |
| 09 | rejected → 10 / 18 | 4.57 → 4.16 | 0.004764 → 0.004392 |
| 10 | 13 → 14 / 18 | 3.85 → 3.68 | 0.004184 → 0.003659 |
| 11 | rejected → 3 / 5 | 1.39 → 2.38 | 0.001613 → 0.001777 |
| 12 | 13 → 13 / 15 | 2.46 → 3.34 | 0.003440 → 0.003531 |
| 13 | 31 → 31 / 37 | 4.46 → 5.03 | 0.007914 → 0.006237 |
| 14 | 6 → 8 / 9 | 2.02 → 2.25 | 0.003106 → 0.002716 |

## Interpretation

The model selects field or passage IDs. The server resolves original text.
The prompt clarifies AND/OR, illustrative examples, transferable skills,
duration and partial evidence. Both changes were tested together.
A valid ID proves provenance only. Citation relevance was not independently
scored. Partial matches remain difficult. Of 39 partial references, 18 were
correct, nine were marked matched and 12 unsupported.

The same synthetic profile and assistant-assigned development labels were
used throughout. There was no independent human review. The prompt was
revised after inspecting baseline errors. JD15–20 remain held out.
Latency covers the warm handler, including PostgreSQL, in-memory Qdrant,
reranking and one GPT-5.4 mini request per JD. See the baseline for details.

## Reproduce

From the repository root with the backend environment, local migrated
PostgreSQL, cached models, original JD01–14 extraction JSONs and
OPENAI_API_KEY, run `python -m backend.tests.benchmarks.matching.benchmark_matching`.
This incurs paid calls and skips cached runs. Use a fresh evidence_ids/runs
directory for a new experiment. Run `python -m backend.tests.benchmarks.matching.score_matching`
offline to produce the [paired comparison](comparison.csv),
[per-call metrics](metrics.csv) and [decisions](predictions.csv).
Raw responses and text review files are excluded from Git.
