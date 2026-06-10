"""Decision Object assembly + schema validation (D11).

Packs everything into the strict Decision Object, fills decision_id / created_at /
config_hash / provenance, and validates against schema/decision.schema.json before
returning. A Decision Object that doesn't match the schema raises (it never escapes).
"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import validate

SCHEMA_VERSION = "1.0.0"
_SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "decision.schema.json"


def build_decision(question: str, result: dict, answers: list, scorecards: list,
                   citations: list, cfg: dict) -> dict:
    """Assemble + schema-validate the Decision Object (D11). Raises if it does not match the schema."""
    decision_id = str(uuid.uuid4())
    decision = {
        "decision_id": decision_id,
        "schema_version": SCHEMA_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": result["status"],
        "question": question,
        "winning_answer": result["winning_answer"],
        "runner_up_answer": result["runner_up_answer"],
        "confidence": result["confidence"],
        "risks": result["risks"],
        "citations": citations,
        "provenance": _provenance(answers, scorecards, cfg),
        # Links to the audit entry by the shared decision_id (spec: "id/hash linking to the
        # audit log entry"). Tamper-evidence is the hash chain (audit.verify_chain), not this ref.
        "audit_ref": decision_id,
    }
    validate(decision, _load_schema())
    return decision


def _provenance(answers: list, scorecards: list, cfg: dict) -> dict:
    """Build the provenance block from the generator answers + judge scorecards."""
    generators = []
    for ans in answers:
        generators.append({
            "model_id": ans["model_id"],
            "family": ans["family"],
            "latency_ms": ans["latency_ms"],
            "tokens": ans["tokens"],
        })
    judges = []
    for sc in scorecards:
        judges.append({
            "model_id": sc["model_id"],
            "family": sc["family"],
            "rubric_scores": sc["rubric_scores"],
        })
    return {
        "generators": generators,
        "judges": judges,
        "config_hash": cfg["config_hash"],
        "cost_usd": 0.0,
        # Sum of generator latencies (judges aren't separately timed in v1).
        "total_latency_ms": sum(ans["latency_ms"] for ans in answers),
    }


def _load_schema() -> dict:
    """Load the Decision Object JSON Schema."""
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
