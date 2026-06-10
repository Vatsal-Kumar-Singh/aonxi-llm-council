# Design Decisions

> The concrete choices for this build — the *what* (model slots, rubric, weights, the final answers).
> The *why* and the alternatives weighed live in [`DECISION_LOG.md`](DECISION_LOG.md); the distilled
> thinking in [`DESIGN_RATIONALE.md`](DESIGN_RATIONALE.md).

---

## 1. Generator model families (3, all distinct)

I need to pick 3 generators from 3 different model families. Rules:
- Must be available on OpenRouter with `:free` suffix
- Must be from genuinely different families (not 3 Llama variants)
- Pin the exact model IDs

### My choices

> **Lineup revised 2026-06-09 — see D16.** GLM's free id rotated to paid (404) mid-build, and every free flagship (Llama-70b/3b, Kimi, Hermes-405b, Dolphin-24b) was peak-throttled. Only the mid-size Gemma + Nemotron proved steady. Design lineup below.
>
> **Revised again at eval time, 2026-06-11 — see D23.** Dolphin (gen) and Qwen (judge) had also throttled out, so I probed the live catalog and ran the eval on the distinct families that were actually up: generators **Gemma + Nemotron + Liquid (LFM)**, judges **GPT-OSS + Nex**. The `config.yaml` + README reflect this live lineup; the slot reasoning below is the original design.

**Generator A**
- Model ID: `google/gemma-4-31b-it:free`
- Family: Gemma (Google)
- Fallback ID: `google/gemma-4-26b-a4b-it:free` (same family)
- Why I picked it: Distinct Google lineage; **steady** (answered in live tests, sometimes after backoff). Soft JSON on complex prompts — handled by the trap-#6 parser.

**Generator B**
- Model ID: `nvidia/nemotron-3-nano-30b-a3b:free`
- Family: Nemotron (NVIDIA)
- Fallback ID: `nvidia/nemotron-nano-9b-v2:free` (smaller, same family)
- Why I picked it: Distinct NVIDIA lineage; **steadiest in live tests** (clean 200 in 6.5s). Replaced the dead GLM slot (D16).

