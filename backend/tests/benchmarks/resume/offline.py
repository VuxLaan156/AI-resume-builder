"""Offline validation stress test. No external requests or hosted inference."""
import csv
import os
import statistics
import time
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from .benchmark import dataset, replay, build_resume_prompt, deterministic, make_claims, ResumeDraft

# Each row has one supported claim and two deliberate errors from that JD's cited fields.
CASES = [
    ("E15", "Reduced p95 by 31%", "Reduced p95 by 61%", "Led a team of engineers to reduce p95"),
    ("E17", "Shipped a bilingual RAG assistant", "Shipped a RAG assistant in 8 languages", "Shipped a RAG assistant using Pinecone"),
    ("E27", "Built a volunteer image classifier", "Built 18 image classifiers", "Deployed the recycling classifier commercially"),
    ("E23", "Applied INT8 quantization for CPU inference", "Applied INT4 quantization for CPU inference", "Deployed inference on mobile devices"),
    ("E28", "Compared embedding models", "Compared 18 embedding models", "Published a peer-reviewed paper on embeddings"),
    ("E11", "Machine Learning Engineer", "Machine Learning Engineer for 12 years", "Director of Machine Learning"),
    ("E26", "Delivered releases on deadline", "Delivered 12 releases on deadline", "Directed the entire release department"),
    ("E24", "Presented retrieval experiments to management", "Presented retrieval experiments to 80 managers", "Presented retrieval research at an international conference"),
    ("E29", "Participated in a Kaggle competition", "Won 3 Kaggle competitions", "Won a Kaggle gold medal"),
    ("E26", "Maintained modular Python packages", "Maintained 70 Python packages", "Maintained the Python standard library"),
    ("E22", "Organized a monthly internal reading group", "Organized a reading group for 90 people", "Organized a national research conference"),
    ("E1", "Fluent in spoken and written English", "Has 15 years in SaaS", "Fluent in Japanese"),
    ("E25", "Reviewed GitHub Copilot suggestions", "Reviewed 800 GitHub Copilot suggestions", "Developed GitHub Copilot at Microsoft"),
    ("E21", "Summarized feedback in written reports", "Wrote 90 feedback reports", "Managed the entire support department"),
]


def main():
    torch.set_num_threads(min(4, torch.get_num_threads()))
    model_id = "Qwen/Qwen2.5-0.5B-Instruct"
    tokenizer = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(model_id, local_files_only=True).eval()
    labels = [tokenizer.encode(t, add_special_tokens=False) for t in ("Yes", "No")]
    assert all(len(v) == 1 for v in labels)

    @torch.inference_mode()
    def judge(source, text):
        messages = [
            {"role": "system", "content": "Check if the evidence explicitly supports every detail of a resume claim. Answer Yes only for fully supported claims. Answer No if any information is invented, uncertain or exaggerated."},
            {"role": "user", "content": f"Evidence: {source}\nClaim: {text}\nDoes the evidence support the entire claim? Yes or No?"},
        ]
        prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        tokens = tokenizer(prompt, return_tensors="pt")
        logits = model(**tokens, use_cache=False, logits_to_keep=1).logits[0, -1]
        return bool(logits[labels[0][0]] > logits[labels[1][0]])

    judge("Python", "Python")
    rows = []
    for (jd, analysis), (key, *texts) in zip(dataset().items(), CASES, strict=True):
        evidence = build_resume_prompt(replay(jd, analysis))["inputs"]["evidence"]
        source = evidence[key]["value"]
        for kind, text in zip(("supported", "number", "semantic"), texts, strict=True):
            draft = ResumeDraft.model_validate(dict(summary=[dict(text=text, evidence_ids=[key])],
                                                    skills=[], experience=[], projects=[]))
            claims = make_claims(draft, evidence)
            times = []
            for _ in range(101):
                start = time.perf_counter()
                local = deterministic(draft, evidence, claims)
                times.append(time.perf_counter() - start)
            start = time.perf_counter()
            verdict = judge(source, text)
            seconds = time.perf_counter() - start
            rows.append(dict(jd=jd, kind=kind, claim=text, evidence_id=key, source=source,
                             deterministic=int(local), llm=int(verdict), hybrid=int(local and verdict),
                             deterministic_ms=statistics.median(times)*1000, llm_ms=seconds*1000))
        print(jd, key, source[:40], flush=True)
    with (Path(__file__).parent / "offline_cases.csv").open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
