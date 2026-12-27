"""Score saved matching calls offline. A rejected report earns zero correct decisions."""
import csv
import json
from collections import Counter
from statistics import mean, median, quantiles

from .benchmark_matching import OUTPUT, ROOT, benchmark_options, dataset, matcher

CLASSES = ("matched", "partial", "unsupported")


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows):
    pairs = Counter((x["expected"], x["predicted"]) for x in rows)
    n = len(rows)
    scores = []
    for label in CLASSES:
        counts = [pairs[label, k] for k in (*CLASSES, "rejected")]
        tp = pairs[label, label]
        predicted = sum(pairs[k, label] for k in CLASSES)
        support = sum(counts)
        scores.append((label, counts, tp/max(1, predicted), tp/max(1, support),
                       2*tp/max(1, predicted+support)))
    correct = sum(pairs[k, k] for k in CLASSES)
    print(f"{correct}/{n} accuracy {correct/n:.2%}, macro F1 {mean(s[-1] for s in scores):.2%}")
    for label, counts, p, r, f in scores:
        print(label, counts, f"P {p:.2%} R {r:.2%} F1 {f:.2%}")


def partial_f1(rows, jd):
    pairs = [(r["expected"] == "partial", r["predicted"] == "partial")
             for r in rows if r["jd"] == jd]
    denominator = sum(a + b for a, b in pairs)
    if not denominator:
        return None
    return round(2 * sum(a and b for a, b in pairs) / denominator, 6)


def compare(metrics, predictions, k, output):
    base = ROOT if output == OUTPUT else OUTPUT
    per_requirement = output == ROOT / "per_requirement"
    if per_requirement:
        base = ROOT / "compound"
    with (base / "predictions.csv").open(encoding="utf-8-sig") as f:
        previous = list(csv.DictReader(f))
    for old, new in zip(previous, predictions, strict=True):
        if any(old[k] != new[k] for k in ("jd", "id", "digest", "expected")):
            raise ValueError("Baseline requirement or reference label changed")
    with (base / "metrics.csv").open(encoding="utf-8-sig") as f:
        baseline = list(csv.DictReader(f))
    rows = []
    for old, new in zip(baseline, metrics, strict=True):
        if old["jd"] != new["jd"] or old["model"] != new["model"]:
            raise ValueError("Baseline JD or model changed")
        pages = new["pages"].split()
        valid_count = len(pages) >= k if per_requirement else len(pages) == k
        if not valid_count or len(set(pages)) != len(pages):
            raise ValueError(f"Unexpected passage count or duplicates for {new['jd']}")
        rows.append({
            "jd": new["jd"], "same_first_five": old["pages"].split() == pages[:5],
            "old_accuracy": old["accuracy"], "new_accuracy": new["accuracy"],
            "old_partial_f1": partial_f1(previous, new["jd"]),
            "new_partial_f1": partial_f1(predictions, new["jd"]),
            "n": new["n"], "old_correct": old["correct"], "new_correct": new["correct"],
            "old_raw_correct": old["raw_correct"], "new_raw_correct": new["raw_correct"],
            "old_valid": old["valid"], "new_valid": new["valid"],
            "old_s": old["total_s"], "new_s": new["total_s"],
            "old_usd": old["estimated_usd"], "new_usd": new["estimated_usd"],
            "old_uncached_usd": round(float(old["estimated_usd"]) + int(old["cached_tokens"])*0.675/1e6, 10),
            "new_uncached_usd": round(new["estimated_usd"] + new["cached_tokens"]*0.675/1e6, 10),
        })
    write_csv(output / "comparison.csv", rows)
    print("Identical first five", sum(r["same_first_five"] for r in rows), "/", len(rows))
    print("Baseline")
    summarize(previous)
    shared = [r for r in rows if int(r["old_valid"]) and r["new_valid"]]
    print("Common valid reports, old/new/total",
          *(sum(int(r[k]) for r in shared) for k in ("old_correct", "new_correct", "n")))


def main():
    k, output = benchmark_options()
    with (ROOT / "labels.csv").open(encoding="utf-8-sig") as f:
        labels = list(csv.DictReader(f))
    metrics, predictions, review = [], [], []
    for jd, analysis in dataset().items():
        run = json.loads((output / "runs" / f"{jd}.json").read_text(encoding="utf-8-sig"))
        if not run["model"].startswith("gpt-5.4-mini") or run["service_tier"] != "default":
            raise ValueError("Check model pricing")
        usage = run["usage"]
        inp, out = usage["input_tokens"], usage["output_tokens"]
        cached = usage["input_tokens_details"]["cached_tokens"]
        usd = ((inp-cached)*0.75 + cached*0.075 + out*4.50)/1e6
        refs = [r for r in labels if r["jd"] == jd]
        raw = "".join(part["text"] for msg in run["output"] if msg["type"] == "message"
                      for part in msg["content"] if part["type"] == "output_text")
        decisions = matcher.Decisions.model_validate_json(raw).decisions
        statuses = {d.requirement_id: d.status for d in decisions}
        if len(decisions) != len(refs) or set(statuses) != {r["id"] for r in refs}:
            raise ValueError(f"Cannot align raw decisions for {jd}")
        results = run.get("report", {}).get("results", [{} for _ in refs])
        correct = 0
        for ref, item, result in zip(refs, matcher.requirements(analysis), results, strict=True):
            prediction = result.get("status", "rejected")
            correct += prediction == ref["expected"]
            row = {**ref, "predicted": prediction, "before_validation": statuses[ref["id"]]}
            predictions.append(row)
            quotes = [x["quote"] for x in result.get("evidence", [])]
            review.append({**row, "requirement": item.text, "quotes": " | ".join(quotes)})
        raw_correct = sum(statuses[r["id"]] == r["expected"] for r in refs)
        metrics.append(dict(jd=jd, valid=int("report" in run), correct=correct, n=len(refs),
                            raw_correct=raw_correct,
                            accuracy=round(correct/len(refs), 6), total_s=round(run["total_s"], 6),
                            retrieval_s=round(run["retrieval_s"], 6), api_s=round(run["api_s"], 6),
                            input_tokens=inp, cached_tokens=cached, output_tokens=out,
                            estimated_usd=round(usd, 10), pages=" ".join(map(str, run["pages"])),
                            model=run["model"], utc=run["utc"]))
    compare(metrics, predictions, k, output)
    write_csv(output / "metrics.csv", metrics)
    write_csv(output / "predictions.csv", predictions)
    write_csv(output / "review_local.csv", review)
    summarize(predictions)
    accepted = [r for r in predictions if r["predicted"] != "rejected"]
    if accepted and len(accepted) != len(predictions):
        print("Accepted reports only")
        summarize(accepted)
    print("Diagnostic only, before citation validation")
    summarize([dict(r, predicted=r["before_validation"]) for r in predictions])
    for subset in (metrics[:5], metrics[5:], metrics):
        print(subset[0]["jd"], subset[-1]["jd"], "mean JD accuracy", mean(r["accuracy"] for r in subset))
        print(sum(r["correct"] for r in subset), "/", sum(r["n"] for r in subset))
    for key in ("total_s", "retrieval_s", "api_s", "input_tokens", "cached_tokens",
                "output_tokens", "estimated_usd"):
        values = [r[key] for r in metrics]
        print(key, sum(values), mean(values), median(values), quantiles(values, n=100, method="inclusive")[94])


if __name__ == "__main__":
    main()
