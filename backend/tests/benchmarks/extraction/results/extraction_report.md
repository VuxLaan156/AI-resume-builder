# JD extraction benchmark

## Section handling comparison

With GPT-5.4 mini, the revised analyzer captured 26 additional facts and
returned 42 more facts at the correct level. Each pass used the same five
PDFs, 162 labels, response schema and manual scoring criteria. Each condition
has one response per document. These documents guided the changes, so the
results show improvement on this set only.

| Pass | Fact recall | Recall with correct level | Matching citations among credited facts |
|---|---:|---:|---:|
| [Baseline](extraction_run/gpt-5.4-mini/review.csv) | 134/162 (82.7%) | 116/162 (71.6%) | 134/134 |
| [Section tags and prompt](extraction_v2/gpt-5.4-mini/review.csv) | 153/162 (94.4%) | 144/162 (88.9%) | 151/153 |
| [Duty filter and complete clauses](extraction_v3/gpt-5.4-mini/review.csv) | 160/162 (98.8%) | 158/162 (97.5%) | 160/160 |

| JD | Facts before → after | Correct level before → after |
|---|---:|---:|
| [AI & ML](extraction_v3/gpt-5.4-mini/jd1.json) | 32 → 34 of 34 | 29 → 34 of 34 |
| [Generative AI](extraction_v3/gpt-5.4-mini/jd2.json) | 20 → 29 of 29 | 20 → 29 of 29 |
| [Computer Vision](extraction_v3/gpt-5.4-mini/jd3.json) | 26 → 36 of 36 | 23 → 36 of 36 |
| [MLOps](extraction_v3/gpt-5.4-mini/jd4.json) | 26 → 30 of 32 | 26 → 30 of 32 |
| [Research](extraction_v3/gpt-5.4-mini/jd5.json) | 30 → 31 of 31 | 18 → 29 of 31 |

The first revision tagged Vietnamese and English headings and carried levels
across page breaks. JD 3 still had 11 required skills cited from duties.
The final revision filters routine duties when an explicit requirements section
exists, retains passages with qualification cues, and asks for complete
experience clauses. JD 3 now places DeepStream and GStreamer together as
preferred alternatives. All five titles remained correct.

### Remaining problems

- JD 4 names ML/DL but misses lifecycle knowledge and production challenges.
- JD 5 keeps the advantage wording for CUDA and Triton kernels inside a
  required skill. Both count as level errors. The expert proficiency qualifier
  for Python and PyTorch is missing.
- These recall figures do not penalize extra output, grouping or field placement.
  JD 1 still puts English reading in skills, JD 3 repeats majors as an unspecified
  skill, and JD 4 lists Terraform and Ansible separately despite the choice.
  Grouped skill names can also affect downstream exact matching.
- Heading and duty detection use patterns. Unusual headings can go unrecognized
  and duties containing implicit qualifications may be omitted. Only GPT-5.4 mini
  was evaluated live for the changes. The production default remains NVIDIA.

Recheck all three saved runs offline in PowerShell.

```powershell
foreach ($run in 'extraction_run','extraction_v2','extraction_v3') {
    .\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.extraction.evaluate_extraction "backend/tests/benchmarks/extraction/results/$run" --openai --review
}
```

## OpenAI GPT-5.4 mini baseline

One live extraction per PDF using the OpenAI Responses API, the shared
qualification prompt and passage IDs, strict JSON output and default sampling.
The model saw the full text without retrieval or ground-truth labels.
All five titles matched exactly and their citations contained the title.

| JD | Facts captured | Correct level too | Missing or partial | Wrong level |
|---|---:|---:|---:|---:|
| [1 · AI & ML](extraction_run/gpt-5.4-mini/jd1.json) | 32/34 | 29/34 | 2 | 3 |
| [2 · Generative AI](extraction_run/gpt-5.4-mini/jd2.json) | 20/29 | 20/29 | 9 | 0 |
| [3 · Computer Vision](extraction_run/gpt-5.4-mini/jd3.json) | 26/36 | 23/36 | 10 | 3 |
| [4 · MLOps](extraction_run/gpt-5.4-mini/jd4.json) | 26/32 | 26/32 | 6 | 0 |
| [5 · Research](extraction_run/gpt-5.4-mini/jd5.json) | 30/31 | 18/31 | 1 | 12 |
| **Total** | **134/162 (82.7%)** | **116/162 (71.6%)** | **28** | **18** |

