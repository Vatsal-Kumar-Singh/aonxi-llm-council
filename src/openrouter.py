"""OpenRouter API client.

One sequential, rate-limited call helper with exponential backoff on 429 (D13)
and a response cache (D2). Returns the parsed response dict, or None on failure.
Failures (incl. body-level errors) are never cached. No concurrency.
"""

import hashlib
import json
import time
from pathlib import Path

import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def call_model(model_id: str, messages: list, api_key: str, cfg: dict) -> dict | None:
    """Call one model and return the parsed OpenRouter response, or None on failure.

    Checks the cache first (free); on a miss, paces the call (D13), POSTs with
    429 backoff, and stores the result. Only real completions are cached.
    """
    cache_path = Path(cfg["paths"]["cache"])
    key = _cache_key(model_id, messages, cfg["generation"]["temperature"])
    cached = _cache_lookup(cache_path, key)
    if cached is not None:
        return cached
    # D13: one paced call at a time keeps us under the free tier's req/min cap.
    time.sleep(60.0 / cfg["rate_limit"]["max_requests_per_min"])
    response = _post_with_backoff(model_id, messages, api_key, cfg)
    if response is None:
        return None
    _cache_store(cache_path, key, response)
    return response


def _cache_key(model_id: str, messages: list, temperature: float) -> str:
    """SHA-256 fingerprint of the call inputs — identical inputs map to the same entry."""
    blob = json.dumps(
        {"model": model_id, "messages": messages, "temperature": temperature},
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _cache_lookup(cache_path: Path, key: str) -> dict | None:
    """Return the cached response for key, or None. The cache is an append-only JSONL file."""
    if not cache_path.exists():
        return None
    for line in cache_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry["key"] == key:
            return entry["response"]
    return None


def _cache_store(cache_path: Path, key: str, response: dict) -> None:
    """Append one {key, response} entry to the JSONL cache."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"key": key, "response": response}) + "\n")


def _post_with_backoff(model_id: str, messages: list, api_key: str, cfg: dict) -> dict | None:
    """POST to OpenRouter, retrying 429s (HTTP status OR body-level) with exponential backoff (D13).

    Returns the parsed completion dict, or None on failure — so failures are never cached.
    """
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model_id,
        "messages": messages,
        "temperature": cfg["generation"]["temperature"],
    }
    timeout = cfg["generation"]["request_timeout_seconds"]
    base = cfg["rate_limit"]["backoff_base_seconds"]
    max_retries = cfg["rate_limit"]["max_retries"]
    for attempt in range(max_retries + 1):
        try:
            response = requests.post(OPENROUTER_URL, json=payload, headers=headers, timeout=timeout)
        except requests.RequestException as e:
            print(f"[openrouter] {model_id} request failed: {e}")
            return None
        body = _parse_body(response)
        # A 429 can arrive as an HTTP status OR inside a 200 body — both are retryable.
        if _is_rate_limited(response, body) and attempt < max_retries:
            wait = base * (2 ** attempt)
            print(f"[openrouter] {model_id} 429 - backoff {wait}s (attempt {attempt + 1}/{max_retries})")
            time.sleep(wait)
            continue
        if not _is_usable(response, body):
            print(f"[openrouter] {model_id} unusable response (HTTP {response.status_code}): {str(body)[:200]}")
            return None
        return body
    print(f"[openrouter] {model_id} still rate-limited after {max_retries} retries - giving up")
    return None


def _parse_body(response):
    """Parse the response JSON, or None if the body isn't JSON."""
    try:
        return response.json()
    except ValueError:
        return None


def _is_rate_limited(response, body) -> bool:
    """True if the response is a 429 — by HTTP status or a body-level error code."""
    if response.status_code == 429:
        return True
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        return body["error"].get("code") == 429
    return False


def _is_usable(response, body) -> bool:
    """True only if the response is a real completion: 2xx, no body error, has choices."""
    if response.status_code >= 400:
        return False
    if not isinstance(body, dict):
        return False
    if "error" in body:
        return False
    return "choices" in body


def answer_text(response: dict) -> str:
    """Pull the assistant's text from a chat response, or '' if absent (shared by generators + judges)."""
    if not isinstance(response, dict):
        return ""
    choices = response.get("choices")
    if not choices:
        return ""
    return choices[0].get("message", {}).get("content") or ""
