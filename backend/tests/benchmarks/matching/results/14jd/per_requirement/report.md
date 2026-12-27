# Per-requirement retrieval across 14 job descriptions

Independent searches produced seven more correct decisions across 242 requirements.
Both workflows used the same synthetic candidate, labels, compound prompt and
gpt-5.4-mini-2026-03-17. Each sent one request per JD. All 28 reports passed validation.

| Metric | [Saved combined query](../compound/report.md) | Per requirement |
| --- | ---: | ---: |
| Correct decisions | 179 | 186 |
| Accuracy | 73.97% | 76.86% |
| Macro F1 | 67.20% | 69.60% |
| Matched F1 | 69.44% | 74.83% |
| Partial F1 | 45.98% | 45.78% |
| Unsupported F1 | 86.17% | 88.19% |
| False unsupported decisions | 23 | 21 |
| Mean portfolio passages per JD | 5 | 9.21 |
| Input tokens | 44,307 | 47,461 |
| Cached input tokens | 0 | 26,752 |
| Output tokens | 4,674 | 4,653 |
| Estimated cost for 14 calls | $0.05426 | $0.03848 |
| Estimated cost without caching | $0.05426 | $0.05653 |
| Mean end-to-end seconds | 3.44 | 7.46 |
| Mean retrieval seconds in a separate offline run | 1.22 | 4.16 |

The new workflow corrected 17 decisions, lost 10 previously correct decisions and
changed five between wrong labels. Five JDs improved, two declined and seven tied.
Partial recall fell from 20/39 to 19/39. Estimated cost without caching rose 4.2%.
The observed savings depend on cache hits.

The combined query used the title and all requirements. The new workflow ran 234
distinct searches across the 14 JDs, keeping the top five per query and merging
by chunk ID in first-seen order. All requirements share the resulting evidence.
Seven JDs returned the entire ten-passage portfolio. The experiment changes both
the order and amount of evidence. One run per workflow and a single synthetic
candidate with unreviewed labels limit how far these results generalize.

The live run overlapped with a local retrieval check, so its timing may be inflated.
The [offline comparison](retrieval.csv) uses cached models, in-memory Qdrant and
preloaded rows in place of PostgreSQL. It measures retrieval alone.

See [per-JD changes](comparison.csv), [predictions](predictions.csv) and [usage](metrics.csv).
Run from the repository root. The middle command makes paid calls for missing runs.

```sh
python -m backend.tests.benchmarks.matching.compare_retrieval
python -m backend.tests.benchmarks.matching.benchmark_matching --per-requirement
python -m backend.tests.benchmarks.matching.score_matching --per-requirement
```

## Batched reranking

The [paired offline run](batch.csv) compared separate rank calls against one predict
call per JD with batches of 32 pairs. It alternated execution order and used four
PyTorch threads. All 234 distinct query rankings had identical ordered top-five
chunk IDs. Merged evidence IDs matched, and all 14 page sequences matched the
saved LLM run. No new LLM calls were made for this check.

| Seconds per JD | Sequential | Batched |
| --- | ---: | ---: |
| Mean reranking | 5.42 | 5.20 |
| Mean full retrieval | 6.07 | 5.83 |
| Median full retrieval | 4.28 | 4.76 |

Batching reduced mean retrieval time by 3.8% and was faster on 8 of 14 JDs.
The median increased. Timings varied widely, so this single run gives limited
evidence of a consistent speedup. Compare timings within this run only.

Reproduce with `python -m backend.tests.benchmarks.matching.compare_retrieval --batch`.

## ONNX Runtime FP32 versus batched PyTorch

The [14-JD comparison](onnx.csv) used four CPU threads, warmed models, batches
of 32 pairs and alternating backend order. Both used the same pinned revision of
`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`. Model loading is excluded.

| Seconds per JD | PyTorch | ONNX FP32 |
| --- | ---: | ---: |
| Mean reranking | 3.83 | 2.99 |
| Median reranking | 3.76 | 3.00 |
| Mean full retrieval | 4.22 | 3.39 |
| Median full retrieval | 4.13 | 3.76 |

ONNX reduced mean retrieval time by 19.5% and was faster on 10 of 14 JDs.
JD13 accounted for roughly 64% of the total time saved. This is one paired run
on one machine. Timing differences from earlier runs reflect different conditions.

All 234 distinct queries returned identical ordered top-five chunk IDs. Merged
evidence matched in order on all 14 JDs and agreed with the saved matching pages.
This checks the input to the LLM. Matching accuracy was not measured again.

ONNX is the default CPU reranker. Set the process environment variable
`RERANKER_BACKEND=torch` before starting the backend to use PyTorch.
The offline benchmark requires both sets of weights in the Hugging Face cache.
To populate it from the repository root with network access, run
`python -c "from backend.app.services.rag import retriever as r; r._onnx_reranker(); r._get_reranker()"`.
Then run `python -m backend.tests.benchmarks.matching.compare_retrieval --onnx`.
