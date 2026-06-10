"""Judges: the 2 judges score the candidate answers against the rubric (D3, D5, D6).

Each judge returns per-criterion integer scores PLUS a short, bounded critique (one strength
+ one weakness per answer) - the spec's "scores plus a justification" (hard rule #2). The
justification is deliberately STRUCTURED and length-capped (D21) so a full answer can't be
smuggled into it; the *aggregator* does the rule-2b detect-and-discard on it (D22). This layer
handles only JSON validity + score correctness: malformed scores get one corrective retry
(trap #6, D19), then the judge is discarded. If a primary judge is unavailable, its fallback
is tried (D20).
"""

import json

from src.openrouter import answer_text, call_model

JUDGE_SYSTEM = (
    "You are a strict evaluator. You are FORBIDDEN from answering the question yourself. "
    "For each candidate answer, return per-criterion integer scores and a SHORT critique OF THAT "
    "ANSWER - one strength and one weakness, each a brief phrase. Critique the answer; never write "
    "your own answer to the question. Output ONLY a JSON object - any prose outside it is rejected."
)


def run_judges(question: str, answers: list, api_key: str, cfg: dict) -> list:
    """Have each judge score the candidate answers. Returns one scorecard dict per valid judge."""
    scorecards = []
    for judge in cfg["judges"]:
        scorecard = _call_judge(judge, question, answers, api_key, cfg)
        if scorecard is not None:
            scorecards.append(scorecard)
    return scorecards


def _call_judge(judge: dict, question: str, answers: list, api_key: str, cfg: dict) -> dict | None:
    """Call a judge (its fallback if unavailable, D20); parse + validate. Returns a scorecard or None."""
    messages = [
        {"role": "system", "content": JUDGE_SYSTEM},
        {"role": "user", "content": _build_judge_prompt(question, answers, cfg)},
    ]
    for model_id in _ids(judge):
        response = call_model(model_id, messages, api_key, cfg)
        if response is None:
            continue   # unavailable -> try the fallback
        parsed = _parse_scorecard(answer_text(response), len(answers), cfg)
        if parsed is None:
            parsed = _retry_parse(model_id, messages, answer_text(response), len(answers), api_key, cfg)
        if parsed is None:
            print(f"[judges] {model_id} returned invalid scores - discarding (trap #6)")
            return None   # responded but the scores are unusable -> discard (don't fall back on bad format)
        return {
            "model_id": model_id,
            "family": judge["family"],
            "rubric_scores": parsed["scores"],
            "justification": parsed["justification"],
        }
    print(f"[judges] {judge['model_id']} unavailable (incl. fallback) - skipping")
    return None


def _ids(spec: dict) -> list:
    """The primary model id, then the fallback id if present (D20)."""
    ids = [spec["model_id"]]
    if spec.get("fallback"):
        ids.append(spec["fallback"])
    return ids


def _retry_parse(model_id: str, messages: list, bad_output: str, num_answers: int, api_key: str, cfg: dict):
    """Trap #6: ONE corrective retry for malformed JSON - show the bad output, demand the JSON. Parsed or None."""
    corrective = messages + [
        {"role": "assistant", "content": bad_output[:1000]},
        {"role": "user", "content": "That was not valid. Output ONLY the JSON object (scores + justification) - no other text."},
    ]
    response = call_model(model_id, corrective, api_key, cfg)
    if response is None:
        return None
    return _parse_scorecard(answer_text(response), num_answers, cfg)


def _build_judge_prompt(question: str, answers: list, cfg: dict) -> str:
    """Build the judge prompt: question + candidate answers + rubric + the required JSON shape."""
    criteria = list(cfg["rubric"]["weights"].keys())
    lo, hi = cfg["rubric"]["scale_min"], cfg["rubric"]["scale_max"]
    fields = cfg["judge_justification"]["fields"]
    cap = cfg["judge_justification"]["max_chars"]
    lines = [f"Question:\n{question}\n", "Candidate answers:"]
    for i, ans in enumerate(answers, start=1):
        lines.append(f"\nAnswer {i}:\n{ans['answer']}")
    lines.append(f"\nScore each answer on each criterion as an integer from {lo} to {hi}:")
    for crit in criteria:
        lines.append(f"  - {crit}")
    lines.append(f"\nAlso give a short critique of each answer - {', '.join(fields)}, each under {cap} characters (a phrase, not a paragraph).")
    scores_shape = {}
    just_shape = {}
    for i in range(1, len(answers) + 1):
        scores_shape[str(i)] = {crit: hi for crit in criteria}
        just_shape[str(i)] = {f: "..." for f in fields}
    lines.append("\nOutput ONLY this JSON object, nothing else (replace the example values with yours):")
    lines.append(json.dumps({"scores": scores_shape, "justification": just_shape}))
    return "\n".join(lines)


def _parse_scorecard(text: str, num_answers: int, cfg: dict):
    """Parse the judge response. Returns {scores, justification} or None if the SCORES are malformed (trap #6).

    The justification is passed through raw - the aggregator does the rule-2b smuggle check (D22),
    not this layer.
    """
    data = _strict_json(text)
    if not isinstance(data, dict):
        return None
    scores = _validate_scores(data.get("scores"), num_answers, cfg)
    if scores is None:
        return None
    return {"scores": scores, "justification": data.get("justification")}


def _validate_scores(scores, num_answers: int, cfg: dict):
    """Validate every answer x criterion is an integer in [scale_min, scale_max]. Returns the clean dict or None."""
    if not isinstance(scores, dict):
        return None
    criteria = list(cfg["rubric"]["weights"].keys())
    lo, hi = cfg["rubric"]["scale_min"], cfg["rubric"]["scale_max"]
    clean = {}
    for i in range(1, num_answers + 1):
        per_answer = scores.get(str(i))
        if not isinstance(per_answer, dict):
            return None
        row = {}
        for crit in criteria:
            value = per_answer.get(crit)
            # bool is a subclass of int in Python - exclude it explicitly.
            if isinstance(value, bool) or not isinstance(value, int) or value < lo or value > hi:
                return None
            row[crit] = value
        clean[str(i)] = row
    return clean


def _strict_json(text: str):
    """The response must be PURELY a JSON object (a ```json fence is tolerated). Prose around it -> None."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    if not (cleaned.startswith("{") and cleaned.endswith("}")):
        return None
    try:
        return json.loads(cleaned)
    except ValueError:
        return None
