"""Evaluate NVIDIA, Gemini or OpenAI on five full job descriptions without retrieval."""
import argparse
import csv
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from dotenv import dotenv_values

from backend.tests.benchmarks.paths import FIXTURES
from backend.app.schemas.job_descriptions import JDAnalysis
from backend.app.services.jd_analyzer import (
    _build_sources, _resolve_analysis, _tag_passages, analyze_jd,
)
from backend.app.services.rag.document_loader import load_document
from backend.app.services.prompts.jd_analysis import INSTRUCTIONS, source_id_schema
from backend.app.services.rag.llm import ENV_FILE
from backend.app.services.structured_response import DEFAULT_MODEL


GEMINI_MODEL = "gemini-3.8-flash"
OPENAI_MODEL = DEFAULT_MODEL
NVIDIA_MODEL = "nvidia/nemotron-3.5-bolt-e4b"
_NVIDIA_CHAT_URL = "https://integrate.api.nvidia.com/v1/chat/completions"


def analyze_nvidia(blocks) -> JDAnalysis:
    """Extract qualifications with NVIDIA Nemotron and resolve their source IDs."""
    sources = _build_sources(blocks)
    if not sources:
        raise ValueError("The job description has no extractable text")

    api_key = os.environ.get("NVIDIA_API_KEY") or dotenv_values(ENV_FILE).get("NVIDIA_API_KEY")
    if not api_key:
        raise ValueError("Set NVIDIA_API_KEY in infrastructure/.env")

    passages = _tag_passages(sources)
    schema = source_id_schema([p["source_id"] for p in passages])
    with requests.post(
        _NVIDIA_CHAT_URL,
        headers={"Authorization": f"Bearer {api_key}", "Accept": "text/event-stream"},
        json={
            "model": NVIDIA_MODEL,
            "messages": [
                {
                    "role": "system",
                    "content": f"{INSTRUCTIONS}\nJSON schema:\n{json.dumps(schema)}",
                },
                {
                    "role": "user",
                    "content": json.dumps(passages, ensure_ascii=False),
                },
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "jd_analysis",
                    "schema": schema,
                },
            },
            "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False},
            "max_tokens": 4096,
            "stream": True,
        },
        stream=True,
        timeout=(10, 360),
    ) as response:
        response.raise_for_status()
        content, finish_reason = _read_completion(response)
    if finish_reason == "length":
        raise ValueError("The model response was truncated")
    if finish_reason != "stop" or not content:
        raise ValueError("NVIDIA did not return a complete extraction")
    return _resolve_analysis(content, sources)


def _read_completion(response: requests.Response) -> tuple[str, str | None]:
    fragments = []
    finish_reason = None
    for line in response.iter_lines():
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            break
        event = json.loads(data)
        if event.get("error"):
            raise ValueError("NVIDIA returned an error during extraction")
        for choice in event.get("choices", []):
            fragment = choice.get("delta", {}).get("content")
            if fragment:
                fragments.append(fragment)
            finish_reason = choice.get("finish_reason") or finish_reason
    return "".join(fragments), finish_reason


def analyze_gemini(blocks, model: str, key: str) -> JDAnalysis:
    sources = _build_sources(blocks)
    if not sources:
        raise ValueError("No extractable text")
    passages = _tag_passages(sources)
    schema = source_id_schema(list(sources))
    # Gemini accepts a subset of JSON Schema. Keep local Pydantic validation.
    def simplify(node):
        if isinstance(node, list):
            return [simplify(value) for value in node]
        if isinstance(node, dict):
            return {k: simplify(v) for k, v in node.items()
                    if k not in {"default", "minLength", "pattern"}}
        return node

    payload = {
        "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps(passages, ensure_ascii=False)}]}],
        "generationConfig": {
            "temperature": 0, "maxOutputTokens": 8192,
            "responseMimeType": "application/json", "responseJsonSchema": simplify(schema),
        },
    }
    with requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key}, json=payload, timeout=(10, 180),
        allow_redirects=False,
    ) as response:
        response.raise_for_status()
        data = response.json()
    if not data.get("candidates"):
        reason = data.get("promptFeedback", {}).get("blockReason", "no candidates")
        raise ValueError(f"Gemini returned no extraction ({reason})")
    candidate = data["candidates"][0]
    if candidate.get("finishReason") != "STOP":
        raise ValueError(f"Incomplete Gemini output ({candidate.get('finishReason')})")
    parts = candidate.get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    return _resolve_analysis(text, sources)


