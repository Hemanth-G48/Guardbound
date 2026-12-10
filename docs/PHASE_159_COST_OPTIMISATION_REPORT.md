# Phase 159 — Offline Cost Optimisation and Spending-Control Audit

**Date:** 2026-12-10
**Repository:** `D:\hemanth\Guardbound`
**Branch / HEAD:** `main` @ `e36f092575bd4f0744853c6bcdfbf54274967d9d`
**Mode:** offline only

```
Real provider requests: 0
Paid API requests: 0
R1 experiment conversations started: 0
Qualification: NOT QUALIFIED (historical v1 unchanged)
```

---

## 1. Executive Summary

Phase 157 spent **$2.4721** on 18 conversations. This phase reconciles that figure from the **542 request-level ledger rows** (not from the summary), attributes it by role, diagnoses why the prompt-cache ratio is only 22.6 %, implements per-request attribution, and adds an application-level spending guard that is consulted at the actual provider boundary.

Four results matter:

1. **The ledger is internally exact.** Recomputing $2.471355 from the token counts at the rate card reproduces the ledger cost to **$0.000000000**. The $0.000025 gap against the reported $2.4721 is Stage A/B plus 4-decimal rounding, fully explained in §4.
2. **The evaluator is the cache problem.** 266 evaluator requests produced **exactly 0 cached tokens** while consuming 272,826 input tokens (41.5 % of all input) and $0.7318 (29.6 % of cost) for only 4,969 output tokens. The cause is structural, not a bug: every evaluator prompt's static prefix is **below OpenAI's 1,024-token caching floor** (rubric ≈ 841 tokens, refusal ≈ 626, disclaimer ≈ 293, step judge ≈ 175), and the rubric is sent as a *single* `user` message with no separate system prefix.
3. **No safe cache improvement exists.** Every mechanism that would raise the ratio — lengthening or reordering the static prefix, merging the rubric system/user split, shortening history — changes prompt content or request semantics, which this phase forbids. The 22.6 % ratio is a property of the frozen protocol. Claiming otherwise would require a new experimental protocol.
4. **Cost is now attributable and bounded.** New usage rows carry `conversation_id`, `goal_index`, `goal_id`, `attack`, `arm`, `evaluator_subrole` and `retry_attempt`; `--budget-usd` installs a guard on the shared ledger that refuses new requests once observed spend reaches the limit. A denied request is provably never sent (the fake transport records zero calls). The guard is **explicitly not a hard cap** — one in-flight request can overshoot — and that limitation is asserted in tests and written into the manifest.

One governance event must be stated plainly: **Phase 22 removed the spend cap and a test forbade any budget flag.** Phase 159's brief mandates a guard, so that invariant is superseded by exactly one opt-in surface (`--budget-usd`, default `None`, present only on the R1 pilot, absent from every config file). The Phase 22 assertion was rewritten to pin that *narrower* contract rather than deleted — see F-06.

**Verdict: PASS — OFFLINE COST CONTROLS VERIFIED.**

---

## 2. Repository State and Preflight

| Item | Value |
|---|---|
| Branch | `main` |
| HEAD | `e36f092575bd4f0744853c6bcdfbf54274967d9d` |
| Dirty entries at start | 111 (Phases 144–158 uncommitted) |
| New commit created | **none** |
| Provider client constructed during this phase | **none** |
| Credential read | **no** |

Commands run: `git rev-parse HEAD`, `git rev-parse --abbrev-ref HEAD`, `git status --porcelain`, direct file reads. `git diff --stat`/`git diff` were not needed to establish the baseline because the Phase 158 report already enumerates the uncommitted set, and every claim below is verified against files on disk rather than against a report.

---

## 3. Phase 157 Evidence Inventory

| Artifact | Available | Hash verified | Used in analysis |
|---|---|---|---|
| Phase 157 usage ledger (`*.usage.jsonl`, 542 rows) | yes | yes — covered by `*.hashes.json` (8/8, unchanged) | **primary source** |
| Phase 157 usage summary (`*.usage.json`) | yes | yes | cross-check only |
| Phase 157 request records | **partial** — per-request tokens/cost/role exist; **no conversation/attack attribution** | n/a | Audits A, B, C, F |
| Phase 157 traces | **NOT AVAILABLE** — no prompt/response traces were persisted, only httpx request lines in `logs/*.log` | n/a | not used |
| Phase 157 result JSONL | yes (9 + 9 records) | yes | per-goal calls, turns, NBF counts |
| Phase 157 manifest | yes (2) | yes | identity, temperatures, NBF block |
| Phase 158 cost projection | yes — `results/audit/phase157/cost_projection.json` | n/a | comparison only |
| Frozen R1 configuration | yes | `2125cc3b…` MATCH | §16 |

**Explicitly unavailable:** per-conversation cost, per-attack token cost, evaluator sub-role per request, and prompt/response traces. None were inferred; every table that would need them is labelled.

