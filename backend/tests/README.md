# Backend tests

Run commands from the repository root with the project virtual environment active.

```sh
python -m unittest discover -s backend/tests
```

- [unit](unit/) contains isolated tests.
- [integration](integration/) contains persistence tests. Set `JD_TEST_POSTGRES=1` only with a migrated test database.
- [fixtures](fixtures/) holds the five PDFs, extraction labels and [JD corpus](fixtures/jd_corpus/README.md).
- [benchmarks](benchmarks/) groups scripts by feature. Each suite keeps its reports and CSVs in `results/`.

## Benchmark results

| Suite | Reports |
| --- | --- |
| [Matching](benchmarks/matching/) | [Top 5](benchmarks/matching/results/14jd/evidence_ids/report.md) · [Top 10](benchmarks/matching/results/14jd/top10/report.md) |
| [Extraction](benchmarks/extraction/) | [Five PDFs](benchmarks/extraction/results/extraction_report.md) · [14 JDs](benchmarks/extraction/results/extraction_14jd/report.md) · [Groq](benchmarks/extraction/results/groq_120b/report.md) |
| [Retrieval](benchmarks/retrieval/) | [Retrieval comparison](benchmarks/retrieval/results/retrieval_comparison.md) · [Rerankers](benchmarks/retrieval/results/reranker_comparison.md) |

To review matching errors, filter [predictions.csv](benchmarks/matching/results/14jd/evidence_ids/predictions.csv) where `expected` and `predicted` differ. The local `review_local.csv` next to it includes requirement text and evidence quotes.

## Offline checks

Scoring requires local extraction responses and matching runs. The expanded retrieval check uses the local development corpus. These files are ignored by Git.

```sh
python -m backend.tests.benchmarks.matching.score_matching
python -m backend.tests.benchmarks.matching.score_matching --top-k 10
python -m backend.tests.benchmarks.retrieval.evaluate_retriever --include-development --lexical-only
```

See the reports for live benchmark commands. Running `matching.benchmark_matching` or `extraction.smoke` can incur API charges.