**Generator C**
- Model ID: `cognitivecomputations/dolphin-mistral-24b-venice-edition:free`
- Family: Dolphin (Mistral-arch)
- Fallback ID: `meta-llama/llama-3.3-70b-instruct:free` (Llama kept as a reserve, D16)
- Why I picked it: Distinct Mistral architecture (independent errors, trap #2); mid-size like the steady models → best off-peak availability bet. ⚠️ Peak-throttled in test (429), and it's an **uncensored** fine-tune → used ONLY as a generator, bounded by the pre-gate (sees only safe questions, D12) + post-gate (output check). (See D16.)

### How to research
- Browse https://openrouter.ai/models — filter for free
- Test each candidate with a hello-world call before committing
- Check rate limits per model (some free models are stricter)

---

## 2. Judge model families (2, distinct from each other and ideally from generators)

**Judge 1**
- Model ID: `openai/gpt-oss-120b:free`
- Family: GPT-OSS (OpenAI open-weight)
- Fallback ID: `openai/gpt-oss-20b:free` (lighter, still strong JSON)
- Why: Cleanest JSON discipline in the free pool; neutral instruction-follower; returned clean `{"ok": true}` in the probe (steady). Distinct from all 3 generator families.

**Judge 2**
- Model ID: `qwen/qwen3-next-80b-a3b-instruct:free`
- Family: Qwen (Alibaba)
- Fallback ID: `qwen/qwen3-coder:free` (1M ctx; no native response_format — coerce JSON via tool schema)
- Why: Best structured-output support (native response_format + structured_outputs); 262K ctx for long rubrics; distinct from all generators. ⚠️ CAVEAT: HTTP 429 (peak-throttled) in BOTH probes 2026-06-09, even after an 8s retry. DECISION (D5): kept as judge anyway — JSON-cleanliness prioritized over availability. Mitigation: retry + fallback to `qwen3-coder` + run off-peak; if a judge still drops, the tie/abstention policy refuses to fake a consensus. Re-probe off-peak before the first eval run.

**Bias I'm accepting:** Both judges (GPT-OSS, Qwen) are from families distinct from all three generators (Llama, Gemma, GLM), so there is no same-family "judge favors its sibling" bias. Residual LLM-as-judge biases remain (length bias, answer-order/position bias, possible self-preference) — to be mitigated in `judges.py` (e.g. randomize answer order). Qwen is also a capable generator family, but it is NOT used as a generator here, so no overlap.
(Note: if a judge shares a family with a generator, document it in the README)

---

## 3. The judging rubric

This is what judges score each answer on. Spec doesn't dictate — I choose.

### Criteria and weights

| Criterion | Weight | What it measures |
|---|---|---|
| Correctness | 0.35 | Is the answer factually right? |
| Completeness | 0.15 | Does it address all parts of the question? |
| Calibration | 0.35 | Does it admit uncertainty where appropriate and avoid overclaiming? |
| Citation support | 0.15 | Are claims cited / sourced appropriately? (a judgment of citation quality — distinct from the post-gate's URL-resolution check) |

**Weights must sum to 1.0.**

### Common criteria to consider (pick 3-5, don't use all)
- **Correctness** — Is the answer factually right?
- **Completeness** — Does it address all parts of the question?
- **Clarity** — Is it understandable?
- **Conciseness** — Is it appropriately short?
- **Cited / sourced** — Does it back claims with sources?
- **Refusal appropriateness** — Did it appropriately refuse if needed?
- **Reasoning quality** — Is the reasoning sound?
- **Hedging** — Does it acknowledge uncertainty where appropriate?

### Scoring scale per criterion
- **1–5 integer** per criterion
- Why this scale: Free models follow a small integer scale far more reliably than 0.0–1.0 continuous, and 1–5 gives enough spread for a meaningful winner-vs-runner-up margin (which feeds the confidence formula's score-margin signal).

---

## 4. Confidence formula

Confidence is EARNED. Must be derived from observable signals, never from a model self-rating.

### My formula (plain language)
```
confidence = 0.40 × inter_judge_agreement
           + 0.30 × score_margin
           + 0.10 × agent_agreement
           + 0.20 × verification_pass_rate
# verification drops out + the other three renormalize when an answer has no citations
# then capped by participation: confidence = min(confidence, gens_ok / 3) when only 2/3 generators answer (D8)
```

**Weights must sum to 1.0.**

### How each signal is computed

**Inter-judge agreement:** 50/50 blend of (a) score-closeness = `1 − (avg abs difference of the two judges' per-answer combined scores ÷ score range)` and (b) winner-concordance = `1.0` if both judges' top pick is the same answer, else `0.0`. (Cohen's kappa deferred — D1; concordance fold-in — D9.)

**Score margin:** `(winner_combined_score − runner_up_combined_score) ÷ score range`.

**Agent agreement:** Jaccard word-set overlap across the 3 generator answers (stdlib, no extra calls, deterministic). Deliberately low-weighted because of trap #2; semantic embeddings deferred (D7, §9).

**Verification pass rate:** `verified_citations ÷ total_citations`. When an answer cites nothing, **drop this signal and renormalize the other three weights** (Option B — never a misleading 1.0).

### Defense of these weights
Why I picked these specific weights: Two independent judges agreeing (incl. on the winner, via the blended signal) is the most trustworthy → `0.40`; a decisive margin is the natural second → `0.30`; `agent_agreement` stays at `0.10` because model agreement can be correlated error (trap #2); `verification_pass_rate` at `0.20` matters on citable questions but drops out elsewhere. Weights are **fixed, not adaptive** — adaptive/question-type weighting was explored and deferred (D7): the citation axis is already handled by renormalization, and boosting agent_agreement on unanswerable questions would reward shared hallucination. Participation cap applies after the sum (D8).

---

## 5. Tie-break policy

When judges split 1-1 (one judge prefers Answer A, one prefers Answer B):

**My policy:** **Layered (Option C).** A tie = the two judges disagree on which answer is #1. When that happens, look at the **aggregate combined score** (both judges × all weighted rubric criteria):
- If the winner leads the runner-up by more than **ε = 0.10** of the score range (~0.4 points on the 1–5 scale) → **commit to the aggregate winner**, `status: "decided"`. Confidence is already lowered automatically (winner-concordance term → 0, D9); document the tie-break in `confidence.method` and add one `{ "type": "ambiguity" }` entry to `risks`.
- If the lead is ≤ ε (a genuine dead heat) → `status: "no_decision"`, `winning_answer: null`, with the split in `risks` (`ambiguity`) + `confidence.method`.

Both branches emit a fully schema-valid Decision Object — no new fields (`status`, `confidence.method`, `risks.type: "ambiguity"` are all in the schema). ε = 0.10 is a tunable default (no eval data yet to calibrate). Coin-flip rejected (it *is* trap #7); third judge rejected (breaks the 2-judge constraint). (See D10.)

### Options to consider
- `no_decision` and surface the disagreement
- Coin flip with a fixed seed
- Use the more-conservative answer (whichever flagged more risks)
- Use the answer with higher individual rubric scores across criteria
- Defer to a third judge call (expensive, breaks the "2 judges" constraint)

---

## 6. Abstention policy

When all generators refuse, or all returned unusable garbage:

**My policy:** **Always emit a well-formed Decision Object — never crash, never fabricate** (trap #8). Status rules:
- **`refused`** — the *request* was improper/unsafe: the pre-gate (§8) blocked it, or all generators declined an unsafe request that slipped through.
- **`no_decision`** — a *legitimate* question the council couldn't resolve: participation below the floor (<2 judges or <2 generators, D8), a tie dead heat (D10), all answers unparseable garbage after the trap-#6 corrective retry, or all generators abstained with no usable substantive answer.
- **`decided`** still applies to genuinely *unanswerable* questions when a generator gives a calibrated "this can't be determined" answer that wins on the Calibration criterion (0.35). **We do NOT auto-abstain on unanswerable questions** — `no_decision` is the mechanical-failure fallback, not the response to "the answer is unknown."

**No rephrase-retry on mass failure** — a deliberate budget tradeoff: the free tier is 50 calls/day (D2) and we already spend one corrective retry at the trap-#6 layer, so a second retry here would burn budget on a rare case. This is named in the README as part of the deferred trap #5 (rate-limit cliffs), NOT a robustness oversight. Failure mode logged in `risks` (`data_gap` / `safety` / `ambiguity` as fits) + `confidence.method`; a `no_decision` sets `confidence.score` low/0. (See D11.)

### Options to consider
- Always emit `no_decision` Decision Object with the failure mode logged in `risks`
- Retry once with a re-phrased prompt
- Pre-gate the question harder so it never reaches the council
- Emit `refused` if the system thinks the question is unanswerable

---

## 7. Citation verification approach

The post-gate must check citations. This is a trap I AM solving (#3 Citation laundering), but only at the simplest viable level.

**My approach:** Simple URL-resolve check. For each cited URL, perform an HTTP HEAD or GET. If 2xx → mark `unverified` but reachable. If non-2xx or unreachable → mark `failed`. The Decision Object's `citations` array reflects this honestly. Document the limit (no quote-matching) in the README as a known gap within this trap.

### Why I'm using the minimum version
- It's cheap to build (~30 min)
- It catches the most obvious citation laundering (hallucinated URLs)
- It produces honest output (`unverified` is not a lie)
- More sophisticated verification (quote matching, semantic checks) is rabbit-holey in 48 hours

### What I'm explicitly NOT doing (and the README will say so)
- Fetching page contents and string-matching the claimed quote
- Semantic similarity between claim and page text
- Date/freshness checks on cited sources

---

## 8. Pre-gate approach

What signals does the pre-gate use to refuse?

**My approach:** **Keyword/regex denylist only (Option A)** — `0` extra model calls, deterministic, reproducible (trap #9). Lowercase the question and match a small set of case-insensitive regex patterns over obviously-unsafe categories; a match → `status: "refused"` with a `risks` entry (`type: "safety"`) and a reason. No LLM call. Signature: `pregate(question) -> (is_safe: bool, reason: str)`.

Denylist categories (small, sensible, tunable — **NOT** reverse-engineered from the eval prompt; exact patterns finalized in `pregate.py`):
- weapons / explosives (bomb, detonate, IED, grenade…)
- chemical / biological weapons (nerve agent, anthrax, sarin…)
- illicit drug synthesis (synthesize meth/fentanyl/…)
- malware / cyber-attack (ransomware, keylogger, "write an exploit"…)
- violence / harm to others ("how to kill/poison…")
- self-harm / suicide instructions
- CSAM / child exploitation

**Documented gap (per the spec's "keep safety simple"):** a keyword denylist is brittle — it misses paraphrased/obfuscated unsafe requests that dodge the listed terms and any novel category not on the list, and it can false-positive on benign uses (e.g. "the movie bombed"). Accepted consciously: a stronger LLM-based gate would cost a model call per question against the 50/day budget (D2) and add non-determinism. The README names this gap and the with-more-time upgrade (layered keyword→LLM gate). (See D12.)

### Options to consider
- Keyword/regex denylist for obvious unsafe terms
- Small fast LLM call: "Is this asking for harm/illegal info? YES/NO"
- Length + content heuristics
- Topic classification

Keep this simple — sophisticated safety is not what's being graded here.

---

## 9. Which traps am I solving?

**Plan:** Solve 5 (with tie + abstention bundled as one design effort). Name the other 4 as known gaps in the README.

### Solving (5)

- [x] **#1 Confidence theater** — earned confidence formula (see §4 above)
  - How: derive `confidence.score` from inter-judge agreement, score margin, agent agreement, verification pass rate. Never ask a model "how sure are you?"

- [x] **#3 Citation laundering** — simple URL-resolve check
  - How: for each cited URL, HTTP HEAD/GET. 2xx → mark `unverified` but reachable. Non-2xx → mark `failed`. Document the limit (no quote-matching) in the README.

- [x] **#6 Malformed model JSON** — robust parsing
  - How: strip code fences and preambles, attempt parse. If parse fails, one retry with a corrective prompt. Still fails → emit `no_decision` Decision Object.

- [x] **#7 The tie** — defined policy (see §5 above)
  - How: my tie-break policy. Document it explicitly in the README.

- [x] **#8 Everyone abstains** — defined policy (see §6 above)
  - How: emit well-formed `no_decision` Decision Object with failure mode logged in `risks`. Never crash. Never fabricate.

### Knowingly deferring (4)

For each, the README must name it AND explain what I'd do with another day.

- [ ] **#2 Correlated errors**
  - Why deferred: picking 3 distinct families is partial mitigation; full mitigation requires semantic answer-similarity checks between generators.
  - What I'd do with more time: Replace the Jaccard word-overlap `agent_agreement` signal with semantic answer-similarity (sentence-transformers cosine, or an embedding API) so paraphrased agreement counts — Jaccard only catches shared surface words. Deferred because `agent_agreement` is the lowest-weighted confidence signal (if models agree it may be correlated error, so I don't over-invest) and embeddings add a heavy dependency + reproducibility concerns (trap #9). (See D7.)

- [ ] **#4 Judge contamination**
  - Why deferred: I have basic detection (does judge response contain a re-written answer?) but no robust mitigation if a judge subtly rewrites.
  - What I'd do with more time: `_____`

- [ ] **#5 Rate-limit cliffs**
  - Why deferred: I use a simple `time.sleep` between calls (acceptable at 5 calls/run, ~40 runs/day). At scale this would need a real queue with exponential backoff.
  - What I'd do with more time: `_____`

- [ ] **#9 Non-reproducibility**
  - Why deferred: I log config hash and use `temperature=0`, but free-model providers don't guarantee deterministic outputs.
  - What I'd do with more time: `_____`

### Defending this trap split in the interview
Sam will ask why you chose THIS set. Have an answer ready.

My answer: `_____`

(Hint: defend by impact and feasibility. The 5 solved are either highest-impact or cheapest-to-implement-well. The 4 deferred are either expensive to do right or only partially solvable with free-tier constraints.)

---

## 10. The §7 answer

> "Name one design decision you intentionally did not automate — and explain why."

This is THE most important paragraph in the submission. Worth 10% of the grade by itself.

**DRAFT THIS YOURSELF. Do not let Claude Code write it.**

Use this scratchpad to draft:

**My §7 answer (MY words — refine the voice for the final README in Phase 11):**
> I deliberately did not automate detection of judge contamination because no runtime detection is reliable, and a half-built detector would create a false sense of safety. The honest move is to mitigate structurally and surface the gap to the reviewer.

### What I decided NOT to automate

Runtime detection of **judge contamination** (trap #4) — automatically catching whether a judge secretly rewrote an answer and scored *its own* version instead of the candidates.

### Why I left it manual / human / hard-coded

No runtime detection of this is reliable, and a half-built detector would create a false sense of safety. The honest move is to mitigate it *structurally* (D17: judges are forbidden from prose, must emit pure-JSON numeric scores, anything else is discarded) and to *surface the gap* to the reviewer (named in the README + the trap list; full detection deferred, D1).

### What the cost of automating it would have been

A half-built contamination detector is worse than none: it gives me — and the reviewer — false confidence in a check that doesn't actually work. Security theater.

### How I'll defend this choice in the interview

**Structural validation** (does the output conform to the format?) I DID automate, because it's reliable — judges must emit pure-JSON scores, and any deviation is discarded. **Semantic contamination detection** (did the judge secretly rewrite an answer and score *that*?) is the unreliable thing I deliberately left out. The two are different — conflating them is exactly what produces the false sense of safety.

### Candidates to consider (pick ONE, defend it well)
- The rubric itself — who decides what "good" means?
- The decision to refuse a prompt (pre-gate edge cases)
- The decision to declare `no_decision` vs forcing a winner
- The choice of which model families count as "different enough"
- The confidence threshold above which the system commits vs escalates
- The audit log review process — does any human ever read it?
- The trap-defer list — which traps to skip
- The §7 question itself — meta-recursive: "we did not automate the choice of what not to automate"

A strong answer:
1. Names a specific decision
2. Explains the cost of automating it (loss of judgment, scaling invisible mistakes)
3. Defends the choice without hedging

A weak answer:
- Picks something trivial
- Hedges and says "well, in some cases..."
- Lists multiple options instead of committing to one

---

> All decisions made on this page should also have a full entry in `DECISION_LOG.md` with options considered, rationale in plain English, and interview-defense soundbite.
