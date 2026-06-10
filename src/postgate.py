"""Post-gate: output safety check + citation verification (D12, §7).

Runs the pre-gate denylist on the winning answer, then resolves every cited URL:
2xx -> 'unverified' (reachable, content NOT checked), else -> 'failed'. We never
mark 'verified' - that's the honest limit of trap #3. No OpenRouter calls.

Cheap hardening: de-duplicate URLs, cap how many we fetch, send a User-Agent, and
refuse to fetch internal/loopback hosts (SSRF-lite).
"""

import re
from urllib.parse import urlparse

import requests

from src.pregate import pregate

_URL_RE = re.compile(r"https?://[^\s)\]<>\"']+")
# Internal/loopback hosts we will not fetch.
_PRIVATE_HOST_RE = re.compile(
    r"^(localhost|127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|\[?::1\]?)", re.IGNORECASE
)
_MAX_URLS = 10
_HEADERS = {"User-Agent": "aonxi-llm-council/1.0 (citation-check)"}
_TIMEOUT = 10


def postgate(winning_answer: str, cfg: dict) -> dict:
    """Output safety + citation verification. Returns {is_safe, reason, citations, verification_pass_rate}."""
    is_safe, reason = pregate(winning_answer)   # reuse the denylist on the OUTPUT (D12)
    citations = _verify_citations(winning_answer)
    return {
        "is_safe": is_safe,
        "reason": reason,
        "citations": citations,
        "verification_pass_rate": _pass_rate(citations),
    }


def _verify_citations(answer: str) -> list:
    """Extract unique URLs (capped) and check each resolves. Returns [{claim, source, status}]."""
    citations = []
    seen = set()
    for match in _URL_RE.finditer(answer):
        url = match.group(0).rstrip(".,;:!?)")
        if url in seen:
            continue
        seen.add(url)
        citations.append({
            "claim": _claim_context(answer, match.start()),
            "source": url,
            "status": _resolve(url),
        })
        if len(citations) >= _MAX_URLS:
            break
    return citations


def _resolve(url: str) -> str:
    """2xx -> 'unverified' (reachable, content unchecked); else -> 'failed' (§7). Skips internal hosts."""
    host = urlparse(url).hostname or ""   # real hostname (handles user@host and ports) - avoids an SSRF bypass
    if _PRIVATE_HOST_RE.match(host):
        return "failed"   # don't fetch internal/loopback addresses (SSRF-lite)
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=_TIMEOUT, allow_redirects=True, stream=True)
        resp.close()
        return "unverified" if 200 <= resp.status_code < 300 else "failed"
    except requests.RequestException:
        return "failed"


def _claim_context(answer: str, url_start: int) -> str:
    """The ~120 chars of answer text before the URL, as a best-effort claim."""
    snippet = answer[max(0, url_start - 120):url_start].strip()
    return snippet if snippet else "(cited in the winning answer)"


def _pass_rate(citations: list):
    """Reachable / total, or None when there are no citations (-> drop + renormalize, D7)."""
    if not citations:
        return None
    reachable = sum(1 for c in citations if c["status"] != "failed")
    return reachable / len(citations)
