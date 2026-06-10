"""Aggregator: combine judge scorecards into a winner + earned confidence (D7-D10).

Pure logic, no API calls. Applies the confidence formula (D7), the inter-judge
blend (D9), the participation gates + soft cap (D8), and the tie-break (D10).

Rule 2b (D22): the aggregator itself detects + discards a judge that smuggled an answer
into its (bounded) justification - judges.py only rejects malformed JSON / bad scores
(trap #6). So smuggle-detection lives here, on the raw justification the judge returned.

Index convention: answer positions are 1-based strings ("1".."N") matching the
keys in each judge's `rubric_scores` and the order of `answers` (Answer i == answers[i-1]).
Every no_decision path attaches a risk explaining why.
"""

import re

_METHOD = "weighted signals (D7), drop+renormalize when no citations, participation cap (D8), tie-break (D10)"


def aggregate(answers: list, scorecards: list, cfg: dict, verification_pass_rate=None) -> dict:
    """Pick a winner + earned confidence. Returns {status, winning_answer, runner_up_answer, confidence, risks}."""
    # Rule 2b (D22): the aggregator detects + discards a judge that smuggled an answer into its
    # justification (structural: wrong shape or over the length cap). Each discard becomes a risk.
    scorecards, risks = _filter_smuggled(scorecards, answers, cfg)
    # D8 hard gates — each returns a no_decision WITH a risk (so the caller knows why).
    if len(scorecards) < cfg["participation"]["min_judges"]:
        return _no_decision(f"only {len(scorecards)} judge(s) returned a clean scorecard; need {cfg['participation']['min_judges']}", risks)
    if len(answers) < cfg["participation"]["min_generators"]:
        return _no_decision(f"only {len(answers)} generator answer(s); need {cfg['participation']['min_generators']}", risks)

    ranked = sorted(_combined_scores(answers, scorecards, cfg), key=lambda pair: pair[1], reverse=True)
    winner_pos, winner_score = ranked[0]
    runner_pos, runner_score = ranked[1]   # safe: >=2 answers guaranteed by the gate above

    concordance = _winner_concordance(answers, scorecards, cfg)
    blend = cfg["confidence"]["inter_judge_blend"]
    inter_judge = (blend["score_closeness"] * _score_closeness(answers, scorecards, cfg)
                   + blend["winner_concordance"] * concordance)
    signals = {
        "inter_judge_agreement": inter_judge,
        "score_margin": _score_margin(winner_score, runner_score, cfg),
        "agent_agreement": _agent_agreement(answers),
        "verification_pass_rate": verification_pass_rate,
    }

    if concordance < 1.0:   # D10: the judges split on the winner
        risks.append({"type": "ambiguity", "severity": "med", "note": "judges split on the winner"})
        if signals["score_margin"] <= cfg["tie_break"]["epsilon"]:
            risks.append({"type": "ambiguity", "severity": "high", "note": "aggregate margin below tie-break epsilon (dead heat)"})
            return _decision("no_decision", None, None, 0.0, signals, risks)

    # Cap applied AFTER weighting: a half-empty council can't claim high confidence (D8).
    score = _apply_participation_cap(_confidence(signals, cfg), len(answers), cfg)
    return _decision("decided", answers[winner_pos - 1]["answer"], answers[runner_pos - 1]["answer"], score, signals, risks)


def _combined_scores(answers: list, scorecards: list, cfg: dict) -> list:
    """For each answer position, the mean across judges of its weighted rubric score. Returns [(pos, score)]."""
    weights = cfg["rubric"]["weights"]
    result = []
    for pos in range(1, len(answers) + 1):
        per_judge = []
        for sc in scorecards:
            row = sc["rubric_scores"].get(str(pos))
            if row is not None:
                per_judge.append(_weighted(row, weights))
        combined = sum(per_judge) / len(per_judge) if per_judge else 0.0
        result.append((pos, combined))
    return result


def _weighted(row: dict, weights: dict) -> float:
    """Weighted sum of one judge's per-criterion scores for one answer."""
    return sum(row[crit] * weights[crit] for crit in weights)


def _score_margin(winner_score: float, runner_score: float, cfg: dict) -> float:
    """(winner - runner_up) / score range, in 0..1. Guards a zero range (misconfig)."""
    score_range = cfg["rubric"]["scale_max"] - cfg["rubric"]["scale_min"]
    if score_range <= 0:
        return 0.0
    return (winner_score - runner_score) / score_range


