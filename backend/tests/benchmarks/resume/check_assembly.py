"""Replay saved outputs through the production service on rollback-only PostgreSQL rows."""
import csv
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy.orm import Session

from backend.app.db.session import get_engine
from backend.app.models.documents import Document, DocumentChunk
from backend.app.models.education import Education
from backend.app.models.experience import Experience
from backend.app.models.job_descriptions import JobDescription
from backend.app.models.profile import Profile, User
from backend.app.models.projects import Project
from backend.app.models.skill import Skill
from backend.app.services import candidate_matching as matcher, resumes, resume_validation
from backend.app.services.errors import ResumeGenerationError
from backend.app.services.rag.pipeline import SearchChunk
from .benchmark import HERE, ROOT, RUNS, dataset, load
from .score import RESULTS, write


def seed(session):
    data = load(ROOT / "candidate.json")
    uid = uuid4()
    session.add(User(id=uid, username=uid.hex, email=f"{uid}@example.org", password_hash="test"))
    session.flush()
    profile = Profile(user_id=uid, summary=data["summary"], contact_info={"full_name": "Demo Candidate"})
    doc = Document(user_id=uid, category="personal", processing_status="completed",
                   file_name="portfolio.pdf", file_path=uuid4().hex)
    session.add_all([profile, doc])
    session.flush()
    for key in ("start_date", "end_date"):
        data["experience"][key] = date.fromisoformat(data["experience"][key])
    session.add_all([
        Experience(profile_id=profile.id, **data["experience"]),
        Project(profile_id=profile.id, **data["project"]),
        Education(profile_id=profile.id, degree=data["degree"], institution=data["institution"],
                  graduation_date=date.fromisoformat(data["graduation_date"])),
        *[Skill(id=sid, profile_id=profile.id, skill_name=name)
          for sid, name in zip(sorted(uuid4() for _ in data["skills"]), data["skills"], strict=True)],
    ])
    chunks = {}
    for page, text in enumerate(data["portfolio"], 1):
        chunk_id = uuid4()
        session.add(DocumentChunk(id=chunk_id, document_id=doc.id, page_number=page,
                                  chunk_order=page-1, chunk_content=text))
        chunks[page] = SearchChunk(document_id=doc.id, chunk_id=chunk_id, page_number=page, text=text)
    session.flush()
    return uid, chunks


def recorded(call):
    def respond(**request):
        assert request == call["request"], "Production request differs from saved run"
        return call["text"]
    return respond


def replay_assembly():
    with (RESULTS / "per_jd.csv").open(encoding="utf8") as f:
        scores = {r["jd"]: r for r in csv.DictReader(f)}
    with (HERE / "per_jd.csv").open(encoding="utf8") as f:
        baseline = {r["jd"]: r for r in csv.DictReader(f)}
    rows = []
    accepted = {}
    with Session(get_engine()) as session:
        uid, chunks = seed(session)
        for jd, analysis in dataset().items():
            job = JobDescription(user_id=uid, title=analysis.title, description=analysis.title,
                                 analysis=analysis.model_dump(mode="json"))
            session.add(job)
            session.flush()
            match = load(ROOT / "per_requirement" / "runs" / f"{jd}.json")
            text, = [p["text"] for m in match["output"] if m["type"] == "message"
                     for p in m["content"] if p["type"] == "output_text"]
            draft = load(RUNS / f"{jd}-draft.json")
            old = load(HERE / "runs" / f"{jd}-draft.json")
            assert old["request"]["inputs"] == {k: v for k, v in draft["request"]["inputs"].items()
                                                 if k != "bullet_slots"}
            review = load(RUNS / f"{jd}-review.json")
            row = dict(jd=jd, previous=baseline[jd]["hybrid"], accepted=scores[jd]["hybrid"],
                       disputed_claims=scores[jd]["unsupported"], reason="", skills="", jobs="", projects="")
            with (patch.object(matcher, "hybrid_search_many", return_value=[chunks[i] for i in match["pages"]]),
                  patch.object(matcher, "structured_response", return_value=text),
                  patch.object(resumes, "structured_response", side_effect=recorded(draft)),
                  patch.object(resume_validation, "structured_response", side_effect=recorded(review)) as reviewer):
                # Verify the default service path as well as the historical hybrid comparison.
                try:
                    default = resumes.generate_resume(session, uid, job.id)
                except ResumeGenerationError:
                    assert scores[jd]["deterministic"] == "0", jd
                else:
                    assert scores[jd]["deterministic"] == "1", jd
                    assert len(default.citations) == int(scores[jd]["claims"])
                    accepted[jd] = default
                reviewer.assert_not_called()
                try:
                    result = resumes.generate_resume(session, uid, job.id, llm_review=True)
                except ResumeGenerationError as error:
                    assert row["accepted"] == "0", (jd, error)
                    row["reason"] = str(error)
                else:
                    assert row["accepted"] == "1"
                    assert len(result.citations) == int(scores[jd]["claims"])
                    content = result.content
                    row.update(skills=len(content.skills), jobs=len(content.experience),
                               projects=len(content.projects))
            assert reviewer.call_count == int(scores[jd]["deterministic"]), jd
            rows.append(row)
        session.rollback()
    return rows, accepted


def main():
    rows, accepted = replay_assembly()
    write("assembly.csv", rows)
    print("Jobs:", len(rows), "default accepted:", len(accepted),
          "hybrid accepted:", sum(int(r["accepted"]) for r in rows))


if __name__ == "__main__":
    main()
