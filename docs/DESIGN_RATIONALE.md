# Design Rationale — the thinking behind the council

This is the *why*, distilled for a reviewer. It covers the judgement calls, the alternatives
I weighed, and — importantly — the things I **tried and deliberately dropped**. The full,
blow-by-blow trail (options, expected vs actual outcomes, interview-defence notes) is in
[`DECISION_LOG.md`](DECISION_LOG.md); each section below points to the relevant `D#` entries.

My north star throughout: **the hard part is not lying.** Most of these decisions are about
refusing to manufacture confidence, consensus, or verification I didn't earn.

---

## 1. Scope — solve 5 traps well, defer 4 honestly (D1)

I chose to solve the 5 traps that are either *highest-impact* or *cheapest to do well* —
confidence theatre (#1, banned to skip), citation laundering (#3), malformed JSON (#6), the
tie (#7), and everyone-abstains (#8) — and to **defer the 4 that need real infrastructure**
(#2 correlated errors, #4 judge contamination, #5 rate-limit cliffs, #9 non-reproducibility),
naming each gap honestly. *"Small and clean beats sprawling and half-wired"* — so I didn't
chase a shallow attempt at all nine.

## 2. Budget & rate limits — stay genuinely $0 (D2, D4, D13)

The free tier is ~50 calls/day. I chose **not** to buy the $10 credit that lifts the cap, and
instead absorb it with a **response cache** (re-runs are free) + small eval batches. Calls are
**sequential** (no concurrency to reason about — clarity over throughput at 5 calls/question),
paced at ≤15 req/min, with **exponential backoff** on `429`. That's the *basic* version of the
rate-limit trap (#5); a full distributed queue is the deferred part, named as such.

## 3. The model line-up — and the availability saga (D3, D5, D16)

The spec's example families (Llama / DeepSeek / Qwen-or-Mistral) turned out to be **half-dead**:
a live-catalog survey showed DeepSeek and Mistral have **no** free models anymore. Worse, my
first GLM pick **rotated from free to paid mid-build** (a 404), and when I hunted a replacement
I found **every large free flagship throttled** (Llama-70B, Kimi, Hermes-405B, even Dolphin-24B
at peak) — only the mid-size Gemma and Nemotron were steady.

So the final generators are **Gemma + Nemotron + Dolphin** (Llama-70B kept as an active
fallback, D20), and judges are **GPT-OSS + Qwen**. Two honest consequences I built around:
- The council **degrades gracefully** to 2/3 generators (soft cap) rather than pretending.
- Dolphin is an *uncensored* fine-tune, used **only as a generator**, bounded by the pre-gate
  (it only ever sees safe questions) and the post-gate. It's never a judge.

This whole episode is, ironically, the best demonstration of trap #2/#5/#8 awareness in the
project: families die, families throttle, and **nothing crashes**.

*Update (D23, eval day):* by the time I ran the live eval, **Dolphin and Qwen had throttled out too**.
So I probed the live catalog, found the distinct families that were actually responding, and rebuilt
the council on the fly — **Gemma + Nemotron + Liquid** (generators), **GPT-OSS + Nex** (judges). The
fact that the lineup is *swappable from the live catalog* is the whole point, not a workaround.

## 4. The rubric — why Calibration sits at the top (D6)

Four criteria, 1–5 integer: **Correctness 0.35 / Completeness 0.15 / Calibration 0.35 /
Citation 0.15**. I weighed a simple correctness-centric set, but deliberately put **Calibration
co-equal with Correctness**, because in an honesty-graded council *being right* and *being
honestly uncertain* are the same priority — that's the structural defence against a
confident-but-wrong answer beating a hedged-but-right one. I dropped "Clarity" (rewards polish
over substance) and "Reasoning" (Correctness absorbs it) to keep the judges' job lean.

## 5. Confidence — earned, and engineered against its own failure modes (D7, D9)

Confidence is a weighted blend of four observable signals (never a model's self-rating). Two
choices show the most judgement:
- **`agent_agreement` is weighted *lowest* (0.10) on purpose.** Three models agreeing is *not*
  strong evidence — it can be correlated error (trap #2). So I used a crude, cheap **Jaccard**
  overlap and refused to over-trust it. (Building a fancy embedding version of the signal I
  trust *least* would be poor ROI.)
- **Winner-concordance is *folded into* `inter_judge_agreement`, not added as a 5th signal.**
  A 5th weighted signal would double-count "do the judges agree" and drift from the spec's four
  signals; folding it in keeps the formula clean and makes a judge-split halve that signal
  automatically.

## 6. Participation — a *trigger*, not a weighted signal (D8)

When the council is half-empty (throttled models), I don't average that into confidence —
a weighted term is *compensable* (strong agreement among two survivors could still report high
confidence). Instead: **hard-gate** the judges (fewer than 2 → `no_decision`, because you need 2
to measure agreement) and **soft-cap** the generators (`confidence ≤ gens_ok / 3`). A
non-compensable cap enforces the honest invariant: *you cannot be highly confident on a
half-empty council.*

## 7. Tie-break & abstention — never fake a winner, never over-abstain (D10, D11)

A judge split already collapses confidence, so the tie-break is layered: commit to the
aggregate winner only if it *clearly* leads (margin > ε = 0.10), else `no_decision`. And I was
careful **not to over-abstain**: a genuinely unanswerable question can still be `decided` if a
model honestly says *"this can't be known"* and Calibration rewards it. I also chose **not** to
add a rephrase-retry on mass failure — that's a deliberate 50/day-budget tradeoff (part of the
deferred trap #5), not a robustness oversight.

## 8. Judges judge, never generate — Rule #2, fully implemented (D17→D21, D18→D22)

Hard rule #2 says a judge returns *"scores plus a justification,"* and *"the aggregator must
detect and discard"* a smuggled answer. My first pass (D17/D18) **deviated**: I dropped the
justification (no prose channel = nothing to smuggle) and detected at the judge layer. It was
arguably *safer* than the spec — but it broke a **hard rule**, so I brought it back into line:

- Judges now return scores **plus a bounded justification** — one short `strength` and `weakness`
  per answer, each capped at ~140 chars (D21). The cap is the trick: a real answer physically
  can't fit, so smuggling is blocked **structurally**, not by a flaky content-detector. Framing it
  as a strength/weakness *critique of the answer* also nudges the judge to critique, not answer.
- The **aggregator** does the literal rule-2b **detect-and-discard** (D22): any judge whose
  justification breaks the bounded shape or exceeds the cap is dropped and recorded as a risk.

This keeps the §7 line intact and *sharper*: I automate the **structural** smuggle-check (reliable),
and still don't automate **semantic** contamination detection — a judge subtly rewriting an answer
and scoring its own version — because *that* is the unreliable thing. I also considered **pairwise
comparison** (genuinely better judging) and dropped it — it would overturn the rubric, confidence
formula, tie-break, and schema; a "with more time" item.

## 9. Malformed JSON — one corrective retry (D19)

Free models love wrapping JSON in prose, which my strict parser rejects (trap #4 safety). So
trap #6 is the safety net: on a parse failure, **one** corrective retry that shows the model its
bad output and demands pure JSON; still bad → discard. Judges only (generators return prose, not
JSON). I rejected both "no retry" (loses judges to mere formatting) and "multiple retries / a
repair library" (over-built, more budget).

## 10. Things I tried and dropped (the honest part)

Good engineering is as much about what you *don't* ship:
- **Adaptive confidence weights by question type** — explored, then cut: the citation axis was
  already handled by the no-citation renormalization, and boosting `agent_agreement` on
  unanswerable questions would *reward shared hallucination*. (Kept as a "with more time" idea.)
- **Pearson correlation for inter-judge agreement** — the textbook stat, but a poor fit at
  *n = 3* answers (wildly unstable) and *undefined* when a judge gives flat scores. Used a
  bounded distance measure instead.
- **A phrase-blocklist for smuggled answers** — turned out to be **dead code** under strict
  pure-JSON validation (a pure-JSON response has no prose to blocklist), so I didn't add it.

---

## The decision I did **not** automate (§7)

The single most important judgement is in the README's §7 section: I deliberately did not build
runtime detection of judge contamination, because no such detection is reliable and a half-built
one creates a false sense of safety — so I mitigate it *structurally* and *surface the gap*. The
distinction that makes it defensible: I automated **structural validation** (reliable) and left
out **semantic contamination detection** (unreliable). Conflating those is exactly the trap.

---

*For the complete trail — every option weighed, every numeric value justified, every
"how I'd defend this" note — see [`DECISION_LOG.md`](DECISION_LOG.md) (D1–D20).*
