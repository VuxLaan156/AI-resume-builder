"""Evaluate frozen drafts and the default service path. No live model calls."""
import csv
import hashlib
import statistics

from .benchmark import ROOT, dataset, load, replay, run
from .check_assembly import replay_assembly
from .score import RESULTS, write


def read(path):
    with path.open(encoding="utf8") as stream:
        return list(csv.DictReader(stream))


def copied_facts(content, candidate):
    """Compare only fields the server copies for sections present in the final resume."""
    pairs = [(content.personal_information.full_name, "Demo Candidate")]
    for section, expected, fields in (
        (content.education, candidate, ("degree", "institution", "graduation_date")),
        (content.experience, candidate["experience"], ("job_title", "company_name", "start_date", "end_date")),
        (content.projects, candidate["project"], ("project_name",)),
    ):
        for entry in section:
            actual = entry.model_dump(mode="json")
            pairs.extend((actual[field], expected[field]) for field in fields)
    return sum(a == b for a, b in pairs), len(pairs)


def main():
    jobs = dataset()
    candidate = load(ROOT / "candidate.json")
    scores = {r["jd"]: r for r in read(RESULTS / "per_jd.csv")}
    labels = read(RESULTS / "coverage_labels.csv")
    expected = {(r["jd"], r["id"]) for r in read(ROOT / "labels.csv") if r["expected"] == "matched"}
    assert len(labels) == len(expected) == 82
    assert {(r["jd"], r["requirement"]) for r in labels} == expected
    disputed = load(RESULTS / "unsupported.json")
    _, accepted = replay_assembly()
    rows = []
    for jd, analysis in jobs.items():
        inputs = replay(jd, analysis)
        draft, evidence, claims, gen, _ = run(jd, inputs, live=False)
        digest = hashlib.sha256(gen["text"].encode()).hexdigest()
        score = scores[jd]
        assert score["draft_sha256"] == digest
        refs = [r for r in labels if r["jd"] == jd]
        paths = {c["claim_id"] for c in claims}
        assert len(paths) == int(score["claims"]) and set(disputed.get(jd, {})) <= paths
        entries = [*draft.experience, *draft.projects]
        units = [*draft.summary, *draft.skills, *(c for entry in entries for c in entry.bullets)]
        citations = [key for c in units for key in c.evidence_ids]
        assert len(units) == len(claims)
        valid = sum(key in evidence and key in inputs.matching.evidence for key in citations)
        assert valid == len(citations)
        result = accepted.get(jd)
        correct = checked = 0
        eligible = set()
        if result:
            assert set(result.citations) == paths
            correct, checked = copied_facts(result.content, candidate)
            eligible = paths - set(disputed.get(jd, {}))
            if result.content.education and result.content.education[0].degree == candidate["degree"]:
                eligible.add("education.0.degree")
        for ref in refs:
            assert ref["draft_sha256"] == digest
            assert set(ref["supporting_paths"].split()) <= eligible, ref
        rows.append(dict(
            jd=jd, accepted=int(bool(result)), structured_output=1, claims=len(claims),
            disputed=len(disputed.get(jd, {})), citation_references=len(citations),
            valid_references=valid, copied_facts=checked, preserved_facts=correct,
            matched_requirements=len(refs), covered=sum(bool(r["supporting_paths"]) for r in refs),
            draft_seconds=score["draft_s"], estimated_usd=score["draft_usd"],
        ))

    write("quality.csv", rows)
    for key in list(rows[0])[1:]:
        print(key, round(sum(float(r[key]) for r in rows), 9))
    print("Eligible on delivered jobs:", sum(r["matched_requirements"] for r in rows if r["accepted"]))
    times = [float(r["draft_seconds"]) for r in rows]
    print("Median and p95 draft seconds:", statistics.median(times),
          statistics.quantiles(times, n=100, method="inclusive")[94])


if __name__ == "__main__":
    main()
