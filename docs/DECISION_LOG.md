# Decision Log

An append-only record of every meaningful choice in this build. For each one: the decision,
why, the main alternative I rejected, my actual words, what I'd improve with more time, and a
one-line answer for the interview. It's a memory aid for me and the place a reviewer can see
that each choice was deliberate, not a guess.

> Claude Code adds an entry (in my actual words, not a cleaned-up paraphrase) whenever we make
> a choice that changes what the system does; I review it after. Style choices — naming,
> formatting, file layout — don't get entries.

**Entry format**

```
### D[N] — short title
- Decided:       the choice, one sentence
- Why:           the real reasoning, plain
- Instead of:    the main alternative(s) I rejected, and why not
- My words:      a verbatim quote of what I said
- With more time: what I'd improve (feeds the README)
- Defending it:  one crisp sentence for the interview
```

---

## Decisions

### D1 — Solve 5 traps well, defer 4 honestly
- **Decided:** Solve traps #1 (confidence theatre), #3 (citation laundering), #6 (malformed JSON), #7 (ties), #8 (everyone abstains). Defer #2 (correlated errors), #4 (judge contamination), #5 (rate-limit cliffs), #9 (non-reproducibility).
- **Why:** The 5 I solved are either the most important (#1 is banned to skip — ignoring it is an automatic fail) or cheap to do well (ties and abstention are just policy; JSON parsing and a URL check are quick). The 4 I deferred need real infrastructure I can't build in 48 hours. Naming a gap honestly beats half-solving it.
- **Instead of:** Attempting all 9 (shallow — the "sprawling and half-wired" failure mode the spec warns about), or just 4 (would leave citations, a high-impact trap, on the table).
- **With more time:** Embedding-based answer similarity (#2), a real backoff queue (#5), quote-matching for citations (#3).
- **Defending it:** "The spec grades trap *awareness*, not solving all 9. I solved the 5 that are banned-to-skip or cheap-to-do-well, and named the 4 I deferred with what I'd do next."

---

### D2 — Stay genuinely $0; absorb the cap with caching + small batches
- **Decided:** Don't buy the $10 credit. Stay at a literal $0 and live within the free tier's ~50 calls/day by caching responses (re-runs cost nothing) and running evals in small batches.
- **Why:** Keeping inference at $0 means there's nothing to defend against the spec's "$0 — free models only." A simple cache plus small batches is enough to stay under the cap without building the heavy rate-limit machinery I already chose to defer (#5). (The $10 deposit would lift the cap to 1,000/day and still cost $0 per call — but it's a deviation from "$0".)
- **Instead of:** Rationing calls all weekend (slow, 429s mid-debug), or buying the credit (not literally $0).
- **My words:** "Hybrid of A and C — tiny eval batches and caching that can be easily set up."
- **With more time:** A content-addressed cache keyed on a hash of the inputs; record cache-hit vs live-call counts in the report.
- **Defending it:** "Inference ran at a literal $0. I absorbed the daily cap with a local cache and small batches — deliberately not the full backoff queue, which is the rate-limit trap I deferred."

---

### D3 — Council line-up: judges = GPT-OSS + Qwen, generators = the other three
- **Decided:** Judges = GPT-OSS + Qwen (the two cleanest at JSON). Generators = the three prose-strong families. All five are distinct families, and the judges are distinct from the generators they score. (Generators were later revised — see D16.)
- **Why:** A judge's whole job is to return strict JSON scores I parse, so the two best structured-output models should judge. Generators mostly write prose, so their messier JSON matters less.
- **How I found the model info (logged at my request):** Not from memory — from a 7-agent research run that fetched the *live* OpenRouter catalog (ground truth for what's free right now), read the docs, and ran 2026 web searches. The "who's cleanest at JSON" ratings were research priors; I then probed all 5 myself before committing.
- **Instead of:** GPT-OSS + Gemma (Gemma's soft JSON on the judge side is the worst place for it) or Qwen + Llama (would burn the cleanest model, GPT-OSS, on generation).
- **My words:** "GPT-OSS & Qwen for judges and the other 3 for generators."
- **Probe result:** All 5 confirmed live + free; Llama-70B and Qwen were peak-throttled (429) at the time — a real upstream throttle, separate from our account's daily cap.
- **Defending it:** "DeepSeek and Mistral aren't free anymore, so it's 5 families for 5 slots. I put the two cleanest-JSON models where strict JSON gets parsed (judging), and validated reachability myself before committing."

---

### D4 — First rate-limit plan: 3.5s spacing + retry once (superseded by D13)
- **Decided:** Initially: space calls ~3.5s apart and retry once on a 429. **This was the early plan; D13 replaced it with a req/min limiter + exponential backoff.**
- **Why:** 20 free req/min = one every 3s, so 3.5s stays under the cap, and a short retry handles momentary blips.
- **What changed my mind:** A probe showed a single 8s retry does *not* clear a sustained upstream throttle — so I moved to escalating backoff in D13.
- **Defending it:** "My first pass was simple pacing + one retry; when I confirmed a single retry can't clear a real throttle, I upgraded it (D13)."

---

### D5 — Keep Qwen as a judge despite its throttle: clean JSON over availability
- **Decided:** Keep Qwen as a judge even though it's throttle-prone — prioritize clean JSON over availability. Mitigate the throttle with retry + a fallback id + off-peak runs.
- **Why:** A judge must return strict JSON I parse into scores. A model that's occasionally unavailable (handled by retry/fallback) beats one that returns messy JSON on *every* call.
- **Instead of:** Swapping in GLM as the steadiest judge — but GLM's JSON is soft on complex prompts, leaning on the repair path exactly where it hurts.
- **My words:** "JSON-cleanliness takes priority."
- **Defending it:** "I kept Qwen because judging is parse-critical and it has the cleanest JSON; availability is the cheaper problem, and if a judge still drops, my abstention policy refuses to fake consensus."

---

### D6 — Rubric: Correctness 0.35 / Completeness 0.15 / Calibration 0.35 / Citation 0.15, scored 1–5
- **Decided:** Four criteria, each scored 1–5 (integer): Correctness 0.35, Completeness 0.15, Calibration 0.35, Citation support 0.15. Citation is scored here *and* checked by the post-gate — the redundancy is on purpose.
- **Why:** Correctness and Calibration are tied at the top because, in an honesty-graded council, being right and being honestly uncertain are equally important — that stops a confident-but-wrong answer beating a hedged-but-right one. The redundancy: the rubric scores whether it *cited well* (a judgment); the post-gate checks whether the links *actually resolve* (a fact) — different failures. Scale is 1–5 because free models follow a small integer scale far more reliably than 0.0–1.0 decimals.
- **Instead of:** Adding Clarity (rewards polish over substance) or Reasoning (Correctness already absorbs it) — both dropped to keep the judges' job lean.
- **My words:** "correctness, completeness, calibration and citation support... keep the redundancy, it is necessary," then the reweight "(0.35,0.15,0.35,0.15)."
- **With more time:** Give judges an anchored guide (what a 1 vs a 5 looks like per criterion) to cut variance, especially on Calibration.
- **Defending it:** "Correctness and Calibration are co-weighted at the top — being right and being honestly uncertain are co-equal in an honesty-graded system. Citation is in both the rubric and the post-gate on purpose: one scores quality, the other checks the links resolve."

---

### D7 — Confidence formula: 4 signals, weights inter_judge 0.40 / margin 0.30 / agent 0.10 / verification 0.20
- **Decided:** Confidence = `0.40·inter_judge_agreement + 0.30·score_margin + 0.10·agent_agreement + 0.20·verification_pass_rate`. `inter_judge_agreement` is a 50/50 blend of score-closeness and winner-concordance (D9); `agent_agreement` is Jaccard word-overlap; when an answer cites nothing, drop verification and renormalize the other three.
- **Why each weight:** Two independent judges agreeing (on the scores *and* the winner) is the most trustworthy signal → top weight. A decisive margin is next. `agent_agreement` is weighted *lowest* on purpose — three models agreeing can be correlated error (#2), so I used cheap Jaccard and refuse to over-trust it. Verification only counts when sources are actually claimed.
- **Jaccard over embeddings:** Building a heavy embedding dependency for the signal I trust *least* is poor ROI; Jaccard's crudeness is fine for a low weight, and it keeps runs reproducible (#9).
- **Tried and dropped — adaptive weights by question type:** The citable case was already handled by the no-citation renormalization, and leaning on agreement for *unanswerable* questions would reward shared hallucination (#2). So I kept the weights fixed.
- **Tried and rejected — Pearson correlation for judge agreement:** Unstable at n=3 answers, undefined when a judge gives flat scores, and it hides absolute disagreement. (It *would* fit at the eval layer across all questions, where n is large.)
- **My words:** "Let's go with Jaccard... embeddings should have been added if I had more time/resources," and "keep it fixed and use W1."
- **With more time:** Semantic answer-similarity instead of Jaccard; adaptive weights with a question classifier; Pearson at the eval layer as a judge-reliability meta-check.
- **Defending it:** "`agent_agreement` is my lowest-weighted signal because correlated models can fake agreement. So I used cheap Jaccard, not a heavy embedding dependency, on the signal I trust least — and named the gap."

---

### D8 — Participation: control-flow triggers, not a 5th weighted signal
- **Decided:** Handle a half-empty council with triggers, not a weighted term. **Hard judge gate:** fewer than 2 valid judges → `no_decision`. **Hard generator floor:** fewer than 2 usable answers → `no_decision`. **Soft generator cap:** with 2 of 3 generators, `confidence ≤ 2/3`.
- **Why a trigger, not a signal:** A weighted signal is *compensable* — strong judge agreement could mask a half-empty council. A trigger is *non-compensable*: it enforces "if half the council didn't show up, you can't be highly confident." It also keeps the formula at the spec's four named signals.
- **Why hard for judges, soft for generators:** Judges are the scoring mechanism (you need 2 to measure agreement) → hard. Generators are redundant (2 of 3 is still a council) → soft, down to a floor of 2, where `score_margin` and `agent_agreement` stop being defined.
- **My words:** "Let's go with trigger... hard gate for judge count and soft cap for generator count."
- **Defending it:** "Partial failure is a gate/cap, not a weighted term, because a weighted term is compensable — two survivors agreeing shouldn't yield high confidence on a half-empty council."

---

### D9 — Winner-concordance: folded into inter_judge_agreement, not a 5th signal
- **Decided:** Add "do both judges pick the same winner?" but fold it into `inter_judge_agreement` (50% score-closeness + 50% winner-concordance) rather than adding a 5th signal.
- **Why:** Adding it as its own signal would double-count judge agreement and drift from the spec's four. Folding it in means a judge split automatically *halves* the signal → confidence drops on a tie, with no schema change.
- **My words:** "b) fold it."
- **With more time:** With more than 2 judges, make concordance fractional (share agreeing) instead of binary.
- **Defending it:** "Winner-concordance is the most decision-relevant agreement measure, but as its own signal it double-counts agreement. Folding it 50/50 into `inter_judge_agreement` gives the tie-sensitivity without the redundancy."

---

### D10 — Tie-break: layered (aggregate winner if it clearly leads, else no_decision)
- **Decided:** When the two judges pick different winners, take the aggregate-score winner *only if* it leads the runner-up by more than ε = 0.10 of the score range; otherwise `no_decision`. Surface the split with an `ambiguity` risk + the already-lowered confidence — no new schema fields.
- **Why:** A judge split already collapses confidence (the concordance term → 0), so I don't need a coin flip. Commit when the aggregate clearly separates the answers; abstain only on a true dead heat.
- **Instead of:** Always-abstain (over-abstains when the aggregate still separates), always-take-the-winner (commits even on a dead heat), or a coin flip (that *is* trap #7 — an undefendable winner).
- **My words:** "C, just make sure to follow the JSON."
- **Defending it:** "A split already tanks confidence, so I commit to the aggregate winner only if it clearly leads, and emit a clean `no_decision` on a dead heat — all in schema-valid fields, no coin flip."

---

### D11 — Abstention: refused vs no_decision; never crash/fabricate; no budget-burning retry
- **Decided:** `refused` = an unsafe/improper request (caught by the pre-gate, or all generators decline). `no_decision` = a fair question the council couldn't resolve (too few judges/generators, a tie dead-heat, or everything malformed after the retry). Always a well-formed Decision Object — never a crash or a fabrication (#8). **Don't over-abstain:** an unanswerable question can still be `decided` if a model honestly says "this can't be known" and Calibration rewards it. **No rephrase-retry** on mass failure — a deliberate 50/day budget tradeoff (part of deferred #5).
- **My words:** "the split is ok with me; do not retry but note this in the readme and log that this is simply due to the 50/day limit; make sure not to over abstain."
- **With more time:** With a bigger budget, one rephrase-retry on total generator failure before abstaining.
- **Defending it:** "Every decline is a valid Decision Object. I split `refused` from `no_decision`, don't over-abstain (Calibration can still win an 'unknowable' answer), and skip a mass-failure retry purely to protect the budget — named in the README."

---

### D12 — Pre-gate: a keyword/regex denylist only, with the gap named
- **Decided:** Input safety = a keyword/regex denylist over the obviously-unsafe categories (later expanded to 8). Zero model calls, deterministic. A match → `refused` + a `safety` risk.
- **Why:** Free, deterministic, and budget-aligned. Safety isn't the graded focus, and a model-based gate would cost a call per question and add a JSON-parse failure mode.
- **The gap (named on purpose):** A keyword list misses paraphrased/novel requests and can false-positive on benign uses. A stronger gate costs budget + determinism.
- **My words:** "A, but document the gap."
- **With more time:** A layered keyword→LLM gate; an embeddings classifier for paraphrase-robust detection.
- **Defending it:** "Safety isn't the graded focus and I'm on a 50/day budget, so the pre-gate is a deterministic denylist — zero calls. It catches the obvious categories; I named the brittleness honestly rather than pretend a keyword list is robust."

---

### D13 — Concurrency + rate limits: sequential calls, ≤15 req/min, exponential backoff (refines D4)
- **Decided:** All calls are sequential (no concurrency). A limiter keeps ≤15 req/min (a 4s minimum gap — 25% under the 20/min cap). On a 429, back off 2→4→8s (max 3 retries), then mark the call failed (which feeds the D8 gate). All values live in `config.yaml`.
- **Why sequential:** Simpler and clearer (code clarity is part of the grade) — no concurrency to reason about, and sequential *naturally* enforces the rate limit. We don't need throughput at 5 calls/question.
- **Why exponential backoff:** A probe showed a single retry doesn't clear a sustained throttle; doubling gives a stubborn route a few escalating chances before degrading cleanly. Still deterministic (no jitter — friendly to #9).
- **My words:** "All API calls are sequential (not concurrent)... enforces ≤X req/min. Exponential backoff handles 429s. choose X as per you."
- **Note:** This is *more* than the "basic sleep" D1 imagined deferring; the full version (distributed queue, multi-key rotation) is still out of scope.
- **Defending it:** "Sequential 4s-spaced calls keep me under the free cap, and 2/4/8s backoff rides out transient 429s before degrading to a failed call my participation gate handles. No concurrency to reason about — clarity over throughput I don't need."

---

### D14 — openrouter.py: the simplest code (fixed sleep + scan-the-file cache)
- **Decided:** Two "simplest code" choices: a fixed 4s sleep before each *uncached* call (stateless), and a cache that scans the JSONL file line-by-line (no in-memory dict, no module global).
- **Why:** Both are the simplest version that's obviously correct. At 5 calls/question with a cache of tens of entries, the "efficient" alternatives (a timestamp pacer, an in-memory dict) save nothing you'd notice and add state to maintain.
- **My words:** "Choice 1, option A. Choice 2 whichever one has the least and simplest code."
- **Defending it:** "Both are the simplest obviously-correct version — a fixed pause and a file-scan lookup. I'd rather have code I can explain in one sentence than optimize something invisible at this scale."

---

### D15 — generators.py: honest system prompt + skip-on-failure (skip later reversed by D20)
- **Decided:** (a) A short, honest system prompt asking for sources and honest uncertainty. (b) On failure, skip the generator and let the participation gate handle 2/3. **The skip half was reversed by D20, which adds the fallback.**
- **Why:** The prompt elicits the citation + calibration behaviors the rubric and verifier measure (not gaming — without it the citation machinery never fires). Skip was the simplest failure handling at the time.
- **My words:** "1 - B 2 - A."
- **Defending it:** "The prompt just elicits the behaviors my rubric measures. On failure I originally skipped — but I later wired up the fallback instead (D20), since the config already listed fallback ids."

---

### D16 — Generator line-up revised: Gemma + Nemotron + Dolphin (GLM died, flagships throttled)
- **Decided:** Final generators = Gemma-4-31b (Google) + Nemotron-nano-30b (NVIDIA) + Dolphin-Mistral-24b (Mistral-arch) — three distinct families. Llama-3.3-70b kept as Dolphin's fallback (documented here, wired up in D20). Judges unchanged.
- **The saga:** GLM's free model rotated to *paid* mid-build (a 404). Hunting a replacement, I live-tested the free pool — every large/flagship route was throttled (Llama-70b, Llama-3b, Kimi, Hermes-405b, even Dolphin at peak); only mid-size Gemma and Nemotron were steady. There's no reliably-steady *strong* third family in the free pool.
- **Why Dolphin for slot 3:** Mid-size (like the steady Gemma/Nemotron) → best odds of being up off-peak, and a distinct Mistral architecture (independent errors, #2).
- **Uncensored guardrail:** Dolphin is an uncensored fine-tune, so it's a generator *only* — the pre-gate (D12) filters unsafe questions before any generator runs, so Dolphin only ever sees safe inputs, and the post-gate checks the winning answer. Never a judge.
- **My words:** "Add dolphine to the council as the 3rd slot and keep llama (mid sized one) as a fallback."
- **With more time:** A paid endpoint for the throttle-prone slot; re-survey the catalog at runtime and auto-pick the steadiest distinct family.
- **Defending it:** "GLM died mid-build and every free flagship was throttled, so I tested the pool, kept the two steady mid-size families, and took a distinct mid-size third (Dolphin) as the best availability bet. It's uncensored, so it's a generator only, behind the pre- and post-gates. The council degrades to 2/3 when throttled."

---

### D17 — Judge hardening (trap #4): strict JSON-only scores; pairwise dropped
> **Superseded by D21 + D22** — to comply with hard rule #2 I later restored a *bounded* justification and moved smuggle-detection to the aggregator. Kept here for the original reasoning.
- **Decided:** Harden the judges against contamination — (1) JSON-only scores with *no* justification field (no prose field to hide an answer in); (2) a system-prompt prohibition on answering; (3) strict pure-JSON validation (any prose around the object → discard). Dropped pairwise comparison (kept as a with-more-time idea). Didn't add a phrase-blocklist — it'd be dead code under pure-JSON.
- **The tradeoff (named):** Strict pure-JSON is the *safest* trap-#4 stance but rejects more responses (free models add prose) → more `no_decision`s. Accepted on purpose.
- **Why pairwise dropped:** It would overturn the rubric, the confidence formula, the tie-break, and the schema — too big a re-architecture for the time box.
- **My words:** "Strict JSON-only output with no free-text reasoning. Don't ask for justifications... No prose means no place to smuggle an answer... drop pairwise, but keep strict pure JSON."
- **With more time:** Pairwise judging (more reliable than absolute scoring); semantic detection of subtle rewrites.
- **Defending it:** "I forbid the judge from answering, drop every prose field so it can only emit numbers, and require pure JSON — any prose is rejected, so there's no channel to smuggle an answer. I took the strict, higher-rejection stance on purpose and named the tradeoff."

---

### D18 — Detection lives at the judge layer, not the aggregator
> **Superseded by D22** — smuggle-detection now lives at the aggregator (the literal rule 2b). Kept here for the original reasoning.
- **Decided:** Detect + discard a smuggled judge answer (trap #4) at the **judge layer** (`judges.py` returns `None` for any non-clean scorecard), not at the aggregator — and document the difference from the spec, which says "the aggregator must detect and discard."
- **Why:** Detecting a smuggle needs the judge's *raw response* (the text). That only exists at the judge/parse layer; by the time the aggregator runs, it has only the parsed *numbers*. So the aggregator literally can't detect it without piping raw responses in and re-parsing. Strict JSON at the judge layer rejects prose at the source, so the aggregator only ever gets clean, trusted scores — earlier and cheaper.
- **How I read the spec:** "the aggregator must detect and discard" → "the *system* must discard before the smuggle corrupts the decision," which the judge layer does.
- **My words:** "Keep detect+discard in the judge layer — it's better on functionality and performance."
- **Defending it:** "The smuggle is in the judge's raw response, which only the judge layer has — the aggregator sees only numbers. So I discard at the source; same outcome, earlier and cheaper. I documented the wording difference honestly."

---

### D19 — Trap #6 (malformed JSON): one corrective retry on judge scorecards
- **Decided:** When a judge's response fails strict parsing, send *one* corrective retry (show it the bad output, demand pure JSON), then re-parse; still invalid → discard. Judges only (generators return prose, not JSON, so there's nothing to repair).
- **Cost:** +1 call per malformed judge response (≤2 extra/question worst case). Accepted — salvaging a judge avoids a `no_decision`.
- **Instead of:** No retry (loses judges to mere formatting), or multiple retries / a JSON-repair library (over-built, more budget).
- **My words:** "Keep trap #6 for Phase 10" — now implemented.
- **Defending it:** "My strict parser rejects prose-wrapped JSON (trap #4 safety), so trap #6 is the safety net: one corrective retry, then discard. Judges only."

---

### D20 — Auto-fallback when a model is unavailable (reverses D15's skip)
- **Decided:** When a primary model is unavailable, try its configured fallback id before giving up. Generators fall back on a failed/empty call; judges fall back only when the primary is *unavailable* (a malformed-but-present response is handled by the D19 retry, then discarded — no fallback on bad format). This **reverses D15's "skip, no fallback."**
- **Why I changed my mind:** The config already listed fallback ids, but nothing used them — dead config. A primary rotating to paid/404 (exactly what happened to GLM) would needlessly drop the slot. The fallback handles that real failure and makes the config honest. It's ~6 lines, and the participation gate still catches the case where both fail.
- **Cost:** +1 call per failed primary. For a throttle, a same-provider fallback often throttles too (a wasted call); for a rotation/404, a different fallback id saves the slot.
- **My words:** "A, reverse D15."
- **With more time:** Pick the fallback by live availability instead of a fixed id.
- **Defending it:** "My config listed fallbacks but nothing used them. A primary going 404 (which happened to GLM) shouldn't drop the slot, so I try the fallback first — the availability safety net, with the participation gate still handling a total failure."

---

### D21 — Restore the judge justification (bounded + structured) — reverses D17
- **Decided:** Judges return scores **plus** a short justification — one `strength` and one `weakness` per answer, each capped at 140 characters. Restores the spec's "scores plus a justification" (hard rule #2), reversing D17's scores-only.
- **Why:** I can't break a hard rule. D17 removed the justification to kill the trap-#4 smuggle channel, but the spec *requires* it. The fix: make the justification safe by *shape + a tight length cap*, so a real answer physically can't fit — smuggling is blocked **structurally**, not by an unreliable content-detector. The strength/weakness framing also nudges the judge to *critique the answer*, not write one.
- **Instead of:** A free-text justification (biggest smuggle surface), or keeping no justification (breaks the hard rule).
- **My words:** "is there any way we can combine A and C and not break any rules" → Option D.
- **Defending it:** "Hard rule #2 wants a justification; I give a structured, 140-char-capped one so a real answer can't fit — trap #4 handled by shape, not a flaky detector."

---

### D22 — Smuggle-detection moves to the aggregator (rule 2b) — reverses D18
- **Decided:** The **aggregator** detects + discards a judge whose justification breaks the bounded shape or exceeds the cap (i.e. tried to smuggle an answer), and records a `risk` for the discard. This is the spec's literal "the aggregator must detect and discard the smuggled answer." The judge layer keeps only JSON-validity + score-correctness (trap #6). Reverses D18.
- **Why:** Literal rule-2b compliance — the aggregator now owns smuggle-detection, on the raw justification it receives. The check is purely **structural** (shape + length), which is reliable — so §7's "I don't automate the *unreliable* semantic detection" stays true and gets sharper.
- **Instead of:** Keeping detection at the judge layer (D18 — simpler, but not the literal rule), or a heuristic *content* detector at the aggregator (the unreliable kind §7 disowns).
- **My words:** same — Option D.
- **Defending it:** "The aggregator does the rule-2b detect-and-discard on the raw justification. It's structural (shape + cap), so it's reliable; the subtle semantic rewrite is the part I still defer (§7)."

---

### D23 — Live-probed lineup swap when the designed council throttled out
- **Decided:** At eval time (2026-06-11) the designed Dolphin (generator) + Qwen (judge) slots — and their fallbacks — were fully throttled (429). Rather than ship `no_decision`s or wait, I probed the live `/api/v1/models` free catalog, rapid-fire-tested the untested distinct families, and rebuilt the council from the ones actually responding: generators **Gemma + Nemotron + Liquid (LFM)**, judges **GPT-OSS + Nex**. Five distinct live families; judges distinct from generators.
- **Why:** The free pool is small (~22 models) and volatile — the D16 saga again. A working council from live families beats one that's "correct on paper" but returns nothing. I put the capable-JSON model (Nex, probed clean) on judging and the small one (Liquid 1.2B) on generation, where prose is easier than strict scoring.
- **Budget guard:** the first eval attempt showed retries × fallback on throttled models burn quota fast, so I cut `max_retries` 3→1 (fail fast; the fallback is the real second chance) and probed *before* committing the full run.
- **My words:** "cycle through different models, rapidfire until we find any free model, form a distinct family that is giving us an output, search openrouter."
- **Result:** clean eval — 4 `decided` + 1 `refused`, confidence tracking difficulty (0.66 factual → 0.49 unknowable), audit chain intact, $0.
- **Defending it:** "The designed lineup throttled out at run time, so I probed the live catalog and rebuilt from the families that were actually up. The system is *built* for this volatility — that's the trap-#5 story — so swapping the pinned ids is it working as intended, not a patch."

---

### D24 — Aggregate twice: pick the winner, then finalize confidence after verification
- **Decided:** Run `aggregate()` twice per question. The **first pass** picks the winner with `verification_pass_rate = None` (dropped + renormalized); the post-gate then verifies *that winner's* citations; the **second pass** re-runs `aggregate()` with the real `verification_pass_rate` to finalize the confidence score.
- **Why:** The spec lists `verification_pass_rate` as a confidence signal **and** puts citation verification in the post-gate — which runs *after* the aggregator. So the signal doesn't exist when the aggregator first runs. The two-pass approach breaks that chicken-and-egg: find the winner, verify *only* the winner (not the losers — saves URL fetches), then fold verification back into confidence. The winner is identical on both passes (verification isn't a ranking input), and `aggregate()` is pure logic, so the extra pass costs **zero** API calls.
- **Instead of:** Verifying all three answers' citations before a single aggregate (wasteful — checks losing answers), or moving confidence-finalization out of the aggregator into the post-gate/decision layer (splits the confidence logic across modules).
- **Not in the spec:** The spec's diagram shows the aggregator once, before the post-gate; the second pass is my addition to resolve the ordering dependency the diagram doesn't.
- **Defending it:** "The spec makes verification a confidence signal but produces it after the aggregator. So I aggregate once to pick the winner, verify just the winner, then re-aggregate to finalize confidence — deterministic, same winner, and free because aggregation is pure logic."

---

## If I had another day (improvement backlog)

Pulled from the "with more time" notes above — these become the README's "if I had another day" section.

- Replace Jaccard `agent_agreement` with semantic answer-similarity (embeddings), and add a semantic check for subtle judge contamination.
- Adaptive confidence weights by question type (with a runtime question classifier).
- Pairwise judging instead of absolute 1–5 scoring; give judges an anchored scoring guide.
- A real backoff queue + multi-key rotation for the rate-limit trap; a paid endpoint for the throttle-prone generator slot.
- Quote-matching for citations (check the page content supports the claim, not just that the link resolves).
- A layered keyword→LLM pre-gate for paraphrase-robust safety.

---

## Things I learned building this

- **DeepSeek and Mistral no longer have any `:free` models on OpenRouter** (checked against the live catalog, 2026-06-09). The spec's own example line-up is half-dead. Lesson: trust the live catalog over any blog — or even the spec's examples.
- **Adaptive confidence weights sounded smart, but I pulled back.** The citable half was already covered by the no-citation renormalization, and the open-ended half runs into trap #2 (agreement can be shared hallucination). Lesson: check whether an existing mechanism already covers a case before adding a new one, and watch for a "smarter" weight that would reward confident confabulation.
- **Relative paths in config resolve against the working directory, not the project root.** The cache landed in my home folder once. Fix: anchor all config paths to the repo root via `__file__`. Lesson: never trust a relative path to resolve where you expect.
- **A 429 can hide inside an HTTP 200 body.** One model returned `{"error":{"code":429}}` with a 200 status; the first version only checked the HTTP status, so it returned *and cached* the error. Fix: inspect the body, not just the status. Lesson: with free providers, validate the body.

---

## Interview prep (after submission)

Sam reads decisions in the README and will probe the ones that catch his eye. The three I most expect:

1. **The confidence formula** — defend the weights (inter_judge 0.40 / margin 0.30 / agent 0.10 / verification 0.20). Why these and not equal? What happens when a signal is missing (no citations to verify)? Answer: the most trustworthy signal (two judges agreeing) gets the most weight; `agent_agreement` is lowest because agreement can be correlated error; verification drops + renormalizes when there's nothing to check.
2. **The trap split (5 solved, 4 deferred)** — why these 5? Not "I ran out of time" — "these 5 were the highest expected impact for the time, given the grading."
3. **The §7 answer** — why this is the right thing *not* to automate. The single highest-leverage paragraph in the submission.

Other likely probes: the rubric criteria (why these four?), the tie-break (why `no_decision` over a coin flip?), the citation approach (why so simple? — because simple is honest: I mark `unverified`, never claim a check I didn't do), the model families, and sequential-vs-concurrent calls (clarity and defensibility; I don't need concurrency at 5 calls/question).

If I don't have a great answer to something, the honest move: *"That's a judgment call I'm not 100% sure about. My reasoning was X; with more time I'd test Y."* Sam built an honesty-grading system on purpose — he'll respect honest uncertainty over false certainty.
