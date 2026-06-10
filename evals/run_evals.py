"""Eval harness: run questions.json through the council, save report.json, print a summary.

Usage (from the repo root):  python evals/run_evals.py
Spends ~5 OpenRouter calls per question (the adversarial case is 0 - the pre-gate refuses it).
"""

import json
import os
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))

from dotenv import load_dotenv

from src.run import load_config, run_council


def _summary(results: list, total_seconds: float) -> dict:
    """Summary stats over the eval results."""
    status_counts = {}
    decided_confidences = []
    for r in results:
        status = r["decision"]["status"]
        status_counts[status] = status_counts.get(status, 0) + 1
        if status == "decided":
            decided_confidences.append(r["decision"]["confidence"]["score"])
    avg_conf = round(sum(decided_confidences) / len(decided_confidences), 4) if decided_confidences else None
    return {
        "cases": len(results),
        "status_counts": status_counts,
        "avg_confidence_decided": avg_conf,
        "cost_usd": 0.0,            # free models only
        "total_seconds": total_seconds,
    }


def main():
    cfg = load_config()
    load_dotenv(root / ".env")
    api_key = os.getenv("OPENROUTER_API_KEY")
    questions = json.loads((root / "evals" / "questions.json").read_text(encoding="utf-8"))

    results = []
    out_path = root / "evals" / "report.json"
    start_all = time.time()
    for q in questions:
        print(f"[{q['id']}] {q['question']}")
        t0 = time.time()
        decision = run_council(q["question"], cfg, api_key)
        elapsed = round(time.time() - t0, 1)
        print(f"    -> status={decision['status']}  confidence={decision['confidence']['score']}  ({elapsed}s)")
        results.append({"id": q["id"], "type": q["type"], "expected": q.get("expected"), "decision": decision})
        # Incremental save: a throttled/partial run still leaves a usable report + keeps progress.
        report = {"summary": _summary(results, round(time.time() - start_all, 1)), "results": results}
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\nsaved {out_path}")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