def _score_closeness(answers: list, scorecards: list, cfg: dict) -> float:
    """1 - (avg abs difference between the two judges' per-answer scores / range), in 0..1."""
    score_range = cfg["rubric"]["scale_max"] - cfg["rubric"]["scale_min"]
    if score_range <= 0 or len(scorecards) < 2:
        return 1.0
    weights = cfg["rubric"]["weights"]
    judge_a, judge_b = scorecards[0], scorecards[1]
    diffs = []
    for pos in range(1, len(answers) + 1):
        a = _weighted(judge_a["rubric_scores"][str(pos)], weights)
        b = _weighted(judge_b["rubric_scores"][str(pos)], weights)
        diffs.append(abs(a - b))
    avg_diff = sum(diffs) / len(diffs) if diffs else 0.0
    return 1.0 - (avg_diff / score_range)


def _winner_concordance(answers: list, scorecards: list, cfg: dict) -> float:
    """1.0 if every judge's top-scored answer is the same one, else 0.0 (D9)."""
    if len(scorecards) < 2:
        return 1.0
    weights = cfg["rubric"]["weights"]
    top_picks = []
    for sc in scorecards:
        best_pos, best_score = None, None
        for pos in range(1, len(answers) + 1):
            s = _weighted(sc["rubric_scores"][str(pos)], weights)
            if best_score is None or s > best_score:   # strict > : ties go to the lower position (deterministic)
                best_pos, best_score = pos, s
        top_picks.append(best_pos)
    return 1.0 if len(set(top_picks)) == 1 else 0.0


def _agent_agreement(answers: list) -> float:
    """Average pairwise Jaccard word-overlap across the generator answers (D7). Crude by design (trap #2)."""
    word_sets = []
    for ans in answers:
        word_sets.append(set(re.findall(r"[a-z0-9]+", ans["answer"].lower())))
    pair_scores = []
    for i in range(len(word_sets)):
        for j in range(i + 1, len(word_sets)):
            pair_scores.append(_jaccard(word_sets[i], word_sets[j]))
    return sum(pair_scores) / len(pair_scores) if pair_scores else 0.0


def _jaccard(a: set, b: set) -> float:
    """|intersection| / |union|, guarding an empty union."""
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _confidence(signals: dict, cfg: dict) -> float:
    """Weighted combine of the available signals; drop None signals and renormalize (D7)."""
    weights = cfg["confidence"]["weights"]
    active_total = 0.0
    score = 0.0
    for key, weight in weights.items():
        value = signals.get(key)
        if value is None:
            continue
        active_total += weight
        score += weight * value
    if active_total <= 0:   # guard div by zero
        return 0.0
    return score / active_total


def _apply_participation_cap(score: float, gens_ok: int, cfg: dict) -> float:
    """D8 soft cap: with fewer than the full set of generators, confidence can't exceed gens_ok / total."""
    total_gens = len(cfg["generators"])
    if total_gens <= 0 or gens_ok >= total_gens:
        return score
    return min(score, gens_ok / total_gens)


def _filter_smuggled(scorecards: list, answers: list, cfg: dict) -> tuple:
    """Rule 2b (D22): drop any judge whose justification smuggled an answer (wrong shape / over the cap).

    Returns (clean_scorecards, risks) — one risk note per discarded judge so the action is auditable.
    """
    clean = []
    risks = []
    for sc in scorecards:
        if _justification_ok(sc.get("justification"), answers, cfg):
            clean.append(sc)
        else:
            risks.append({
                "type": "data_gap",
                "severity": "med",
                "note": f"discarded judge {sc.get('model_id')}: justification missing or over the length cap (suspected smuggled answer, rule 2b)",
            })
    return clean, risks


def _justification_ok(justification, answers: list, cfg: dict) -> bool:
    """True only if the justification is the bounded shape: one entry per answer, each field a non-empty string within the cap."""
    rules = cfg["judge_justification"]
    cap = rules["max_chars"]
    if not isinstance(justification, dict):
        return False
    for pos in range(1, len(answers) + 1):
        entry = justification.get(str(pos))
        if not isinstance(entry, dict):
            return False
        for field in rules["fields"]:
            value = entry.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > cap:
                return False
    return True


def _decision(status: str, winning, runner_up, score: float, signals: dict, risks: list) -> dict:
    """Assemble an aggregation result (one consistent shape for every exit path)."""
    return {
        "status": status,
        "winning_answer": winning,
        "runner_up_answer": runner_up,
        "confidence": {"score": round(score, 4), "method": _METHOD, "signals": signals},
        "risks": risks,
    }


def _no_decision(reason: str, extra_risks: list = None) -> dict:
    """A no_decision result: any prior risks (e.g. discarded judges) plus one explanatory risk."""
    risks = list(extra_risks or [])
    risks.append({"type": "data_gap", "severity": "high", "note": reason})
    empty = {"inter_judge_agreement": None, "score_margin": None, "agent_agreement": None, "verification_pass_rate": None}
    return _decision("no_decision", None, None, 0.0, empty, risks)