Of 112 required facts, 89 were captured and 71 were marked required.
All 18 level errors were required facts labeled unspecified. Of 50 preferred
facts, 45 were captured with the right level. All 134 credited matches cited
the expected passage and page. Correct citations do not guarantee correct
interpretation. See the [fact-by-fact review](extraction_run/gpt-5.4-mini/review.csv).

### What went wrong

- JD 1 listed Kaggle and open source without the participation or contribution
  requirement. English reading appeared as an unspecified skill. The dedicated
  language field was empty.
- JD 2 dropped the custom API pipeline alternative, format examples and
  analytical skills. Naming a PII leak omitted the prevention requirement.
- JD 3 omitted five named architectures and four image conditions. It treated
  15 items from duties as required skills (entries 8–22). DeepStream and
  GStreamer also appeared as preferred. Both received preferred-level credit
  but the contradictory predictions remain errors.
- JD 4 omitted AWS, GCP and Azure and the requirement for experience with at
  least one major cloud. Listing Terraform and Ansible separately lost the
  alternative relationship.
- JD 5 marked Python, PyTorch and ten other required facts unspecified.
  Entries 3–13 in required skills describe duties or future activities.
  Equivalent research experience was preserved in education but also listed
  separately as required, which could imply a candidate needs both.

The clearest unsupported claims were added requirements. I found no invented
years of experience or credentials. Fix section handling first. Require
explicit qualification evidence before labeling duties mandatory, carry section
levels across page breaks, and preserve alternatives as groups.

### Scoring limits

I reviewed predicted names and qualification text manually. A named tool can
match across fields. A bare topic does not satisfy a labeled action or purpose.
Proficiency, category, duplicates and alternative relationships are qualitative
checks outside the two recall scores. A correct match counts once even when a
conflicting prediction also exists. The labels cover sections 3 and 4, so the
scores do not measure precision across all output. Five similar Vietnamese JDs
are a small sample. These results describe this model and prompt together.

Reproduce the scores offline from the repository root.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.extraction.evaluate_extraction backend/tests/benchmarks/extraction/results/extraction_run --openai --review
```

## Earlier attempts

Gemini 3.8 Flash returned HTTP 503 during high demand. No output was scored.

The NVIDIA endpoint returned no usable model output for any of the five PDFs.
Recall, classification accuracy, title accuracy, citation agreement and unsupported
claims remain unmeasured. A failed request contributes no accuracy score.

| PDF | Labeled facts | Response |
|---|---:|---|
| AI & Machine Learning Engineer | 34 | Disconnected |
| Generative AI & LLM Engineer | 29 | Disconnected |
| Computer Vision Engineer | 36 | Disconnected |
| MLOps & AI Infrastructure Engineer | 32 | Disconnected |
| Senior AI Research Engineer | 31 | Disconnected |

The initial JD 1 request timed out at 120 seconds. Two full passes with a
360-second read timeout ended in remote disconnects for all five documents.
A short connectivity probe also timed out. This run cannot establish the cause.

## NVIDIA method and shared labels

The production analyzer sends the full extracted passages to
`nvidia/nemotron-3.5-bolt-e4b` at temperature zero. No retrieval or reranking
is involved. The [manual labels](../../../fixtures/jd_ground_truth.psv) cover qualifications in
sections 3 and 4, including explicit exceptions such as the preferred CUDA
and Triton skills in section 3 of JD 5. Each label has a supporting passage
in the analyzer input. The source IDs are local to each PDF.

Each semicolon-separated fact counts once for coverage. Examples and alternatives
are individually tracked for preservation. They do not imply that every example
is mandatory. Review the relationship column separately for lost alternatives.
A title must match the role in the PDF filename. None of the five JDs specifies
a numeric years-of-experience threshold.

## Reproduce the NVIDIA run from the repository root

The first command sends missing JDs to NVIDIA using the project key. Use a
fresh directory for a different model or prompt.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.extraction.evaluate_extraction backend/tests/benchmarks/extraction/results/extraction_run
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.extraction.evaluate_extraction backend/tests/benchmarks/extraction/results/extraction_run --review
```

In [the review sheet](extraction_run/review.csv), record a one-based reference
such as `required_skills.1` or `miss` after reading each prediction. Credit only
the predicted name or qualification text, never facts present solely in its
citation. A grouped prediction can cover multiple facts. Check all predictions
against the PDFs separately for unsupported claims, duplicates and distorted
alternatives. Run the second command again to score coverage, level and passage
agreement. Blank predictions mean pending review.