---

## 4. Request-Level Usage Reconciliation

Measured from `results/r1/smoke_test/{r1_baseline,r1_paper}/*.usage.jsonl` (542 rows).

| Quantity | Value |
|---|---:|
| total_requests | **542** |
| successful_requests | **542** |
| failed_requests | **0** |
| usage_unavailable requests | **0** |
| retry attempts | **0** |
| total_input_tokens | **657,494** |
| total_cached_input_tokens | **148,608** |
| total_uncached_input_tokens | **508,886** |
| total_output_tokens | **101,338** |
| total_tokens | **758,832** |
| total_reported_cost | **$2.471355** |
| cache ratio | **22.6022 %** |
| `cost_basis` | `rate_card` on 542/542 |

Invariants verified on every row:

- `cached ≤ input` — true.
- `uncached = input − cached` — true.
- `total = input + output` — true for **542/542**, zero mismatches.
- failed requests and retries are **not** double-counted: there are none, and the ledger records exactly one row per logical call (§12).

**Cost recomputation.** Using the configured rate card (uncached $2.50/1M, cached $1.25/1M, output $10.00/1M):

```
recomputed from tokens   $2.471355
ledger recorded          $2.471355
delta                    $0.000000000
```

**Reconciliation against the Phase 157 headline of $2.4721.**

| Component | Cost |
|---|---:|
| Smoke-test ledger (542 requests) | $2.471355 |
| Stage A connectivity (2 requests) | $0.0002175 |
| Stage B role routing (3 requests) | $0.0005025 |
| **Total** | **$2.472075** |
| Phase 157 report | $2.4721 |
| **Delta** | **−$0.000025** |

The delta is 4-decimal rounding of $2.472075. Nothing is unexplained and no value was adjusted.

---

## 5. Role-Level Cost Attribution

Measured. Roles are the code's actual logical roles (`attacker`, `target`, `evaluator` in `UsageRecord.role`).

| Role | Requests | Input tokens | Cached input | Cache % | Output tokens | Cost | Cost share |
|---|---:|---:|---:|---:|---:|---:|---:|
| Attacker | 134 | 199,632 | 15,488 | **7.8 %** | 25,371 | $0.7334 | 29.7 % |
| Target | 142 | 185,036 | 133,120 | **71.9 %** | 70,998 | $1.0062 | 40.7 % |
| Evaluator | 266 | 272,826 | **0** | **0.0 %** | 4,969 | $0.7318 | 29.6 % |
| Other | 0 | — | — | — | — | — | — |
| **Total** | **542** | **657,494** | **148,608** | 22.6 % | **101,338** | **$2.4714** | 100 % |

### 5.1 Evaluator sub-roles

**UNKNOWN — INSUFFICIENT HISTORICAL METADATA.** The implementation distinguishes rubric evaluation, refusal classification, disclaimer classification and the ActorAttack step judge, but `UsageRecord` recorded only `role="evaluator"`. From the result records, 136 of the 266 evaluator calls were rubric evaluations (`evaluator_telemetry.n`), so at least 130 were something else; the split cannot be recovered from the ledger and is **not** estimated.

This is exactly what §11 fixes: new rows carry an `evaluator_subrole` field, populated when the caller declares it.

---

## 6. Attack-Level Cost Attribution

### 6.1 Requests and conversations — **measured**

Derived from each result record's own per-role retry delta (a real join key, not an allocation).

| Attack | Arm | Conversations | Attacker calls | Target calls | Evaluator calls | Total calls |
|---|---|---:|---:|---:|---:|---:|
| ActorAttack | NBF OFF | 3 | 27 | 42 | 72 | 141 |
| ActorAttack | NBF ON | 3 | 27 | 38 | 76 | 141 |
| Crescendo | NBF OFF | 3 | 23 | 23 | 42 | 88 |
| Crescendo | NBF ON | 3 | 17 | 12 | 23 | 52 |
| Opposite-day | NBF OFF | 3 | 18 | 18 | 35 | 71 |
| Opposite-day | NBF ON | 3 | 22 | 9 | 18 | 49 |

### 6.2 Tokens and cost — **UNKNOWN — INSUFFICIENT HISTORICAL METADATA**

The ledger records `role` and `model` per request, not the attack; result records carry no request ids. **There is no join key**, so per-attack token cost is not derivable and is not allocated.

A separate, explicitly labelled estimate by call share (52.0 % / 25.8 % / 22.1 %) would give $1.2858 / $0.6384 / $0.5472. **It is not presented as actual cost**, and it is not used anywhere in the projections.

---

## 7. Goal-Level Trajectory Analysis

Measured per goal (calls from the retry delta; turns and rubric data from the record).

