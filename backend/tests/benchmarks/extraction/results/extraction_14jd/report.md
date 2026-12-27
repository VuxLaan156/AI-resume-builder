# GPT-5.4 mini extraction performance

All 14 development documents returned valid JDAnalysis objects with a title.
One sequential request per document used gpt-5.4-mini-2026-03-17 on the default
tier. JD01–05 were PDFs and JD06–14 were text snapshots. JD15–20 were excluded.
This measures performance and schema validation. Extraction accuracy was not scored.

| Seconds per JD | Mean | p50 | p95 |
|---|---:|---:|---:|
| File load through validation | 3.617 | 3.303 | 5.780 |
| API round trip only | 3.595 | 3.298 | 5.737 |

The benchmark used analyze_openai from backend/tests/benchmarks/extraction/evaluate_extraction.py
and timed requests.post through receipt of the response body. End-to-end
timing also includes document parsing, section handling, prompt construction,
JSON parsing and citation resolution. It excludes uploads, database operations,
retrieval and writing results. Percentiles use inclusive linear interpolation.
With 14 observations, p95 is indicative and sensitive to the slowest request.

| JD | Total seconds | API seconds | Input | Output | Total tokens | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|
| JD01 | 5.064 | 5.002 | 2300 | 655 | 2955 | 0.004672500 |
| JD02 | 3.687 | 3.635 | 2264 | 676 | 2940 | 0.004740000 |
| JD03 | 3.181 | 3.135 | 2249 | 704 | 2953 | 0.004854750 |
| JD04 | 4.876 | 4.827 | 2301 | 680 | 2981 | 0.004785750 |
| JD05 | 3.398 | 3.349 | 2392 | 838 | 3230 | 0.005565000 |
| JD06 | 2.088 | 2.085 | 1620 | 202 | 1822 | 0.002124000 |
| JD07 | 3.311 | 3.306 | 1692 | 418 | 2110 | 0.003150000 |
| JD08 | 3.296 | 3.291 | 2534 | 509 | 3043 | 0.004191000 |
| JD09 | 3.035 | 3.031 | 2302 | 449 | 2751 | 0.003747000 |
| JD10 | 3.061 | 3.055 | 3951 | 723 | 4674 | 0.006216750 |
| JD11 | 1.800 | 1.797 | 2027 | 170 | 2197 | 0.002285250 |
| JD12 | 3.914 | 3.911 | 1837 | 586 | 2423 | 0.004014750 |
| JD13 | 7.108 | 7.101 | 3304 | 1327 | 4631 | 0.008449500 |
| JD14 | 2.818 | 2.812 | 1425 | 256 | 1681 | 0.002220750 |

**Total** across 14 calls was 32,198 input and 8,193 output tokens, or 40,391 overall.
Estimated total cost was $0.061017, averaging $0.004358 per JD. The [usage CSV](metrics.csv)
includes individual timestamps and token counts.

[OpenAI standard rates](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
per million tokens were $0.75 for uncached input, $0.075 for cached input and
$4.50 for output. No cached input was reported. This estimate does not include
taxes, credits or account-specific adjustments. Local response files are excluded
from Git because they contain employer text.
