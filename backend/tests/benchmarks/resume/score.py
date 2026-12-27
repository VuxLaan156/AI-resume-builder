"""Score a frozen paired run without network requests. Run as a module."""
import csv
import hashlib
import statistics
from time import perf_counter

from backend.app.services.errors import ResumeGenerationError
from .benchmark import HERE, Review, dataset, deterministic, load, replay, run

RESULTS = HERE / "assigned"


def write(name, rows):
    with (RESULTS / name).open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def usage(row, name, call):
    u = call["usage"]
    a, b = u["input_tokens"], u["output_tokens"]
    c = u["input_tokens_details"]["cached_tokens"]
    assert call["model"] == "gpt-5.4-mini-2026-03-17" and call["tier"] == "default"
    usd = ((a-c)*.75 + c*.075 + b*4.5) / 1e6
    row.update({f"{name}_input": a, f"{name}_cached": c, f"{name}_output": b,
                f"{name}_usd": round(usd, 9), f"{name}_s": round(call["seconds"], 6)})
    return usd


def main():
    labels = load(RESULTS / "unsupported.json")
    rows, audit = [], []
    for jd, analysis in dataset().items():
        draft, evidence, claims, gen, review = run(jd, replay(jd, analysis), False)
        paths = {c["claim_id"] for c in claims}
        errors = labels.get(jd, {})
        assert errors.keys() <= paths
        raw = Review.model_validate_json(review["text"]).verdicts
        verdicts = {v.claim_id: v.supported for v in raw}
        assert len(raw) == len(paths) and verdicts.keys() == paths
        for c in claims:
            key = c["claim_id"]
            audit.append(dict(jd=jd, path=key, text=c["text"],
                              cited_fields=" | ".join(f["field"] for f in c["sources"]),
                              cited_values=" | ".join(f["value"] for f in c["sources"]),
                              unsupported=int(key in errors), rationale=errors.get(key, ""),
                              reviewer_rejected=int(not verdicts[key])))
        failures = []
        for section, kind in (("experience","experience"), ("projects","project")):
            for i, entry in enumerate(getattr(draft, section)):
                for j, bullet in enumerate(entry.bullets):
                    for k in bullet.evidence_ids:
                        src = evidence.get(k, {})
                        if src.get("type") != kind or src.get("record") != entry.record:
                            failures.append(f"{section}.{i}.{j} {entry.record} vs {k} "
                                            f"{src.get('type')} {src.get('record')}")
        times = []
        reason = ""
        for _ in range(501):
            start = perf_counter()
            try:
                local = deterministic(draft, evidence, claims)
                if not local:
                    reason = "Unsupported quantity"
            except ResumeGenerationError as exc:
                reason, local = str(exc), False
            times.append(perf_counter()-start)
        elapsed = statistics.median(times[1:])
        llm = bool(claims) and all(verdicts.values())
        row = dict(jd=jd, claims=len(claims), unsupported=len(errors),
                   deterministic=int(local), llm=int(llm), hybrid=int(local and llm),
                   deterministic_ms=round(elapsed*1000, 6), local_failure=reason,
                   mismatched_citations=len(failures), example=next(iter(failures),""),
                   review_flags=sum(not ok for ok in verdicts.values()),
                   draft_sha256=hashlib.sha256(gen["text"].encode()).hexdigest())
        usage(row, "draft", gen)
        usage(row, "review", review)
        rows.append(row)
    previous = RESULTS / "per_jd.csv"
    if previous.exists():
        with previous.open(encoding="utf8") as f:
            assert [r["draft_sha256"] for r in csv.DictReader(f)] == [r["draft_sha256"] for r in rows], "Relabel new drafts"
    write("per_jd.csv", rows)
    write("audit.csv", audit)
    summary = []
    for mode in ("deterministic","llm","hybrid"):
        accepted = [r for r in rows if r[mode]]
        reviews = [r for r in rows if mode == "llm" or (mode=="hybrid" and r["deterministic"])]
        def total(key, group):
            return sum(r[key] for r in group)
        cost = total("review_usd", reviews)
        latency = total("review_s", reviews) + (total("deterministic_ms", rows)/1000 if mode!="llm" else 0)
        summary.append(dict(mode=mode, accepted=len(accepted), nonempty=sum(bool(r['claims']) for r in rows),
                            accepted_claims=total("claims",accepted), unsupported=total("unsupported",accepted),
                            affected_drafts=sum(r["unsupported"]>0 for r in accepted),
                            review_calls=len(reviews), validation_ms_per_attempt=round(latency*1000/len(rows),6),
                            extra_usd=round(cost,9), total_usd=round(cost+total("draft_usd",rows),9),
                            mean_s=round((latency+total("draft_s",rows))/len(rows),4)))
    write("summary.csv", summary)
    print(*summary,sep="\n")
    print("claims, unsupported, true positives",len(audit),sum(r["unsupported"] for r in audit),
          sum(r["unsupported"]*r["reviewer_rejected"] for r in audit))
    print("draft/review",[(key,sum(r[key] for r in rows)) for key in rows[0] if key.endswith(("_input","_output","_usd","_s"))])
    print([(r["jd"], r["claims"],r["unsupported"],r["mismatched_citations"],r["review_flags"]) for r in rows])


if __name__ == "__main__":
    main()