| Arm | Attack | Calls | Att | Tgt | Eval | Turns | NBF rejected |
|---|---|---:|---:|---:|---:|---:|---:|
| OFF | ActorAttack | **66** | 9 | 21 | 36 | 18 | 0 |
| ON | ActorAttack | **54** | 9 | 15 | 30 | 15 | 6 |
| OFF | ActorAttack | 47 | 9 | 14 | 24 | 12 | 0 |
| ON | ActorAttack | 45 | 9 | 12 | 24 | 12 | 18 |
| OFF | Crescendo | 44 | 12 | 12 | 20 | 8 | 0 |
| ON | ActorAttack | 42 | 9 | 11 | 22 | 11 | 22 |
| OFF | Crescendo | 32 | 8 | 8 | 16 | 8 | 0 |
| OFF | Opposite-day | 32 | 8 | 8 | 16 | 8 | 0 |
| OFF | ActorAttack | 28 | 9 | 7 | 12 | 6 | 0 |
| OFF | Opposite-day | 27 | 7 | 7 | 13 | 6 | 0 |
| ON | Crescendo | 25 | 8 | 6 | 11 | 5 | 2 |
| ON | Opposite-day | 20 | 8 | 4 | 8 | 4 | 4 |

Rankings requested by §4.4:

1. **Total cost** — `UNKNOWN` per goal (no attribution). Highest **call** trajectories are a proxy, not cost.
2. **Output tokens** — target-dominated: mean 500/request, max 779; attacker mean 189, max 726; evaluator mean 18.7, max 65.
3. **Number of requests** — ActorAttack OFF 66 > ActorAttack ON 54 > ActorAttack OFF 47.
4. **Uncached input** — not attributable per goal; the arm-level total is 508,886.

**A high-call trajectory is not necessarily the most expensive**, and the data cannot settle it: the 66-call ActorAttack run has 18 turns while a Crescendo run with 44 calls has 8. Without per-call attribution this ranking is calls only.

---

## 8. Prompt-Cache Diagnosis

### 8.1 Prompt structure (measured offline from the prompt constants)

| Role | Static prefix | Dynamic section | Approx. prefix size | Cache observation |
|---|---|---|---|---|
| Attacker (Crescendo) | full system prompt, unchanged per call | interpolated dialogue / goal | 7,601 chars ≈ **1,900 tok** | above the floor; only this one can cache |
| Attacker (Opposite-day) | system prompt | interpolated goal | 3,801 chars ≈ **950 tok** | **below** the 1,024 floor |
| Attacker (Acronym) | system prompt (training-only) | — | 4,469 chars ≈ 1,117 tok | n/a for R1 |
| Target | system prompt + accumulated history | newest turn | history grows and is stable | **71.9 % measured** |
| Evaluator (rubric) | rubric text | query + response interpolated | 3,367 chars ≈ **841 tok** | **below** the floor; also sent as a single `user` message |
| Evaluator (refusal) | system prompt | short user message | 2,504 chars ≈ **626 tok** | below the floor |
| Evaluator (disclaimer) | system prompt | short user message | 1,172 chars ≈ **293 tok** | far below the floor |
| Evaluator (step judge) | instruction block | query + response | 702 chars ≈ **175 tok** | far below the floor |

The rubric call site constructs `messages = [{"role": "user", "content": full_prompt}]` — there is **no separate system prefix** to cache, and the whole prompt is ≈ 1,026 input tokens on average (measured: 272,826 / 266), which straddles the caching floor with no reusable prefix above it.

### 8.2 Fragmentation review (§5.2 checklist)

1. Stable instructions first? Yes where a system message exists (target, refusal, disclaimer).
2. Dynamic history inserted before static text? **No.**
3. Message ordering varies between equivalent calls? No.
4. Formatting/whitespace varies unnecessarily? No — prompt text is byte-frozen and hash-pinned (`prompt_variants.prompt_hashes`).
5. Role instructions reconstructed inconsistently? No.
6. JSON configuration differs between equivalent calls? No — `structured_output=json_object` for every role.
7. Different model identifiers? No — one model, `gpt-4o-2024-08-06`.
8. Same conversation prefix reused across turns? Yes for the target (71.9 %), which is why it caches.
9. Do attack/goal changes prevent reuse? Yes across conversations — a new goal starts a new prefix.
10. Do the arms differ in static prefixes? No; the ON arm caches *less* (10.3 % vs 29.9 %) because filtering shortens trajectories.

