"""Run with python -m backend.tests.benchmarks.matching.benchmark_matching. Uses paid OpenAI calls."""
import argparse
import csv
import hashlib
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import UUID, uuid4

import requests
from fastapi import HTTPException
from qdrant_client import QdrantClient, models
from sqlalchemy.orm import Session

from backend.tests.benchmarks.paths import EXTRACTION_RESULTS
from backend.app.api.job_descriptions import match_job_description
from backend.app.db.session import get_engine
from backend.app.models.documents import Document, DocumentChunk
from backend.app.models.education import Education
from backend.app.models.experience import Experience
from backend.app.models.job_descriptions import JobDescription
from backend.app.models.profile import Profile, User
from backend.app.models.projects import Project
from backend.app.models.skill import Skill
from backend.app.schemas.job_descriptions import JDAnalysis
from backend.app.services import candidate_matching as matcher
from backend.app.services.rag import pipeline, vector_store
from backend.app.services.rag.embedder import get_embedder
from backend.app.services.rag.retriever import rerank_chunks
from backend.app.services.rag.pipeline import SearchChunk

ROOT = Path(__file__).parent / "results" / "14jd"
OUTPUT = ROOT / "evidence_ids"


def benchmark_options():
    parser = argparse.ArgumentParser()
    parser.add_argument("--top-k", type=int, choices=(5, 10), default=5)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--per-requirement", action="store_true",
                       help="Compare independent top-5 searches with the compound prompt baseline.")
    modes.add_argument("--compound", action="store_true",
                        help="Use a separate top-5 run for the compound requirement prompt.")
    args = parser.parse_args()
    k = args.top_k
    if args.per_requirement:
        if k != 5:
            parser.error("--per-requirement uses top 5 per query")
        return k, ROOT / "per_requirement"
    if args.compound:
        if k != 5:
            parser.error("--compound compares against the original top-5 run")
        return k, ROOT / "compound"
    return k, OUTPUT if k == 5 else ROOT / "top10"


def dataset():
    with (ROOT / "labels.csv").open(encoding="utf8") as f:
        labels = list(csv.DictReader(f))
    jobs = {}
    for number in range(1, 15):
        jd = f"JD{number:02}"
        path = EXTRACTION_RESULTS / "extraction_14jd" / "responses" / f"{jd}.json"
        analysis = JDAnalysis.model_validate(json.loads(path.read_text(encoding="utf8"))["analysis"])
        expected = [row for row in labels if row["jd"] == jd]
        for i, (r, label) in enumerate(zip(matcher.requirements(analysis), expected, strict=True), 1):
            digest = hashlib.sha256(r.model_dump_json().encode()).hexdigest()[:16]
            if label["digest"] != digest or label["id"] != f"R{i}":
                raise ValueError(f"Review labels for changed analysis {jd} R{i}")
        jobs[jd] = analysis
    return jobs


def seed(session):
    data = json.loads((ROOT / "candidate.json").read_text(encoding="utf8"))
    user = User(id=uuid4(), username=uuid4().hex, email=f"{uuid4()}@example.org", password_hash="test")
    session.add(user)
    session.flush()
    profile = Profile(user_id=user.id, summary=data["summary"])
    doc = Document(user_id=user.id, category="personal", processing_status="completed",
                   file_name="portfolio.pdf", file_path=uuid4().hex)
    session.add_all([profile, doc])
    session.flush()
    job = data["experience"]
    for field in ("start_date", "end_date"):
        job[field] = date.fromisoformat(job[field])
    session.add_all([
        Experience(profile_id=profile.id, **job), Project(profile_id=profile.id, **data["project"]),
        Education(profile_id=profile.id, degree=data["degree"], institution=data["institution"],
                  graduation_date=date.fromisoformat(data["graduation_date"])),
        *[Skill(id=UUID(int=i), profile_id=profile.id, skill_name=name)
          for i, name in enumerate(data["skills"], 1)],
    ])
    vectors = get_embedder().embed_documents(data["portfolio"])
    points = []
    for i, (text, vector) in enumerate(zip(data["portfolio"], vectors, strict=True)):
        key = UUID(int=100+i)
        session.add(DocumentChunk(id=key, document_id=doc.id, chunk_order=i, page_number=i+1,
                                  qdrant_point_id=key, chunk_content=text))
        points.append(models.PointStruct(id=str(key), vector=vector, payload={"user_id": str(user.id)}))
    session.flush()
    vector_store.store_points(points)
    rerank_chunks("Python", [SearchChunk(text="Python", document_id=doc.id, chunk_id=key)], 1)
    return user


def measure(session, user, job_id, analysis, per_requirement):
    info = {"utc": datetime.now(timezone.utc).isoformat()}
    post = requests.post
    search = matcher.hybrid_search_many

    def timed_post(*args, **kwargs):
        start = perf_counter()
        response = post(*args, **kwargs)
        info.update(api_s=perf_counter()-start, http=response.status_code)
        if response.ok:
            body = response.json()
            for key in ("model", "usage", "service_tier", "output"):
                info[key] = body.get(key)
        return response

    def timed_search(session, user_id, queries, **kwargs):
        if not per_requirement:
            queries = [" ".join([analysis.title or "", *(r.text for r in matcher.requirements(analysis))]).strip()]
        start = perf_counter()
        chunks = search(session, user_id, queries, **kwargs)
        info.update(retrieval_s=perf_counter()-start, pages=[c.page_number for c in chunks])
        return chunks

    with patch.object(matcher, "hybrid_search_many", timed_search), patch.object(requests, "post", timed_post):
        start = perf_counter()
        try:
            report = match_job_description(job_id, session, user)
        except HTTPException as exc:
            info["error"] = str(exc.__cause__)[:240]
        else:
            info["report"] = report.model_dump(mode="json")
        info["total_s"] = perf_counter()-start
    return info


def main():
    os.environ["HF_HUB_OFFLINE"] = "1"
    jobs = dataset()
    k, output = benchmark_options()
    runs = output / "runs"
    runs.mkdir(parents=True, exist_ok=True)

    def benchmark_rerank(query, candidates, limit):
        if limit != 5:
            raise ValueError("Production retrieval limit changed. Review benchmark comparability.")
        return rerank_chunks(query, candidates, k)

    client = QdrantClient(":memory:")
    with (
        patch.object(vector_store, "get_vector_store", return_value=client),
        patch.object(pipeline, "rerank_chunks", benchmark_rerank),
        Session(get_engine()) as session,
    ):
        user = seed(session)
        for jd, analysis in jobs.items():
            path = runs / f"{jd}.json"
            if path.exists():
                continue
            job = JobDescription(user_id=user.id, title=analysis.title, description=analysis.title,
                                 analysis=analysis.model_dump(mode="json"))
            session.add(job)
            session.flush()
            job_id = job.id
            session.expire(job)
            info = measure(session, user, job_id, analysis, output.name == "per_requirement")
            if not info.get("usage"):
                raise RuntimeError(f"{jd} no usage returned, HTTP {info.get('http')}, {info.get('error')}")
            path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8")
            print(jd, round(info["total_s"], 2), info.get("error", "OK"), flush=True)
        session.rollback()
    client.close()


if __name__ == "__main__":
    main()
