# Resume validation benchmark · 14 development jobs

**Fix record assignment before choosing a validator.** The generator returned 13 nonempty drafts. Eleven failed the app’s record or section checks. The two that passed were JD07 and JD12, both short drafts containing only summary and skills. The extra model review accepted both unchanged.

## Paired live results

The same 14 GPT-5.4 mini drafts were scored three ways. An approach either accepts a whole draft or rejects it. Rejection does not repair the text. Costs below are USD estimates across all 14 attempts, including rejected drafts.

| Approach | Drafts accepted | Unsupported claims among accepted claims | Accepted drafts with ≥1 unsupported claim | Mean validation per attempt | Mean drafting + validation | Validation cost | Drafting + validation cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| Deterministic only | 2/14 | 1/10 (10.0%) | 1/2 | 0.017 ms | 3.076 s | $0 | $0.03719 |
| LLM only | 11/14 | 11/149 (7.4%) | 7/11 | 1.948 s | 5.024 s | $0.02825 | $0.06544 |
| Hybrid | 2/14 | 1/10 (10.0%) | 1/2 | 0.223 s | 3.299 s | $0.00159 | $0.03878 |

**The 7.4% result does not establish that LLM-only validation is safer.** Nine of its eleven accepted drafts failed the app’s structural checks. On the common valid subset, all three approaches accepted the same ten claims, including the same one disputed claim about confidence. The two eligible hybrid reviews averaged 1.560 s each. The lower 0.223 s average includes 12 early exits.

## Where the failures occurred

- The raw drafts had 16/189 (8.5%) claims unsupported by their citations under the audit rubric. Nine of 13 nonempty drafts had at least one. This raw rate is common to all three approaches.
- JD06 returned empty arrays. It counts as a failed attempt with no claims. The benchmark still measured its standalone reviewer call.
- The local checks found 59 mismatched citation occurrences across 11 drafts. For example, JD02 used a project record as employment. JD03 used portfolio passages as project records. A statement can be true while assigned to an invalid section.
- The independent model call flagged 3 claims. It agreed with the audit on 1/16 unsupported claims (6.25% recall) and incorrectly flagged exact PostgreSQL and Git matches. Its 1/3 precision and recall are relative to the assistant audit.
- Examples it missed include expert proficiency inferred from two unrated skills on JD05, manufacturing experience on JD09 and supplier work on JD10. Rejecting a whole draft also removes unrelated claims, so the reduction from 16 to 11 is not five correct detections.

## Method and limitations

The inputs were the [synthetic bilingual candidate](../matching/results/14jd/candidate.json) and 14 [saved per-requirement matches](../matching/results/14jd/per_requirement/report.md). Replay verified requirement order, decisions and exact cited text. No fresh matching, extraction or database writes were required. Each approach shares the same model outputs. The run used gpt-5.4-mini-2026-03-17 on the default tier, one generation and one independent review request for each job. Hybrid reuses the measured review only when local checks pass. Actual combined usage was 28 requests costing an estimated **$0.06544**. Do not sum the three scenario costs.

**Hallucination proxy.** Before inspecting reviewer verdicts, the coding assistant compared every generated summary sentence, skill entry and bullet against its own cited fields. Faithful translations, paraphrases and reasonable skill descriptions counted as supported. Added scope, expertise, frequency or business context without direct support counted as unsupported. An entry with several assertions counts once. Wrong section placement is tracked separately. A citation gap does not prove a claim is false. This is one assistant assessment without independent human adjudication. See [all 189 decisions](audit.csv) and [rationales](unsupported.json). The single-profile development set and small eligible subset do not support a general ranking.

**Scope.** Shared JSON parsing and nonempty output are prerequisites. Deterministic runs the app's ID, record, section and summary rules plus literal-number comparison. LLM-only evaluates the claim text against cited source fields without enforcing assignment to the correct section. Hybrid runs local rules first. The experiment isolates validation on frozen evidence. Live ownership and freshness checks, database reads, final assembly, rendering, retrieval and JD extraction are outside the times and costs. Keep owner isolation mandatory in any deployed configuration.

**Timing and price.** Wall time measures the shared structured-response client including network overhead. Each local validation time is the median of 500 warm repetitions per draft. Sequential model calls ran once per job on a shared machine, with a separate local CPU test overlapping part of the run. Scenario means add component times without simulating retries. No cached tokens were reported. Generation used 17,826 input and 5,294 output tokens. Review used 21,122 input and 2,757 output tokens. Estimates use $0.75 per million input tokens and $4.50 per million output tokens. [OpenAI standard model rates](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

## Separate offline stress test

A local Qwen2.5-0.5B-Instruct CPU test used one supported statement, one invented number and one invented qualitative claim per job. This is an artificial challenge set with forced Yes/No classification. Its error mix and model differ from the live run. All methods cost $0 in external API fees. The hybrid timings sum local checks and the model time on local passes only.

| Method | Supported retained | Numeric errors missed | Qualitative errors missed | Mean per statement |
|---|---:|---:|---:|---:|
| Deterministic | 14/14 | 0/14 | 14/14 | 0.011 ms |
| Local LLM | 14/14 | 9/14 | 2/14 | 3.795 s |
| Hybrid | 14/14 | 0/14 | 2/14 | 2.570 s |

[Offline cases](offline_cases.csv) · [Per-job timings, failures and tokens](per_jd.csv) · [Approach summary](summary.csv)

## Recommendation

Keep the ownership and evidence checks. Restrict experience and project choices to eligible records when building the prompt, then retest the same jobs. Reassess the additional review call after more drafts pass. Have a second reviewer adjudicate the disputed cases before using these figures as CV claims.

## Reproduction

Run from the repository root in the project environment. The ignored runs directory holds local request and response snapshots. The first two commands use no paid calls. Scoring requires the local snapshots. The live option pays only for missing calls. Recheck labels before scoring changed outputs.

    python -m backend.tests.benchmarks.resume.benchmark --check
    python -m backend.tests.benchmarks.resume.score
    python -m backend.tests.benchmarks.resume.benchmark --live
    python -m backend.tests.benchmarks.resume.offline

The last command requires a locally cached Qwen model, PyTorch and Transformers.
