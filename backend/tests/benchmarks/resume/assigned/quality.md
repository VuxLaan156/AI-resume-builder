# Task 10 · Resume quality on 14 development jobs

**13 of 14 attempts passed mandatory validation and assembled.** The original
prompt passed 2 of 14 under the same local rules. This evaluation uses the
revised [record assignment experiment](report.md) and the default service
with optional model review disabled. The separate hybrid result was 10/14.

| Measure | Result | Interpretation |
|---|---:|---|
| Structured drafts | 14/14 | All saved replies parsed into the expected sections. |
| Valid references | 217/217 | All citation occurrences resolved to selected evidence. Reused IDs count for each claim. |
| Successful generation | 13/14 | JD10 failed when “three” in the source became “3” in the draft. |
| Preserved fields | 91/91 | Exact comparisons for fields copied from the profile on accepted resumes. |
| Disputed claims | 5/172 | Three accepted resumes contain claims judged insufficiently supported. The zero-error goal remains unmet. |
| Supported requirements represented | 70/82 (85.4%) | Across all 14 attempts. On the 13 delivered jobs alone, coverage is 70/78 (89.7%). |
| Drafting latency | 2.245 s mean, 2.006 s median, 3.589 s p95 | Saved client timings. Inclusive linear interpolation for p95. |
| Estimated drafting cost | $0.03328 total, $0.00238 per attempt | 18,810 input and 4,260 output tokens at the [same rates as the previous comparison](report.md). |

## What changed across jobs

- JD02 showed 15 of 16 reference-matched requirements. Its RAG project demonstrated asynchronous APIs and retrieval, but the resume omitted the available prompt injection and privacy work.
- JD06 passed validation with only a title and dates repeated in two claims. It omitted the reference-matched Excel qualification. A valid resume can still be a poor fit.
- JD01 covered 11 of 12 target entries but listed TensorRT against an ONNX and quantization passage. Resolving a citation does not establish factual support.
- JD13 covered 5 of 6 target entries but used Chinese for an English posting. Coverage evaluates meaning across languages. It does not measure language alignment.

## Scoring rules

The [reference labels](../../matching/results/14jd/labels.csv) mark 82 of 242
extracted requirements as matched, 39 partial and 121 unsupported. Only the
82 matched entries are coverage targets. Partial and unsupported qualifications
are excluded to avoid rewarding invented experience. Repeated extraction entries
count separately. Results are pooled across jobs, so longer JDs have more weight.

The coding assistant inspected each target against the printable content and
mapped it to [supporting paths](coverage_labels.csv). Credit requires a direct
mention or a concrete demonstration, allowing translations and equivalent
examples. A skill name alone does not demonstrate participation or work history.
Empty paths mean no credit. The four targets for rejected JD10 receive zero.
Claims disputed in the [prior audit](audit.csv) cannot earn credit. These
judgments and the original labels lack independent human review. The same single
synthetic profile and development jobs were used during prompt tuning.

Copied facts include the synthetic contact name, degree, institution and graduation
date on each delivered resume, plus role, employer, dates and project name when
present. The check excludes omitted sections and generated prose. It measures
agreement with stored values, not the truth of the source. Across all drafts,
the audit disputed 6/183 claims, including one from rejected JD10.

## Reproduce

Run `python -m backend.tests.benchmarks.resume.evaluate_quality` with the original
local snapshots and migrated PostgreSQL database. The [evaluator](../evaluate_quality.py)
replays the saved requests and responses through [assembly](../check_assembly.py),
checks draft hashes and claim paths, and writes [per-job metrics](quality.csv).
Database changes roll back. No provider is contacted. Timing and cost use the
previous live run and exclude retrieval, matching, optional review and database work.
