"""CLI entry point: run the council on a single question end-to-end.

pre-gate -> generators -> judges -> aggregator -> post-gate -> Decision Object -> audit log.
Usage:  python -m src.run "your question"
"""

import hashlib
import json
import os
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

from src import aggregator, audit, decision, generators, judges, postgate
from src.pregate import pregate


def load_config(path: str = None) -> dict:
    """Load config.yaml, resolve its relative paths to absolute, and attach a reproducible config_hash."""
    root = Path(__file__).resolve().parent.parent
    config_path = Path(path) if path else root / "config.yaml"
    raw = config_path.read_text(encoding="utf-8")
    cfg = yaml.safe_load(raw)
    # Hash the RAW file (not the resolved dict, whose paths are machine-specific) - reproducible (trap #9).
    cfg["config_hash"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    for key in list(cfg["paths"]):
        cfg["paths"][key] = str(root / cfg["paths"][key])
    return cfg


def run_council(question: str, cfg: dict, api_key: str) -> dict:
    """Run one question through the whole pipeline and return its Decision Object."""
    # 1. Pre-gate the input.
    is_safe, reason = pregate(question)
    if not is_safe:
        return _emit(question, _terminal("refused", "refused at safety gate", "safety", reason), [], [], [], cfg)

    # 2. Generators.
    answers = generators.run_generators(question, api_key, cfg)
    # Optimization: too few generators -> no_decision WITHOUT spending the judge calls (budget; same D8 outcome).
    if len(answers) < cfg["participation"]["min_generators"]:
        note = f"only {len(answers)} generator answer(s); need {cfg['participation']['min_generators']}"
        return _emit(question, _terminal("no_decision", "too few generators", "data_gap", note), answers, [], [], cfg)

    # 3. Judges.
    scorecards = judges.run_judges(question, answers, api_key, cfg)

    # 4. Aggregate to pick a winner (verification not known yet).
    result = aggregator.aggregate(answers, scorecards, cfg)
    if result["status"] != "decided":
        return _emit(question, result, answers, scorecards, [], cfg)

    # 5. Post-gate the winning answer.
    post = postgate.postgate(result["winning_answer"], cfg)
    if not post["is_safe"]:
        unsafe = _terminal("refused", "refused at safety gate", "safety", f"unsafe output: {post['reason']}")
        return _emit(question, unsafe, answers, scorecards, [], cfg)

    # 6. Re-aggregate with the verification rate -> final confidence (deterministic, same winner).
    result = aggregator.aggregate(answers, scorecards, cfg, verification_pass_rate=post["verification_pass_rate"])
    return _emit(question, result, answers, scorecards, post["citations"], cfg)


def _emit(question: str, result: dict, answers: list, scorecards: list, citations: list, cfg: dict) -> dict:
    """Build the Decision Object, append it to the audit chain, and return it."""
    decision_obj = decision.build_decision(question, result, answers, scorecards, citations, cfg)
    audit.append_entry(decision_obj, cfg)
    return decision_obj


def _terminal(status: str, method: str, risk_type: str, note: str) -> dict:
    """A no-winner result (refused / no_decision) carrying one explanatory risk."""
    return {
        "status": status,
        "winning_answer": None,
        "runner_up_answer": None,
        "confidence": {
            "score": 0.0,
            "method": method,
            "signals": {"inter_judge_agreement": None, "score_margin": None,
                        "agent_agreement": None, "verification_pass_rate": None},
        },
        "risks": [{"type": risk_type, "severity": "high", "note": note}],
    }


def main():
    if len(sys.argv) < 2:
        print('usage: python -m src.run "your question"')
        return
    cfg = load_config()
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    api_key = os.getenv("OPENROUTER_API_KEY")
    result = run_council(sys.argv[1], cfg, api_key)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