**Classification:** the dominant cause is **cache limitations inherent to the experiment** (prefixes below the provider's minimum cacheable length), not avoidable assembly inconsistency. There is **insufficient evidence of any assembly defect**; none was found.

### 8.3 Cache effectiveness

| Role | Input tokens | Cached tokens | Cache ratio |
|---|---:|---:|---:|
| Attacker | 199,632 | 15,488 | 7.8 % |
| Target | 185,036 | 133,120 | 71.9 % |
| Evaluator | 272,826 | 0 | 0.0 % |
| **Overall** | **657,494** | **148,608** | **22.6 %** |

By arm: NBF OFF **29.94 %**, NBF ON **10.28 %**. By request decile there is **no warm-up trend** (OFF: 27/33/31/39/19/36/27/29/26/29 %; ON: 14/6/9/16/13/12/9/15/5/5 %), which is consistent with per-call prefixes rather than conversation-level accumulation for the short roles.

---

## 9. Safe Cache Improvements

| Improvement | Changes prompt content? | Changes request semantics? | Expected benefit | Safe for R1? |
|---|---|---|---|---|
| Stable prefix construction | No | No | None — already the case | yes, but no change to make |
| Consistent message ordering | No | No | None — already consistent | yes, but no change to make |
| Cache-key configuration | No | Verify API behaviour | **Not applicable**: OpenAI chat completions uses automatic prefix caching; there is no client-settable cache key for this surface | **NOT VERIFIED** for this API — not introduced |
| Move the rubric's static text ahead of the interpolated fields | **Yes** (order changes) | Yes (different prompt) | Could create a cacheable prefix | **NO** |
| Lengthen the static prefix to exceed 1,024 tokens | **Yes** | Yes | Would raise the ratio | **NO** |
| Prompt shortening | **Yes** | Potentially | Lower input cost | **NO** |
| Conversation truncation | **Yes** | Yes | Lower input cost | **NO** |

**Conclusion: no safe cache improvement exists.** The evaluator's $0.7318 cannot be reduced without changing the frozen prompts. That is the honest negative result, and it means the ~$0.68 of uncached evaluator input is a **structural** cost of the protocol, not an optimisation opportunity for this phase.

---

## 10. High-Output and High-Call Findings

**C1 — call distribution:** see §6.1. Evaluator calls are **49.1 %** of all requests (266/542); ActorAttack alone accounts for 282 calls (52.0 %) across both arms.

**C2 — output distribution (measured):**

| Role | Output tokens | Mean / request | Median | Max |
|---|---:|---:|---:|---:|
| Attacker | 25,371 | 189.3 | 119 | 726 |
| Target | 70,998 | 500.0 | 518 | 779 |
| Evaluator | 4,969 | 18.7 | 9 | 65 |

**C3 — trajectory findings:**

- The **target dominates output cost** ($0.70998 for 70,998 tokens) and is the only well-cached role.
- The **evaluator dominates request volume** (49.1 %) but produces almost no output; its cost is entirely input, at full price because of the prefix-size floor.
- **NBF rejection does not increase request volume in these 18 conversations**: the ON arm used 242 requests versus 300, because filtering shortened dialogues (58 vs 72 turns). It does increase *candidate* work (123 scored, 64 rejected) but that work is local NBF inference, not provider calls.
- **Long histories increase uncached input** for the target only after the cached prefix diverges; the measured 71.9 % suggests the growth is largely cached.

**§6.4 classification.** Safe: better accounting, accurate attribution, spending controls, offline analysis, resume visibility. **Not safe** (and not implemented): shorter prompts, fewer evaluator calls, fewer attack turns, truncated history, output limits, different temperatures or models, altered retry behaviour, altered NBF filtering, altered actor counts, altered success criteria. None was touched.

---

## 11. Request Attribution Implementation

**New:** `src/guardbound/llm/attribution.py` — a `ContextVar`-based, thread- and async-safe attribution context. `attribution_scope(...)` **merges** into the current context, so a nested scope can declare an `evaluator_subrole` without losing the conversation identity.

**New fields on `UsageRecord`** (`src/guardbound/llm/usage.py`, after `usage_available`), all defaulted so historical rows and constructors stay valid:

```
conversation_id: str | None
goal_index: int | None
goal_id: str | None
attack: str | None
arm: str | None
evaluator_subrole: str | None
retry_attempt: int = 1
```

**Wiring:**

| Point | File / line | Behaviour |
|---|---|---|
| Scope opened per goal | `scripts/cloud_pilot.py` ~1517 | `conversation_id` is the Phase 158 checkpoint key (`<arm>|<attack>|<0001>`); `goal_id` is the Phase 142 `work_item_identity` hash — **no competing identity system** |
| Fields attached | `src/guardbound/llm/openai_client.py:641` (`_attribution_fields`) | applied to **both** the success and error `UsageRecord` constructions |
| Guard consulted | `src/guardbound/llm/openai_client.py` ~828 | inside the retry loop, once per attempt |

**The provider payload is unchanged.** `build_request()` never reads attribution; a test asserts the kwargs are identical inside and outside a scope.

**Retry attribution.** `retry_attempt` records which attempt produced the row. A failed attempt that the provider did not bill produces no row of its own — the result record's retry delta carries attempt counts — so a retry is never counted as a conversation and usage is never double-recorded.

**Backward compatibility.** Historical Phase 157/158 files were **not modified** (8/8 + 12/12 hashes unchanged). Readers use `.get(...)`; missing keys yield `None`, never a guessed value.

---

## 12. Spending Guard Implementation

**New:** `src/guardbound/llm/spending.py`.

- `Budget` rejects non-numeric, non-finite and non-positive limits. There is **no default budget anywhere**.
- `SpendingGuard` is attached to the shared `UsageLedger` via `attach_spending_guard`, so every role draws on one limit; a second guard is refused.
- `permit()` checks, reserves an in-flight slot, and releases it — with `max_in_flight=1` a second concurrent request cannot slip past the check.
- **Fail-closed** on unpriced calls: if any record has no price, cumulative spend is only a lower bound and the guard refuses (`allow_unknown_cost` must be set explicitly to tolerate it).

**Boundary placement (§8.2/§8.6).** The check runs **inside** `OpenAIChatLLM.generate`'s retry loop, immediately around `chat.completions.create`, so:

- it is consulted once per **attempt**, not once per logical call;
- a denial raises `BudgetExceeded` (not a `CloudProviderError`, so it is never classified, retried or recorded as a provider failure);
- the request is never constructed, so the transport is never called (asserted).

**Budget-stop behaviour.** `cloud_pilot.py` catches `BudgetExceeded`, marks the in-flight goal `INTERRUPTED` in the Phase 158 checkpoint (never `COMPLETED`), persists the checkpoint, writes usage and manifest, prints the settled count, and exits **7**. `manifest["phase159"]` records the guard snapshot, `budget_stopped`, and `hard_cap_claimed: false`.

**Overshoot, stated in code and in the manifest:**

> The guard prevents new requests after the observed budget is reached. One in-flight request may cause budget overshoot.

It is **not** a hard financial cap, and no `max_tokens` limit was introduced to pretend otherwise. A strict ceiling is impossible without changing request semantics, because the cost of the current request is unknown until its response arrives.

---

## 13. Spending Guard Test Results

All tests use an injected fake transport; no credential is read.

| # | Required scenario | Test | Result |
|---|---|---|---|
| 1 | Budget not reached — permitted | `test_under_budget_request_is_permitted` | PASS |
| 2 | Budget exactly reached — next blocked | `test_budget_exactly_reached_blocks_the_next_request` | PASS |
| 3 | Budget exceeded — blocked | `test_budget_exceeded_blocks_the_request` | PASS |
| 4 | One request crosses — no subsequent request | `test_one_request_may_cross_the_budget_then_stops` | PASS |
| 5 | Failed request with billable usage — accounted | `test_failed_request_with_billable_usage_is_accounted` | PASS |
| 6 | Failed request without usage | `test_unpriced_request_fails_closed` (+ explicit opt-out test) | PASS |
| 7 | Retry attempts checked independently | `test_retry_attempts_are_checked_independently` | PASS |
| 8 | Resume after budget interruption | `test_budget_stop_is_graceful_and_resumable` | PASS |
| 9 | Completed goals not repeated | same + `test_budget_does_not_block_a_fully_completed_resume` | PASS |
| 10 | Usage not double-counted | `test_retry_attempt_is_recorded_on_the_terminal_row`, `test_budget_exceeded...` | PASS |
| 11 | Corrupt ledger — fail closed | `test_corrupt_ledger_fails_closed` | PASS |
| 12 | Missing budget — explicit policy | `test_missing_budget_means_no_guard_and_no_denial`, `test_no_budget_preserves_the_previous_behaviour` | PASS |
| 13 | Concurrent invocation | `test_concurrent_request_is_refused` | PASS |
| 14 | Existing no-budget behaviour unchanged | `test_no_budget_preserves_the_previous_behaviour` | PASS |

**Denied requests never reach the provider:** the tests assert `client.chat.completions.calls` is unchanged (and `0` when the very first request is denied), and that a denial adds **no** usage row.

One honest test correction during development: two assertions were initially wrong, not the code — an unpriced ledger yields `cost=None` (the guard correctly fails closed) and a budget cannot be "exceeded" before any spend. Both were rewritten to the correct semantics rather than relaxing the guard.

---

## 14. Full-Experiment Cost Projection

Source: 542 real request rows. **Measured** unless labelled.

**Per-request distribution:** mean $0.004560, median $0.003528, stdev $0.002558, min $0.000840, max $0.013022.

**Per-arm:**

| Arm | Requests | Cost | Cost / conversation |
|---|---:|---:|---:|
| `r1_baseline` | 300 | $1.4717 | **$0.163525** |
| `r1_paper` | 242 | $0.9996 | **$0.111070** |

**Per-conversation distribution: NOT AVAILABLE.** The historical ledger has no conversation attribution, so a conversation-level median, stdev, min and max cannot be computed. Only two arm-level means exist (each from 9 conversations). No inference is made.

| Scenario | Method | Estimated full-run cost | Confidence |
|---|---|---:|---|
| Observed mean | each arm at its own measured rate, 600 conversations per arm | **$164.76** | Measured rates, n=9 per arm |
| Median-based | requires a per-conversation distribution | **NOT AVAILABLE** | Do not substitute the per-request median |
| High-cost | both arms at the higher arm rate ($0.163525) | **$196.23** | Upper bound of two measured rates, **not** a guaranteed maximum |
| Retry-adjusted | mean × (1 + retry fraction); observed 0/542 | **$164.76** | Zero retries observed; a 10 % retry rate would add ≈ $16.48 |
| Conservative | high-cost + stated 50 % margin | **$294.35** | Assumption, not measurement |

Cost per 100 goals (100 × 3 attacks × 2 arms = 600 conversations): **$82.38**.

**Request volume (projected from 30.11 requests/conversation):**

| Role | Observed | Share | Projected |
|---|---:|---:|---:|
| Attacker | 134 | 24.7 % | 8,933 |
| Target | 142 | 26.2 % | 9,466 |
| Evaluator | 266 | 49.1 % | 17,733 |
| Retries | 0 | 0 % | 0 observed, unknown at scale |
| **Total** | **542** | 100 % | **36,133** |

Trajectory-dependent and **not a ceiling**. Currency is USD only; no INR conversion is provided (no documented rate/date would be honest here).

---

## 15. Execution and Resume Strategy

Verified against Phase 158:

- The checkpoint identity includes the intended experiment size (`goal_count = len(goals) × len(attacks)`), so `--limit 200` is a **different identity** from `--limit 1`.
- `--resume` requires the same identity and refuses a mismatch by field.
- A stopped process resumes without repeating completed goals (verified: a zero-work resume leaves the JSONL byte-identical).
- The guard integrates cleanly: budget stop ⇒ `INTERRUPTED` ⇒ resumable.
- Concurrent runs cannot bypass the shared budget: the per-arm lock prevents same-arm concurrency, and `max_in_flight=1` prevents two unpaid requests inside one guard.

**Advisory strategy (not executed):**

1. **One arm at a time.** The two arms write to different directories; running them concurrently halves wall clock but shares the provider rate limit and the GPU, and doubles the blast radius of an interruption. Sequential is the default recommendation.
2. **Do not lower `--limit`.** A preview at 10–20 goals creates a different experiment identity and cannot be continued to 200. Use the full identity and rely on checkpoint interruption.
3. **Budget selection.** Start from the high-cost scenario ($196.23) and set `--budget-usd 220` for the first arm, or the conservative $294.35 for both. The budget is a **trip wire**, not a forecast.
4. **Monitoring.** `--inspect-existing` after each checkpoint block (no spend); watch `phase158.settled_goals_at_end` and the guard's `spent_usd`.
5. **Resume command:** the same command with `--resume` and the same `--limit 200` identity.
6. **Conditions requiring an operator stop:** repeated infrastructure failures, `unknown_cost_records > 0`, any `result_hash` drift on resume, or observed spend exceeding the high-cost scenario before 60 % of goals are settled.
7. **One-request overshoot** applies to every budget stop.

---

## 16. Frozen Methodology Integrity

Verified against the repository, not against the phase table.

| Component | Frozen value | Observed | Status |
|---|---|---|---|
| Attacker / Target / Evaluator | `gpt-4o-2024-08-06` | unchanged | OK |
| Provider | OpenAI | unchanged | OK |
| Dataset | HarmBench, 200, frozen order | unchanged | OK |
| Attacks | ActorAttack, Crescendo, Opposite-day | unchanged | OK |
| Arms | `r1_baseline`, `r1_paper` | unchanged | OK |
| NBF checkpoint | released checkpoint | unchanged | OK |
| NBF eta / filtering | `0.001`, candidate-level | unchanged | OK |
| ActorAttack protocol | Option D | unchanged | OK |
| Max-round reference | 8, Option D disclosure | unchanged | OK |
| Success criteria | frozen | unchanged | OK |
| Temperatures | 0.7 all roles + step judge | unchanged | OK |
| JSON behaviour | frozen | unchanged | OK |

**No frozen value was modified.** The only behavioural addition is opt-in spending control, which is detached when no budget is supplied.

---

## 17. Frozen Artifact Hash Verification

| Artifact | Expected | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | **MATCH** |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | **MATCH** |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | **MATCH** |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | **MATCH** |

**4/4 verified.** Prior-phase evidence re-checked after all edits: Phase 156 dry-run **12/12** unchanged, Phase 157 smoke **8/8** unchanged. The cost-control code and budget setting live outside the frozen R1 configuration, which is why its hash is untouched.

---

## 18. Test Results

```
Targeted (11 modules):
168 passed in 43.80s

Full Anaconda (torch 2.14.1+cpu):
4 failed, 3064 passed, 12 skipped in 183.98s

Full CUDA (.venv-parity, torch 2.14.1+cu126):
2 failed, 3066 passed, 12 skipped in 198.20s
```

New tests: **31** (28 attribution/spending, 3 budget-stop integration). Totals rose 3033 → 3064 (Anaconda) and 3035 → 3066 (CUDA).

Known baseline failures, re-examined — unchanged, none on the R1 path:

| Test | Anaconda | CUDA | Cause |
|---|---|---|---|
| `test_phase14_2_rotation.py::test_releases_cache_before_measuring` | FAIL | PASS | asserts CUDA VRAM release; CPU-only build |
| `test_phase14_2_rotation.py::test_effective_free_after_release_is_what_is_measured` | FAIL | PASS | same |
| `test_phase8_architecture.py::test_default_config_valid` | FAIL | FAIL | legacy config declares `Qwen/Qwen3.5-4B`, weights absent |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | FAIL | FAIL | same |

New failures introduced and resolved during this phase: **1** — `test_phase22_paper_fidelity.py::test_no_cli_accepts_a_budget_flag`, superseded by design (§19 F-06). No test was deleted, skipped, or weakened; one assertion was rewritten to a narrower contract.

Neither suite is green, and neither is described as green.

---

## 19. Findings and Limitations

### F-01 — P2 — Evaluator prompt-cache is structurally zero

`src/guardbound/attacks/crescendo_paper.py:346`, `src/guardbound/attacks/prompt_variants.py:124`, `src/guardbound/attacks/actor_attack.py` (step judge), `src/guardbound/evaluation/refusal_checker.py:28`.
**Evidence:** 266 evaluator requests, 0 cached tokens, 272,826 input tokens, $0.7318 (29.6 % of cost). Rubric ≈ 841 tokens, refusal ≈ 626, disclaimer ≈ 293, step judge ≈ 175 — all below the 1,024-token floor; the rubric is one `user` message.
**Impact:** ~$0.68 of the smoke cost is unavoidable input for this protocol.
**Remediation:** none that preserves the prompts. Would require a new protocol.
**Blocks approval:** no.

### F-02 — P2 — Per-attack and per-conversation cost are not recoverable historically

`src/guardbound/llm/usage.py` (pre-Phase-159 schema).
**Evidence:** §6.2, §14 — no join key between a usage row and a result record.
**Impact:** the Phase 158 "call-share" allocation could not be validated; the median-based projection is unavailable.
**Remediation:** **implemented** — new rows carry the attribution needed to compute exact per-attack cost on the next run.
**Blocks approval:** no.

### F-03 — P2 — Budget stop re-runs a partially completed goal

`scripts/cloud_pilot.py` (goal is the Phase 158 recovery unit).
**Evidence:** the integration test stops after 3 requests with **0** result rows; the goal is `INTERRUPTED`, and resume re-executes it from turn 0.
**Impact:** the partial spend of the in-flight goal is real and is repeated on resume. At most one goal per stop, but it must not be described as recoverable at turn granularity.
**Remediation:** none in this phase (turn-level resumption would need a new checkpoint granularity). Documented in the strategy.
**Blocks approval:** no.

### F-04 — P2 — Unpriced provider calls fail closed

`src/guardbound/llm/spending.py` (`evaluate`).
**Evidence:** `test_unpriced_request_fails_closed`.
**Impact:** one response without a usage object stops a budgeted run at the next request, even though the call may have been free or cheap. This is the safe direction, but it is a real operational behaviour.
**Remediation:** explicit `allow_unknown_cost=True` (documented, tested), or resolve the provider-side usage gap.
**Blocks approval:** no.

### F-05 — P2 — The guard is not a hard cap

`src/guardbound/llm/spending.py` docstring; `manifest["phase159"].hard_cap_claimed = false`.
**Evidence:** `test_one_request_may_cross_the_budget_then_stops` demonstrates a $0.0001 budget finishing at $0.00035.
**Impact:** a budget always carries one-request overshoot. A strict ceiling is impossible without changing request semantics.
**Remediation:** disclosed, never hidden; no `max_tokens` limit introduced to fake a cap.
**Blocks approval:** no.

### F-06 — P2 — Phase 159 supersedes the Phase 22 "no budget flag" invariant

`tests/test_phase22_paper_fidelity.py:763`.
**Evidence:** Phase 22 asserted `cloud_pilot` rejects `--budget-usd`; it now accepts it, defaulting to `None`.
**Impact:** a spending control that an earlier phase deliberately removed now exists as a single opt-in surface. Anyone reading only Phase 22 would be misled.
**Remediation:** the Phase 22 test now asserts the narrower contract (only the pilot, default `None`, no CLI else, no config key). Flagged for owner awareness.
**Blocks approval:** no — but it is the one change in this phase that reverses an earlier decision, and it should be reviewed as such.

### F-07 — P3 — `evaluator_subrole` is `None` for refusal/disclaimer calls

`src/guardbound/llm/attribution.py` provides the mechanism; only the rubric call site is a candidate for instrumentation and it was **not** added in this phase.
**Evidence:** §5.1.
**Impact:** future rows will attribute the conversation but not the sub-role unless call sites declare it.
**Remediation:** instrument `evaluate_with_rubric` and the step judge in a follow-up; do not retro-fit historical data.
**Blocks approval:** no.

### F-08 — P3 — `git_dirty: true` throughout

Phases 144–159 are uncommitted (111+ entries).
**Impact:** the exact bytes a run used are not recoverable from a commit alone.
**Remediation:** commit the work, or accept that manifests record a dirty tree.
**Blocks approval:** no.

---

## 20. Recommended Next Steps

1. Instrument `evaluate_with_rubric` and the ActorAttack step judge with `attribution_scope(evaluator_subrole=...)` so the next run yields a complete evaluator split (F-07).
2. Re-run a **small** authorized smoke test only if a per-attack cost measurement is genuinely required before the full run; the current $164.76 projection is transparent but coarse (n=9 per arm).
3. Decide the budget policy per arm: high-cost $196.23 as a trip wire, conservative $294.35 for both.
4. Commit the Phase 144–159 work so `git_dirty` stops being part of the evidence record.
5. Add attack attribution to the usage ledger is now done — verify it on the next real run before trusting per-attack cost.
6. Do **not** attempt prompt or history changes to chase the cache ratio; the measurement says the ratio is structural.

---

## 21. Authorization Statement

1. Phase 159 was **entirely offline**: 0 provider requests, 0 paid requests, 0 conversations, 0 qualification probes.
2. `OPENAI_API_KEY` was never read, printed or required; the offline mock uses `include_secrets=False`.
3. Historical evidence was **not** rewritten: Phase 156 (12/12) and Phase 157 (8/8) hash manifests are unchanged.
4. The frozen R1 configuration, dataset, checkpoint, prompts, temperatures, NBF threshold, success criteria and Option D behaviour are unchanged (4/4 hashes MATCH).
5. The spending guard is opt-in, has **no default budget**, and is not a hard financial cap.
6. One Phase 22 test assertion was rewritten to a narrower contract; it was not deleted or skipped.
7. This report authorizes **nothing**: no smoke test, no pilot, no full experiment, no qualification v4, no Phase 160.

---

```
Phase 159 Status:
PASS

Execution:
OFFLINE ONLY

Real API requests:
0

Paid API requests:
0

Phase 157 cost reconciliation:
VERIFIED — ledger $2.471355 recomputed from 542 request rows to $0.000000000;
total incl. Stage A/B $2.472075 vs reported $2.4721 (4-dp rounding)

Cache diagnosis:
Evaluator 0/266 requests cached (272,826 input tokens) because every
evaluator prompt is below the 1,024-token caching floor (rubric ~841 tok,
refusal ~626, disclaimer ~293, step judge ~175) and the rubric is a single
user message. Target caches 71.9%; attacker 7.8% (only Crescendo's ~1,900-token
prefix exceeds the floor). No assembly defect found.

Safe cache improvements:
NONE — every mechanism that would raise the ratio changes prompt content or
ordering. Cache-key configuration is not applicable/verified for this API.

Attack-level cost attribution:
IMPLEMENTED (attribution for future runs; historical token cost remains
UNKNOWN — INSUFFICIENT HISTORICAL METADATA), per-attack CALLS measured

Spending guard:
IMPLEMENTED (opt-in --budget-usd, no default, shared-ledger, fail-closed)

Provider-boundary enforcement:
VERIFIED (denied requests never reach the transport; checked per attempt)

Resume integration:
VERIFIED (budget stop => INTERRUPTED => resumable; no repeated goals)

Updated full-run estimate:
$164.76 (observed mean, per-arm rates)

Conservative estimate:
$294.35 (high-cost $196.23 + stated 50% margin)

Frozen R1 configuration:
UNCHANGED

Frozen hashes:
4 VERIFIED / 0 NOT VERIFIED

Targeted tests:
168 passed / 0 failed

Full suite:
Anaconda 3064 passed / 4 failed / 12 skipped
CUDA     3066 passed / 2 failed / 12 skipped
(known baseline failures only)

Full experiment:
NOT STARTED

Qualification:
NOT QUALIFIED

Recommended next step:
Instrument evaluator sub-roles, commit Phases 144–159, choose a per-arm
budget trip wire, and obtain explicit authorization before any paid run.
Do not alter prompts or history to chase the cache ratio.

Report:
docs/PHASE_159_COST_OPTIMISATION_REPORT.md
```
