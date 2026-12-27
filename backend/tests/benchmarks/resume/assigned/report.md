# Resume generation after server-side record assignment

**10 of 14 drafts passed the full hybrid checks and assembled, up from 2 of 14.** This is an increase from 14.3% to 71.4% (+57.1 percentage points). Nine jobs gained a pass, JD07 stayed accepted, and JD12 lost its pass. JD01, JD09 and JD10 were rejected in both runs.

The server now chooses which employment and project records can receive bullets. Each permitted record gets its own JSON array with an allowlist of evidence IDs. A project cannot become an employer. Document passages can inform the summary and skills but cannot create job or project records. The server reconstructs the existing ResumeDraft structure and retains the original reference, number and review checks. The prompt also discourages inflated proficiency and asks for a factual summary when evidence is sparse.

## Comparison

Numbers in each cell are previous → revised. Times are mean seconds per attempted job for generation plus validation. USD estimates include every attempt, including rejections.

| Validator | Accepted | Unsupported claims in accepted output | Accepted drafts with disputed claims | Mean seconds | USD for 14 attempts |
|---|---:|---:|---:|---:|---:|
| Deterministic | 2 → 13 | 1/10 → 5/172 (2.9%) | 1 → 3 | 3.076 → 2.245 | 0.03719 → 0.03328 |
| LLM only | 11 → 10 | 11/149 → 3/117 (2.6%) | 7 → 2 | 5.024 → 4.027 | 0.06544 → 0.05844 |
| Hybrid | 2 → 10 | 1/10 → 3/117 (2.6%) | 1 → 2 | 3.299 → 3.905 | 0.03878 → 0.05681 |

- All drafts were nonempty, up from 13. Record or section mismatches fell from 59 occurrences in 11 drafts to zero. The old LLM-only pass count included nine structurally invalid drafts. All ten new LLM passes also cleared the local rules.
- Across all drafts, citation gaps fell from 16/189 (8.5%) to 6/183 (3.3%). The number of hybrid passes with no disputed claims rose from 1 to 8. Among accepted drafts the denominator changed substantially, so the rates alone are a poor measure of generator quality.
- Hybrid now reviews 13 drafts instead of two. Validation alone averaged 1.660 s across all attempts and cost $0.02354, versus 0.223 s and $0.00159 before. Despite the higher total, estimated cost per hybrid pass fell from $0.01939 to $0.00568. Generation alone averaged 2.245 s and cost $0.03328, down from 3.076 s and $0.03719.
- The benchmark paid for 14 drafts and 14 reviews, shared by all three scenarios. Estimated total for this rerun was $0.05844. The hybrid scenario excludes JD10’s standalone review because local validation rejected it first.

## What acceptance means

A hybrid pass means that JSON parsing, citation and record checks, numeric comparisons, owner-scoped database checks and the model’s factual review all succeeded. A replay through generate_resume produced a ResumeContent object with separate citations. An accepted draft still needs editorial review. It says nothing about an employer’s decision, ATS ranking or the candidate's suitability.

| Job | Hybrid outcome | What to check |
|---|---|---|
| JD01 | Rejected | TensorRT appeared without support in the ONNX/INT8 evidence. |
| JD02 | Accepted | Job and project both assembled. Vietnamese summary and English bullets need a language pass. |
| JD03 | Accepted | No employment or project entry. The summary appears to overstate Python package authorship. |
| JD04 | Accepted | The summary repeats employment bullets. |
| JD05 | Accepted | Both employment and project records assembled. |
| JD06 | Accepted | Only a role and dates repeated in two claims, with no skills. This does not establish accounting experience. |
| JD07 | Accepted | Summary and skills, no employment or project entry. |
| JD08 | Accepted | Audit disputed international provenance and wording that reverses the meaning of a latency regression. |
| JD09 | Rejected | The reviewer disputed a collaboration summary and Python packages. The audit considered both supportable. |
| JD10 | Rejected | Literal check rejected “3” versus “three” in the source. Standalone review also caught an unsupported Word skill. |
| JD11 | Accepted | One employment record assembled. |
| JD12 | Rejected | The reviewer disputed a general communication skill supported by the audit rubric. |
| JD13 | Accepted | Chinese output for English job requirements. Needs language correction. |
| JD14 | Accepted | Summary and skills, no employment or project entry. |

Of ten hybrid passes, seven contained employment entries and two contained projects. All ten included the synthetic profile's education. The eight passes with no disputed factual claims still include sparse, repetitive or language-inconsistent drafts.

## Protocol and limitations

The benchmark reused JD01–14, one synthetic candidate, the exact saved per-requirement matches and the same GPT-5.4 mini snapshot (gpt-5.4-mini-2026-03-17). The assembly replay asserts equality of the old and new target title, requirements and evidence for every job. Only the prompt and record assignment format changed for generation. No retries or draft repairs were used. A separate model request evaluated the same generated claims for the LLM-only and hybrid scenarios.

The coding assistant audited each generated sentence, skill and bullet against cited fields before opening the reviewer verdicts. This uses the [original scoring rubric](../report.md), with translation errors that change meaning counted as unsupported. No independent human labels were collected. The automated review flagged six claims, two of which agreed with the audit. These results quantify citation support, not factual truth. This is one run on a development set used for tuning. It cannot isolate prompt changes from schema effects or establish a general speedup.

Latency uses measured client wall time and the median of 500 warm local checks. It excludes frozen retrieval and matching, database time, rendering, and assembly replay. Token counts were 18,810 input and 4,260 output for drafting, plus 19,083 input and 2,412 output for review. No cached tokens were reported. For comparability, both runs use the baseline rates of $0.75 per million input tokens and $4.50 per million output tokens, not an invoice.

## Reproduction and evidence

[Baseline](../summary.csv) · [Revised summary](summary.csv) · [Per-job metrics](per_jd.csv) · [Assembly outcomes](assembly.csv) · [Claim audit](audit.csv) · [Disputed claims](unsupported.json)

Run from the repository root. The following commands use existing local snapshots and make no paid requests. The assembly check needs the migrated PostgreSQL instance. It uses a synthetic contact name, replays saved retrieval and provider responses and rolls back all rows. No resumes are persisted. Raw snapshots are ignored by Git. The original and revised runs occupy separate directories.

    python -m backend.tests.benchmarks.resume.benchmark --check
    python -m backend.tests.benchmarks.resume.benchmark
    python -m backend.tests.benchmarks.resume.score
    python -m backend.tests.benchmarks.resume.check_assembly

The next quality checks should cover language consistency, repeated content and insufficient evidence. Preserve the record constraints and review flagged claims individually before discarding an otherwise useful draft.
