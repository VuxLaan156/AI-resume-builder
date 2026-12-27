# AI Resume Builder — Engineering decisions and CV highlights

I built a Python and FastAPI backend that extracts job requirements, searches English and Vietnamese candidate documents, and shows the evidence behind each match.

## CV-ready bullets

- Improved job requirement extraction recall from **82.7% to 98.8%** across 162 manually labeled facts in five Vietnamese job descriptions by identifying section boundaries and filtering out job duties.
- Cut mean CPU search latency by **91%** (15.92 s to 1.43 s) by switching from BGE to multilingual MiniLM reranking, with **85% Recall@5** across 28 English and Vietnamese development queries.
- Increased valid candidate matching reports from **11/14 to 14/14** and reduced estimated matching API cost by **15.4%** in a single-profile benchmark by revising the prompt and resolving evidence IDs on the server.

## Engineering decisions to discuss in interviews

### 1. How did I recover missing job requirements?

The original extractor missed 28 of 162 labeled facts. It also needed to distinguish job duties from qualifications and preserve whether a requirement was mandatory or preferred. A clause split across two PDF pages could lose the heading that gave it meaning.

I added section tags to the prompt, then filtered job duties and kept complete clauses together. Testing each revision showed where the gains came from.

| Extraction approach | Facts recovered | Facts recovered with the correct requirement level |
|---|---:|---:|
| Original prompt | 134/162 (82.7%) | 116/162 (71.6%) |
| Section tags and revised prompt | 153/162 (94.4%) | 144/162 (88.9%) |
| Added duty filtering and complete clauses | 160/162 (98.8%) | 158/162 (97.5%) |

The final version recovered **26 additional facts** and returned **42 more facts at the correct level**. I used the same five PDFs for tuning and scoring, so these figures describe development-set recall. Precision and performance on unseen documents remain open questions.

See the [extraction benchmark](backend/tests/benchmarks/extraction/results/extraction_report.md).

### 2. Why did I choose MiniLM when BGE found more evidence?

BGE recovered 55 of 60 relevant evidence items, but reranking alone took 15.88 seconds per query on CPU. My development targets were mean search time under two seconds and at least 85% evidence recall in the first five results.

I combined BM25+ keyword search and Qdrant vector search using reciprocal rank fusion. I then compared both rerankers on the same 15 candidates per query.

| Metric | BGE | Multilingual MiniLM |
|---|---:|---:|
| Mean search time including reranking | 15.918 s | 1.434 s |
| 95th percentile search time | 18.627 s | 1.990 s |
| Evidence recovered in the top five | 55/60 | 51/60 |
| Cross-language evidence recovered | 31/34 | 31/34 |

I chose MiniLM because it met both targets. The **91% latency reduction** cost **6.7 percentage points of overall recall**. All four lost items came from same-language queries. For a workflow where missing evidence is more costly than waiting, I would reconsider BGE.

The [paired CPU benchmark](backend/tests/benchmarks/retrieval/results/reranker_comparison.md) measured warm search and reranking once per query. It excluded model loading, database reads, and generation.

### 3. Why did I move citation handling to the server?

I originally asked the model to copy supporting quotes so users could verify each match. When the model changed the source text, exact-match validation rejected the entire report. Three reports failed, leaving 41 requirements unanswered.

I assigned each source a short ID, revised the prompt to request those IDs, and had the server look up the original text. This preserved exact quotes while reducing the amount of text the model had to generate.

| Metric | Copied quotes | Evidence IDs and revised prompt |
|---|---:|---:|
| Reports passing validation | 11/14 | 14/14 |
| Agreement with reference labels before validation | 73.97% | 76.86% |
| Agreement counting unanswered items as incorrect | 152/242 (62.81%) | 186/242 (76.86%) |
| Output tokens across 14 jobs | 7,635 | 4,672 |
| Estimated matching API cost per job | $0.004502 | $0.003808 |

**The main improvement was reliability.** Of the 34 additional correct decisions delivered, 29 came from the three previously rejected reports. Output tokens fell 38.8%. The longer prompt increased input tokens, leaving a net estimated API cost reduction of 15.4%.

An evidence ID verifies where a quote came from. Whether the quote supports the model's conclusion still needs review. The experiment changed both the prompt and citation format, so their individual effects remain uncertain.

See the [original matching failures](backend/tests/benchmarks/matching/results/14jd/report.md) and [evidence ID comparison](backend/tests/benchmarks/matching/results/14jd/evidence_ids/report.md).

### 4. Why did I keep five evidence passages instead of ten?

Five passages could omit useful evidence. I tested whether giving the matcher ten passages would improve decisions across the same 242 requirements.

| Metric | Five passages | Ten passages |
|---|---:|---:|
| Agreement with reference labels | 76.86% | 75.62% |
| Recall for partial matches | 46.15% | 51.28% |
| Macro F1 across all three classes | 69.52% | 68.60% |
| Mean matching time | 3.565 s | 4.011 s |

Ten passages corrected 13 decisions but lost 16 previously correct ones. I kept five as the default because it had slightly higher overall agreement and lower mean latency. Ten found more partial matches, so the best choice depends on which errors matter most. The three-decision difference is too small to claim five will consistently win.

See the [five versus ten passage experiment](backend/tests/benchmarks/matching/results/14jd/top10/report.md).

## What I would validate next

Both matching experiments used one synthetic bilingual candidate and 14 development job descriptions. A coding assistant assigned the reference labels without independent human review. These scores measure agreement with those labels and cannot establish hiring suitability.

1. Have independent reviewers label requirements and evidence for several candidate profiles, especially partial matches.
2. Evaluate the frozen pipeline on the six reserved job descriptions and report precision alongside recall.
3. Repeat latency measurements under comparable cache conditions and report the median and 95th percentile.
