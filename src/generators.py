"""Generators: call the 3 generator models sequentially and collect candidate answers (D3, D13).

Each generator answers the original question independently. If a primary fails or returns
nothing, its fallback id is tried (D20); a generator that still fails is skipped.
"""

import time

from src.openrouter import answer_text, call_model

# D15: a short, honest system prompt that elicits the citation + calibration behaviors the
# rubric and citation-verifier evaluate. Not gaming - it asks for sources and honest
# uncertainty, which is just a good answer.
SYSTEM_PROMPT = (
    "Answer directly and concisely. If you state factual claims, include source URLs "
    "where possible. If the answer is uncertain or cannot be known, say so plainly "
    "rather than guessing."
)


def run_generators(question: str, api_key: str, cfg: dict) -> list:
    """Ask each generator the question independently. One answer dict per success; failures skipped."""
    answers = []
    for gen in cfg["generators"]:
        answer = _call_generator(gen, question, api_key, cfg)
        if answer is not None:
            answers.append(answer)
    return answers


def _call_generator(gen: dict, question: str, api_key: str, cfg: dict) -> dict | None:
    """Call a generator, then its fallback if the primary fails/empties (D20). Returns an answer dict or None."""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    for model_id in _ids(gen):
        start = time.time()
        response = call_model(model_id, messages, api_key, cfg)
        latency_ms = int((time.time() - start) * 1000)
        if response is None:
            continue
        answer = answer_text(response)
        if not answer:
            continue   # empty answer -> try the fallback
        # family is the slot's family; if a cross-family fallback answered, model_id is still exact.
        return {
            "model_id": model_id,
            "family": gen["family"],
            "answer": answer,
            "latency_ms": latency_ms,
            "tokens": _tokens(response),
        }
    print(f"[generators] {gen['model_id']} failed (incl. fallback) - skipping")
    return None


def _ids(spec: dict) -> list:
    """The primary model id, then the fallback id if present (D20)."""
    ids = [spec["model_id"]]
    if spec.get("fallback"):
        ids.append(spec["fallback"])
    return ids


def _tokens(response: dict) -> int:
    """Total tokens reported by the provider, or 0 if absent."""
    usage = response.get("usage") or {}
    return usage.get("total_tokens", 0)