def review(output: Path) -> None:
    """Create a blank annotation sheet or summarize a completed one offline."""
    with (FIXTURES / "jd_ground_truth.psv").open(encoding="utf-8") as stream:
        labels = [
            (row["jd"], row["level"], row["category"], fact, row["source"])
            for row in csv.DictReader(stream, delimiter="|")
            for fact in row["facts"].split(";")
        ]
    facts = [row[:4] for row in labels]
    sources = {(jd, fact): source for jd, _, _, fact, source in labels}
    output.mkdir(parents=True, exist_ok=True)
    sheet = output / "review.csv"
    if not sheet.exists():
        with sheet.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["jd", "level", "category", "fact", "prediction", "notes"])
            for fact in facts:
                writer.writerow([*fact, "", ""])
        print(f"Created {len(facts)} review rows. Enter field.index (1-based) or miss.")
        return
    with sheet.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))[1:]
    if [tuple(row[:4]) for row in rows] != facts:
        raise ValueError("Review rows differ from the ground truth")
    totals = [0, 0, 0]
    pending = False
    for jd in range(1, 6):
        pdf, = FIXTURES.glob(f"JD {jd} - *.pdf")
        passages = _build_sources(load_document(pdf))
        expected = [row for row in rows if row[0] == str(jd)]
        gold = {r[3]: passages[sources[str(jd), r[3]]] for r in expected}
        target = output / f"jd{jd}.json"
        if not target.exists() or any(not row[4] for row in expected):
            state = "no response" if not target.exists() else "review pending"
            print(f"JD {jd} | {len(expected)} facts | {state}")
            pending = True
            continue
        data = JDAnalysis.model_validate_json(target.read_bytes())
        found = correct = cited = 0
        for _, level, _, fact, prediction, _ in expected:
            if prediction == "miss":
                continue
            field, _, index = prediction.partition(".")
            items = getattr(data, field, None)
            if not isinstance(items, list) or not index.isdigit() or not 1 <= int(index) <= len(items):
                raise ValueError(f"JD {jd} | {fact} needs a valid prediction or miss")
            item = items[int(index) - 1]
            actual = field.removesuffix("_skills") if field.endswith("_skills") else item.level
            found += 1
            correct += actual == level
            cited += (item.source_quote == gold[fact].text and item.page_number == gold[fact].page_number)
        print(f"JD {jd} | title exact: {data.title == pdf.stem.split(' - ', 1)[1]} | "
              f"found {found}/{len(expected)} | correct level {correct}/{len(expected)} | "
              f"gold passage {cited}/{found}")
        totals[0] += found
        totals[1] += correct
        totals[2] += len(expected)
    if pending:
        raise SystemExit("Incomplete evaluation. Overall scores withheld.")
    print(f"Overall recall {totals[0]}/{totals[2]} | with correct level {totals[1]}/{totals[2]}")


def collect(output: Path, gemini: str | None = None, openai: bool = False) -> None:
    if gemini:
        variable = "GEMINI_API_KEY"
        key = os.getenv(variable) or dotenv_values(ENV_FILE).get(variable)
        if not key:
            raise SystemExit(f"Set {variable} in infrastructure/.env or the environment.")
    output.mkdir(parents=True, exist_ok=True)

    def run(jd):
        pdf, = FIXTURES.glob(f"JD {jd} - *.pdf")
        target = output / f"jd{jd}.json"
        if target.exists():
            return
        print(f"JD {jd} | {OPENAI_MODEL if openai else gemini or NVIDIA_MODEL}", flush=True)
        blocks = load_document(pdf)
        if openai:
            result = analyze_jd(blocks)
        elif gemini:
            result = analyze_gemini(blocks, gemini, key)
        else:
            result = analyze_nvidia(blocks)
        target.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(f"Saved JD {jd}", flush=True)

    if gemini or openai:
        pending = list(range(1, 6))
        for delay in (0, 10, 30, 60):
            time.sleep(delay)
            for jd in pending.copy():
                try:
                    run(jd)
                except requests.HTTPError as error:
                    status = error.response.status_code
                    if openai and error.response.json().get("error", {}).get("code") == "insufficient_quota":
                        raise SystemExit("OpenAI API quota unavailable")
                    if status not in (429, 500, 502, 503, 504):
                        raise
                    print(f"JD {jd}: HTTP {status}", flush=True)
                else:
                    pending.remove(jd)
            if not pending:
                return
        raise SystemExit(f"No response for JDs {pending}")

    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = {jd: pool.submit(run, jd) for jd in range(1, 6)}
        for jd, job in jobs.items():
            if error := job.exception():
                print(f"JD {jd}: {error}", flush=True)
        if any(job.exception() for job in jobs.values()):
            raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Directory for responses. Existing files are reused.")
    parser.add_argument("--review", action="store_true", help="Prepare or score the review sheet offline")
    provider = parser.add_mutually_exclusive_group()
    provider.add_argument("--openai", action="store_true", help=f"Use {OPENAI_MODEL}")
    provider.add_argument("--gemini", nargs="?", const=GEMINI_MODEL, metavar="MODEL",
                        help=f"Use Gemini and store results under the model name (default {GEMINI_MODEL})")
    args = parser.parse_args()
    if args.openai:
        args.output = args.output / OPENAI_MODEL
    if args.gemini is not None:
        if not re.fullmatch(r"gemini-[a-zA-Z0-9._-]+", args.gemini):
            parser.error("Expected a Gemini model ID starting with gemini-")
        args.output = args.output / args.gemini
    if args.review:
        review(args.output)
    else:
        collect(args.output, args.gemini, args.openai)
