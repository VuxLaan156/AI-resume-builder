# Groq GPT-OSS 120B on JD extraction

For occasional development calls, Groq recovered nearly as many labeled facts as the existing GPT-5.4 mini run. Rate limits dominated the sequential batch.

| Metric | Groq | GPT-5.4 mini (historical) |
|---|---:|---:|
| Valid JDAnalysis with title | 14/14 | 14/14 |
| Mean successful request, seconds | 1.982 | 3.595 |
| Median successful request, seconds | 1.883 | 3.298 |
| p95 successful request, seconds | 2.765 | 5.737 |
| Total reported tokens | 51,530 | 40,391 |
| Fact recall, PDFs only | 159/162 (98.1%) | 160/162 (98.8%) |
| Correct level and fact, PDFs only | 157/162 (96.9%) | 158/162 (97.5%) |
| Expected passage among credited facts | 159/159 | 160/160 |

Groq returned HTTP 429 14 times across 12 documents. Approximate elapsed time from the first request to the last saved result was 331.6 s (23.7 s per JD), estimated from local output timestamps plus the first API duration. Each retry waited Retry-After plus two seconds. Successful request times exclude retries and local processing. See [metrics](metrics.csv), [prior timing](../extraction_14jd/report.md) and [prior quality](../extraction_report.md).

## Quality review

JD01 through JD04 recovered 34/34, 29/29, 36/36 and 32/32 facts respectively at the expected level. JD05 recovered 28/31, including 26 at the expected level. All five PDF titles matched. JD05 omitted deployed core AI products, impactful open-source projects and scientific publications as evidence of research. It grouped custom CUDA and Triton kernels under a required skill even though both were advantages.

The [review sheet](review.csv) maps labels to one-based output fields. Matching used normalized substrings in prediction fields with the same passage, followed by manual checks for paraphrases and omissions. Translated equivalents count. Source quotes alone earn no credit. The existing evaluate_extraction.review function verified levels and citations. These scores do not measure precision, grouping, category or language fidelity. JD01 and JD03 translated some Vietnamese skills into English. JD04 repeated qualifications under both skills and experience.

## Run conditions

One successful response per development JD, in order, using Groq Chat Completions with openai/gpt-oss-120b, temperature 0, low reasoning effort, 4096 completion tokens and strict JSON schema. Used the repository document loader, section tagging, prompt, schema and citation resolver. Local JSON files are ignored by Git. The historical OpenAI run used a different API and generation settings. No head-to-head rerun was performed. Only JD01–05 have fact labels. JD06–14 were checked for schema validity and title presence. JD15–20, CVs and candidate matching were excluded.
