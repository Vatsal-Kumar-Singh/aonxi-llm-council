"""Audit log: append-only, hash-chained JSONL (hard rule #5).

Each entry stores a SHA-256 of itself (entry_hash) and the previous entry's
entry_hash (previous_hash). Editing or deleting any past entry breaks the chain,
so tampering is detectable. The first entry chains to a fixed seed.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SEED_HASH = "0" * 64


def append_entry(decision: dict, cfg: dict, event_type: str = "decision") -> str:
    """Append a hash-chained entry for a decision. Returns this entry's hash (use as audit_ref)."""
    log_path = Path(cfg["paths"]["audit_log"])
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "decision_id": decision["decision_id"],
        "event_type": event_type,
        "payload": decision,
        "previous_hash": _last_hash(log_path),
    }
    entry["entry_hash"] = _hash_entry(entry)   # hashes the fields above (entry_hash not yet present)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    return entry["entry_hash"]


def verify_chain(cfg: dict) -> tuple:
    """Recompute every entry hash + check the chain. Returns (ok: bool, problems: list)."""
    log_path = Path(cfg["paths"]["audit_log"])
    if not log_path.exists():
        return (True, [])
    problems = []
    previous = SEED_HASH
    line_no = 0
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        line_no += 1
        entry = json.loads(line)
        stored = entry.get("entry_hash")
        body = dict(entry)
        body.pop("entry_hash", None)
        if stored != _hash_entry(body):
            problems.append(f"entry {line_no} ({entry.get('decision_id')}): entry_hash mismatch (tampered)")
        if entry.get("previous_hash") != previous:
            problems.append(f"entry {line_no} ({entry.get('decision_id')}): previous_hash does not chain")
        previous = stored
    return (len(problems) == 0, problems)


def _hash_entry(entry: dict) -> str:
    """SHA-256 of the entry's canonical JSON (keys sorted, so the hash is stable)."""
    blob = json.dumps(entry, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _last_hash(log_path: Path) -> str:
    """The last entry's entry_hash, or the seed if the log is empty/missing."""
    if not log_path.exists():
        return SEED_HASH
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        return SEED_HASH
    return json.loads(lines[-1]).get("entry_hash", SEED_HASH)
