"""Run from repo root with python -m backend.tests.benchmarks.resume.benchmark --live.
Uses paid requests only for missing outputs. Matching and extraction are replayed.
"""
import argparse
import json
import time
from pathlib import Path
from unittest.mock import patch

import requests

from backend.app.services import candidate_matching as matcher
from backend.app.services.prompts.resume import ResumeDraft, build_resume_prompt, parse_resume_draft
from backend.app.services.prompts.resume_validation import Review, build_review_prompt
from backend.app.services.resume_validation import _NUMBER
from backend.app.services.resumes import ResumeInputs, _check_draft_references
from backend.app.services.structured_response import structured_response
from backend.tests.benchmarks.matching.benchmark_matching import ROOT, dataset

HERE = Path(__file__).parent
RUNS = HERE / "runs" / "assigned"


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def replay(jd, analysis):
    run = load(ROOT / "per_requirement" / "runs" / f"{jd}.json")
    report = matcher.CandidateMatch.model_validate(run["report"])
    text, = [part["text"] for msg in run["output"] if msg["type"] == "message"
             for part in msg["content"] if part["type"] == "output_text"]
    decisions = matcher.Decisions.model_validate_json(text).decisions
    by_id = {d.requirement_id: d for d in decisions}
    profile = load(ROOT / "candidate.json")
    values = {"summary": profile["summary"], "institution": profile["institution"],
              "degree": profile["degree"], "graduation_date": profile["graduation_date"],
              **profile["experience"], **profile["project"]}
    names = {v: k for k, v in values.items()}
    names[profile["experience"]["description"]] = "description"
    names.update({s: "skill_name" for s in profile["skills"]})
    names.update({p: "text" for p in profile["portfolio"]})
    evidence, fields = {}, {}
    for i, (req, result) in enumerate(zip(matcher.requirements(analysis), report.results, strict=True), 1):
        d = by_id[f"R{i}"]
        assert result.requirement == req and d.status == result.status
        for key, source in zip(d.evidence_ids, result.evidence, strict=True):
            assert evidence.setdefault(key, source) == source
            fields[key] = names[source.quote]
    return ResumeInputs(analysis, matcher.MatchContext(report, evidence, fields, by_id), {})


def call(jd, stage, request, live):
    path = RUNS / f"{jd}-{stage}.json"
    if path.exists():
        saved = load(path)
        assert saved["request"] == request, f"Stale request for {path}"
        return saved
    if not live:
        raise FileNotFoundError(path)
    post = requests.post
    saved = {"request": request}

    def measure(*args, **kwargs):
        response = post(*args, **kwargs)
        if response.ok:
            body = response.json()
            saved.update(model=body["model"], usage=body["usage"], tier=body.get("service_tier"))
        return response

    with patch.object(requests, "post", measure):
        start = time.perf_counter()
        saved["text"] = structured_response(**request)
        saved["seconds"] = time.perf_counter() - start
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf8")
    return saved


def make_claims(draft, evidence):
    claims = []
    def add(path, claim):
        sources = [{k: evidence[key][k] for k in ("type", "field", "value")}
                   for key in claim.evidence_ids if key in evidence]
        claims.append(dict(claim_id=path, text=claim.text, sources=sources))
    for section in ("summary", "skills"):
        for i, c in enumerate(getattr(draft, section)):
            add(f"{section}.{i}", c)
    for section in ("experience", "projects"):
        for i, entry in enumerate(getattr(draft, section)):
            for j, c in enumerate(entry.bullets):
                add(f"{section}.{i}.bullets.{j}", c)
    return claims


def deterministic(draft, evidence, claims):
    _check_draft_references(draft, evidence)
    for c in claims:
        nums = {n for f in c["sources"] for n in _NUMBER.findall(f["value"])}
        if not nums.issuperset(_NUMBER.findall(c["text"])):
            return False
    return True


def run(jd, inputs, live):
    request = build_resume_prompt(inputs)
    evidence = request["inputs"]["evidence"]
    generation = call(jd, "draft", request, live)
    draft = parse_resume_draft(generation["text"], evidence)
    claims = make_claims(draft, evidence)
    review = call(jd, "review", build_review_prompt(claims), live)
    return draft, evidence, claims, generation, review


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    RUNS.mkdir(parents=True, exist_ok=True)
    for jd, analysis in dataset().items():
        inputs = replay(jd, analysis)
        if args.check:
            print(jd, len(build_resume_prompt(inputs)["inputs"]["evidence"]))
        else:
            result = run(jd, inputs, args.live)
            print(jd, len(result[2]), "claims", flush=True)
