# Job description corpus

[Manifest](manifest.csv) lists 15 employer postings captured on 2026-12-23.
Each row includes the canonical posting URL, title, employer, language of the
body, industry, split, local path and SHA-256 of the UTF-8 file. Postings may
expire. The snapshot records job content and does not imply an open vacancy.

| Use | Documents | English | Vietnamese |
|---|---|---:|---:|
| Existing development PDFs in the parent directory | JD01–05 | 0 | 5 |
| New development text files in development/ | JD06–14 | 5 | 4 |
| Reserved text files in final_test/ | JD15–20 | 3 | 3 |

The original five PDFs have already influenced the prompt. Keep those and
JD06–14 for development. Freeze the prompt, retrieval configuration and
scoring rules before evaluating JD15–20. No employer in the reserved group
appears in the development group. No model predictions were generated
during collection.

The new files retain the original duties and qualification sections in the
source language. Employer and role are listed first. HTML layout and whitespace
were normalized. Navigation, separate company and benefits sections and
application contacts were omitted. The files have no original PDF page
numbers. Cite exact text with line numbers or character offsets when labeling.

## Retrieval labels

[Retrieval labels](retrieval_labels.json) covers JD06–14 with 18 questions
and 39 evidence spans. Each posting has a skills question and a requirements
question, one in English and one in Vietnamese. Nine questions are cross-language.
Each evidence ID identifies one exact quote. Line numbers start at 1 and
include blank lines. Offsets count Unicode code points in the decoded UTF-8
snapshot, starting at 0 and excluding the end position. Keep original line
endings and Unicode forms. A quote may occur in overlapping chunks but
counts only once. The text documents have no page numbers.

Run the combined 14-document development benchmark from the repository root.
The evaluator checks the offsets, line numbers and chunk matches before scoring.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m backend.tests.benchmarks.retrieval.evaluate_retriever --include-development --lexical-only
```

Omit `--lexical-only` to include semantic search and reranking. Without
`--include-development`, the evaluator still uses just the five original PDFs.
JD15–20 are excluded from both modes. These labels measure evidence retrieval,
not whether the analyzer correctly extracts or classifies qualifications.

All 15 source URLs returned HTTP 200 with matching titles. The project loader
read every file. The highest Jaccard similarity between a new JD and any
other document was 1.21% using sets of five consecutive lowercased words.

The employer text snapshots are kept local and excluded from Git. The source
links and checksums are in the manifest.
