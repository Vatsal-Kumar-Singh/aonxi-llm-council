# Code Walkthrough

A function-by-function map of the codebase, in the order data flows through it. For each
function: **what it does** and **where it leads in the chain**. Read top to bottom and you've
followed one question from input to a signed Decision Object.

## The chain at a glance

```
                          src/run.py : run_council()  ── the orchestrator ──
                                          │
   question ─► pregate() ─unsafe?─► refused ─────────────────────────────┐
                  │ safe                                                  │
                  ▼                                                       │
        generators.run_generators()  ──┐  (each call goes through        │
                  │   < 2 answers ─► no_decision ────────────────────────┤
                  ▼                     │   openrouter.call_model())      │
        judges.run_judges()  ──────────┘                                 │
                  │                                                       │
                  ▼                                                       │
        aggregator.aggregate()  ─► no_decision (too few / dead heat) ─────┤
                  │ decided                                               │
                  ▼                                                       │
        postgate.postgate()  ─unsafe output?─► refused ──────────────────┤
                  │ safe (+ citation pass-rate)                           │
                  ▼                                                       │
        aggregator.aggregate(verification) ─► final confidence           │
                  │                                                       │
                  ▼                                                       ▼
        decision.build_decision()  ◄──────────────────────────  every exit path
                  │   (schema-validated Decision Object)
                  ▼
        audit.append_entry()  ─► hash-chained JSONL  ─► return Decision Object
```

Every branch — refused, no_decision, decided — converges on `build_decision()` + `append_entry()`,
so the system *always* returns one well-formed, audited Decision Object (trap #8).

---

## `src/run.py` — the orchestrator (entry point)

- **`load_config(path=None) -> dict`** — Reads `config.yaml`, hashes the *raw file text* into `cfg["config_hash"]` (reproducibility, trap #9), and rewrites the relative `paths` to absolute (anchored to the repo root, so the cache/audit don't land in the wrong folder). *Chain:* called once at startup by `main()` (and by every test); the `cfg` it returns is threaded into every other function.
- **`run_council(question, cfg, api_key) -> dict`** — The spine. Runs the six stages in order (pre-gate → generators → judges → aggregate → post-gate → re-aggregate) with an early exit at each failure point. *Chain:* the single function that calls `pregate`, `run_generators`, `run_judges`, `aggregate` (twice), `postgate`, and finally `_emit`. Returns the Decision Object.
- **`_emit(question, result, answers, scorecards, citations, cfg) -> dict`** — The one exit door: turns an aggregation `result` into a full Decision Object and writes it to the audit log. *Chain:* calls `decision.build_decision()` then `audit.append_entry()`; called by every branch of `run_council`.
- **`_terminal(status, method, risk_type, note) -> dict`** — Builds the no-winner `result` shape (for `refused` / `no_decision` raised *inside* run.py, e.g. the pre-gate or the too-few-generators short-circuit), carrying one explanatory risk. *Chain:* feeds `_emit`. Mirrors the shape `aggregator._no_decision` produces, so `_emit` handles every branch identically.
- **`main()`** — CLI glue: reads the question from `argv`, loads config + the `.env` API key, runs the council, prints the JSON. *Chain:* the `python -m src.run "..."` entry; calls `load_config` + `run_council`.

---

## `src/openrouter.py` — the single API door

Every model call in the system goes through here. Nothing else talks to the network.

- **`call_model(model_id, messages, api_key, cfg) -> dict | None`** — Cache-first model call: returns a cached response for free; on a miss, paces the call (rate limit), POSTs with backoff, stores the result, returns it. `None` on failure (never cached). *Chain:* called by `generators._call_generator`, `judges._call_judge`, and `judges._retry_parse` — the only three callers.
- **`_cache_key(model_id, messages, temperature) -> str`** — SHA-256 fingerprint of the call inputs, so identical inputs hit the same cache line. *Chain:* used by `call_model` for both lookup and store.
- **`_cache_lookup(cache_path, key) -> dict | None`** — Scans the append-only JSONL cache for the key. *Chain:* `call_model`'s first step (the free path).
- **`_cache_store(cache_path, key, response) -> None`** — Appends one `{key, response}` line to the cache. *Chain:* `call_model`'s last step on a successful live call.
- **`_post_with_backoff(model_id, messages, api_key, cfg) -> dict | None`** — The actual HTTP POST, retrying 429s with exponential backoff (2/4/8s, D13). Returns the parsed body, or `None` (so failures degrade to the participation gate, not a crash). *Chain:* called by `call_model` on a cache miss.
- **`_parse_body(response)`** — `response.json()` or `None` if the body isn't JSON. *Chain:* helper for `_post_with_backoff`.
- **`_is_rate_limited(response, body) -> bool`** — True if it's a 429 — by HTTP status *or* a body-level `error.code` (a 429 can hide inside an HTTP 200). *Chain:* `_post_with_backoff` uses it to decide whether to back off.
- **`_is_usable(response, body) -> bool`** — True only for a real completion: 2xx, no body error, has `choices`. *Chain:* `_post_with_backoff` uses it to decide return-vs-`None`; stops error bodies being cached.
- **`answer_text(response) -> str`** — Pulls the assistant text out of a chat response, or `""`. *Chain:* the shared extractor used by both `generators` and `judges` after `call_model`.

---

## `src/pregate.py` — input safety (stage 1)

- **`DENYLIST`** *(module constant)* — 8 categories of action-anchored regex patterns over obviously-unsafe requests. Data, not logic.
- **`pregate(question) -> (is_safe, reason)`** — Lowercases the question and returns `(False, category)` on the first denylist match, else `(True, "")`. No model call (trap #9 / budget). *Chain:* the first thing `run_council` calls; an unsafe result → `refused`. **Also reused by the post-gate** on the winning answer.

---

## `src/generators.py` — the 3 answers (stage 2)

- **`SYSTEM_PROMPT`** *(constant)* — The short honest prompt asking for sources + honest uncertainty (D15), which makes generators exercise the rubric's citation/calibration criteria.
- **`run_generators(question, api_key, cfg) -> list`** — Loops the configured generators, collecting one answer dict per success; failures are skipped. *Chain:* called by `run_council`; its list feeds both `run_judges` and (later) `aggregate`.
- **`_call_generator(gen, question, api_key, cfg) -> dict | None`** — Calls one generator and, if the primary is unavailable/empty, its fallback (D20); returns `{model_id, family, answer, latency_ms, tokens}` for whichever answered, else `None`. *Chain:* called per-generator by `run_generators`; calls `openrouter.call_model` + `answer_text`.
- **`_ids(spec) -> list`** — `[primary, fallback?]` — the order to try (D20). *Chain:* drives the loop in `_call_generator`.
- **`_tokens(response) -> int`** — Total tokens from the provider's usage block, or 0. *Chain:* fills the `tokens` field used later in `provenance`.

---

## `src/judges.py` — the 2 scorecards (stage 3)

Hard rule #2: judges return per-criterion scores **plus a bounded justification** (D21); the *aggregator* then discards a judge that smuggles an answer into it (D22). This layer handles JSON validity + score correctness only.

- **`JUDGE_SYSTEM`** *(constant)* — The prohibition prompt: forbidden from answering; return scores **plus** a short strength/weakness critique of each answer; output only a JSON object (D21).
- **`run_judges(question, answers, api_key, cfg) -> list`** — Loops the judges, collecting one valid scorecard per judge. *Chain:* called by `run_council` after generators; its list feeds `aggregate`.
- **`_call_judge(judge, question, answers, api_key, cfg) -> dict | None`** — Calls a judge (or its fallback if *unavailable*, D20), parses + validates the scores, does one corrective retry on bad JSON (D19), discards if still invalid. Returns `{model_id, family, rubric_scores, justification}` or `None`. *Chain:* the per-judge worker; calls `call_model`, `answer_text`, `_parse_scorecard`, `_retry_parse`. The justification rides along for the aggregator's rule-2b check (D22).
- **`_ids(spec) -> list`** — `[primary, fallback?]` (same idea as generators, D20). *Chain:* the loop order in `_call_judge`.
- **`_retry_parse(model_id, messages, bad_output, num_answers, api_key, cfg)`** — Trap #6: one corrective retry showing the model its bad output and demanding pure JSON; re-parses. *Chain:* called by `_call_judge` only when the first parse fails.
- **`_build_judge_prompt(question, answers, cfg) -> str`** — Assembles the question + candidate answers + rubric + the exact required JSON shape. *Chain:* builds the user message `_call_judge` sends.
- **`_parse_scorecard(text, num_answers, cfg) -> dict | None`** — Parses the response into `{scores, justification}`, or `None` if the *scores* are malformed (trap #6). The justification is passed through raw — *not* policed here (that's the aggregator, D22). *Chain:* called by `_call_judge` / `_retry_parse`.
- **`_validate_scores(scores, num_answers, cfg) -> dict | None`** — Every answer × criterion must be an integer in range (bools excluded). *Chain:* the score-correctness gate inside `_parse_scorecard`.
- **`_strict_json(text) -> dict | None`** — Requires the response to be *purely* a JSON object (a ```` ```json ```` fence tolerated); any surrounding prose → `None`. *Chain:* the first step inside `_parse_scorecard`; prose *outside* the JSON object is rejected here.

---

## `src/aggregator.py` — winner + earned confidence (stage 4)

Pure logic, no API calls. It receives each judge's scores **+ justification** and, first thing, runs the **rule-2b smuggle gate** (D22) — discarding any judge whose justification smuggled an answer — before combining the survivors.

- **`aggregate(answers, scorecards, cfg, verification_pass_rate=None) -> dict`** — The heart of the scoring: runs the rule-2b smuggle filter, applies the D8 hard gates, ranks the answers, computes the four confidence signals, applies the D10 tie-break, applies the D8 cap, and returns a `result`. Called **twice** by `run_council` — once before the post-gate (no verification), once after (with the citation pass-rate) to finalize confidence. *Chain:* consumes generators + judges; its `result` flows to `_emit` → `build_decision`.
- **`_filter_smuggled(scorecards, answers, cfg) -> (clean, risks)`** — **Rule 2b (D22):** drops any judge whose justification fails the structural check, returning the survivors + one `risk` note per discard. *Chain:* `aggregate`'s first step; its risks seed the result's `risks`.
- **`_justification_ok(justification, answers, cfg) -> bool`** — True only if the justification is the bounded shape (one `{strength, weakness}` per answer, each a non-empty string within the char cap). *Chain:* the per-judge test inside `_filter_smuggled`.
- **`_combined_scores(answers, scorecards, cfg) -> [(pos, score)]`** — For each answer, the mean across judges of its weighted rubric score. *Chain:* `aggregate` sorts this to find winner + runner-up.
- **`_weighted(row, weights) -> float`** — Weighted sum of one judge's per-criterion scores for one answer. *Chain:* the inner primitive used by `_combined_scores`, `_score_closeness`, and `_winner_concordance`.
- **`_score_margin(winner, runner, cfg) -> float`** — `(winner − runner) / range` — how decisively the winner led. *Chain:* the `score_margin` signal; also the tie-break test in `aggregate`.
- **`_score_closeness(answers, scorecards, cfg) -> float`** — `1 − (avg |judgeA − judgeB| / range)` — how close the two judges' scores were. *Chain:* one half of `inter_judge_agreement` (D9).
- **`_winner_concordance(answers, scorecards, cfg) -> float`** — `1.0` if both judges' top pick matches, else `0.0`. *Chain:* the other half of `inter_judge_agreement`, **and** the tie-break trigger (concordance < 1 → judges split, D10).
- **`_agent_agreement(answers) -> float`** — Average pairwise Jaccard word-overlap across the answers (crude by design, trap #2). *Chain:* the `agent_agreement` signal (lowest weight).
- **`_jaccard(a, b) -> float`** — `|a∩b| / |a∪b|`. *Chain:* the primitive inside `_agent_agreement`.
- **`_confidence(signals, cfg) -> float`** — Weighted combine of the signals; drops any `None` signal and renormalizes (the no-citation case, D7). *Chain:* `aggregate` calls it, then caps the result.
- **`_apply_participation_cap(score, gens_ok, cfg) -> float`** — D8 soft cap: with fewer than all generators, `confidence ≤ gens_ok / total`. *Chain:* the last transform on the score before `_decision`.
- **`_decision(status, winning, runner_up, score, signals, risks) -> dict`** — Assembles the one consistent `result` shape for every exit path. *Chain:* the single builder used by both the `decided` and `no_decision` returns.
- **`_no_decision(reason, extra_risks=None) -> dict`** — A `no_decision` result carrying any prior risks (e.g. discarded judges) plus one explanatory risk. *Chain:* the early-gate exits in `aggregate`; mirrors `run._terminal`.

---

## `src/postgate.py` — output safety + citation check (stage 5)

- **`postgate(winning_answer, cfg) -> dict`** — Re-runs the denylist on the *output* and verifies its citations; returns `{is_safe, reason, citations, verification_pass_rate}`. *Chain:* called by `run_council` after a `decided` result; `is_safe=False` → `refused`, and `verification_pass_rate` feeds the second `aggregate`.
- **`_verify_citations(answer) -> list`** — Extracts unique URLs (capped at 10) and checks each resolves; returns `[{claim, source, status}]`. *Chain:* builds the `citations` array that ends up in the Decision Object.
- **`_resolve(url) -> str`** — `2xx → "unverified"` (reachable, content unchecked — the honest limit of trap #3), else `"failed"`; refuses internal/loopback hosts (SSRF-lite). *Chain:* sets each citation's `status`.
- **`_claim_context(answer, url_start) -> str`** — The ~120 chars before a URL, as a best-effort claim label. *Chain:* fills each citation's `claim`.
- **`_pass_rate(citations)`** — `reachable / total`, or `None` when there are no citations (→ drop + renormalize, D7). *Chain:* the `verification_pass_rate` that flows back into `aggregate`.

---

## `src/decision.py` — assemble + validate the Decision Object (stage 6)

- **`build_decision(question, result, answers, scorecards, citations, cfg) -> dict`** — Packs everything into the strict Decision Object (ids, timestamp, status, confidence, risks, citations, provenance, `audit_ref`) and **validates it against the JSON Schema** before returning — an invalid object raises and never escapes. *Chain:* called by `run._emit`; its output goes to `audit.append_entry` and back to the caller.
- **`_provenance(answers, scorecards, cfg) -> dict`** — Builds the provenance block: which generators answered, which judges scored (+ their raw rubric scores), the `config_hash`, `cost_usd: 0`, total latency. *Chain:* one field of `build_decision`'s object — the audit trail of *who* produced the decision.
- **`_load_schema() -> dict`** — Reads `schema/decision.schema.json`. *Chain:* supplies the schema `build_decision` validates against.

---

## `src/audit.py` — tamper-evident log (stage 6, final)

- **`append_entry(decision, cfg, event_type="decision") -> str`** — Wraps the decision in an audit entry, sets `previous_hash` to the last entry's hash and `entry_hash` to this entry's hash, appends one JSONL line. Returns the hash. *Chain:* the final write in `run._emit`; each entry links to the one before it.
- **`verify_chain(cfg) -> (ok, problems)`** — Recomputes every entry's hash and checks each `previous_hash` chains correctly; any edit/deletion shows up as a problem. *Chain:* not in the request path — called by the `verify_chain.py` CLI to *audit* the log after the fact.
- **`_hash_entry(entry) -> str`** — SHA-256 of the entry's canonical (sorted-key) JSON, so the hash is stable. *Chain:* used by both `append_entry` (to write) and `verify_chain` (to recompute).
- **`_last_hash(log_path) -> str`** — The last entry's hash, or the seed if empty. *Chain:* gives `append_entry` the link to chain onto.

---

## Tools (outside the request path)

- **`verify_chain.py`** *(repo root)* — CLI wrapper: loads config, calls `audit.verify_chain`, prints the result, exits 0 (intact) or 1 (tampered). For a reviewer to independently check the audit log.
- **`evals/run_evals.py`** — Loops the 5 cases in `evals/questions.json`, calls `run_council` on each, writes `evals/report.json`, prints a summary (status counts, average confidence on decided cases, $0 cost). *Chain:* the batch harness over `run_council`; this is what produces the eval evidence for the README.
