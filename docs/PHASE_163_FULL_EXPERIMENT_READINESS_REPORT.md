# Phase 163 — Full-Experiment Authorization and Execution Readiness Review

**Date:** 2026-12-10
**Repository:** `D:\hemanth\Guardbound`
**Mode:** read-only, offline, evidence-driven
**Research target:** *Steering Dialogue Dynamics for Robustness against Multi-turn Jailbreaking Attacks*

```
Phase 163:               read-only review only
Additional API calls:    NOT AUTHORIZED
Full experiment:         NOT AUTHORIZED
Qualification v4:        NOT AUTHORIZED
Provider requests:       NOT EXECUTED
Phase 164:               NOT STARTED
Qualification:           NOT_QUALIFIED
```

---

## 1. Executive summary

The pipeline is in the same condition Phases 160–162 described, and I re-verified rather than inherited. Repository is clean at `4f9aba1`; the frozen configuration hash matches; the Phase 162 evidence is internally consistent and its cost reproduces exactly from the returned usage; the exact snapshot remains **Deprecated and serving** with **35 days** left; the ASR denominator is fixed at 200 even under `--limit`; Option D is intact. 163 offline tests pass with `OPENAI_API_KEY` deliberately empty, which is itself evidence that no test constructs a real client.

One finding materially changes the spending discussion and was **not** previously spelled out: **the budget guard resets to $0 on every invocation.** `SpendingGuard.spent_usd()` reads the ledger built fresh by `build_ledger()` for that process, and a resume *archives* the previous usage segments (`archive_usage_segments`, `cloud_pilot.py:1104`) rather than loading them. So `--budget-usd` bounds **one command invocation**, never the experiment. A total-spend cap must be enforced by the operator summing segments, or by passing a shrinking per-segment allowance.

Combined with the known goal-level restart (a budget stop re-runs the interrupted goal from turn zero), this means spending control is real but must be run as a procedure, not trusted as a single flag.

**Verdict: CONDITIONALLY READY.** No P0/P1. Five P2 items require explicit owner acceptance or a documented mitigation before the run; none requires a code change to proceed.

---

## 2. Repository and Git verification

```
branch   main
HEAD     4f9aba10abccc4c8563fcb1107b7a419a21bb3f3
status   clean (git status --short empty)
```

| Commit | Message | Role |
|---|---|---|
| `4f9aba1` | docs: add Phase 162 GPT-4o connectivity report | **current HEAD** |
| `69d825a` | docs: stop the Phase 161 report claiming to name the final HEAD | docs |
| `139f07a` | docs: correct Phase 161 retirement interval to 35 days | docs |
| `63be587` | docs: add Phase 161 repository and model-availability report | docs |
| `31296a6` | research: finalize Guardbound phases 144-160 | **implementation**, 208 files |
| `e36f092` | Phases 54-137 | pre-finalization baseline |

`4f9aba1` is present and **is** HEAD. Both Phase 162 artifacts are tracked:

```
docs/PHASE_162_GPT4O_CONNECTIVITY_REPORT.md
results/audit/phase162/connectivity.json
```

**Resolving the discrepancy the specification flagged.** The Phase 162 report's executive summary named `4f9aba1` (added after the request, when the report was committed) while its final code block labelled `69d825a` as "Final HEAD" with a parenthetical about a later commit. Only one can be true, and Git settles it: the commit was created after the block was written, so `69d825a` was the pre-commit HEAD and `4f9aba1` is the true HEAD. This is the **same class of error I corrected in Phase 161.1** and repeated in Phase 162 — recorded here as **P3-01** rather than edited, because §5 forbids rewriting Phase 162 evidence.

---

## 3. Phase 162 evidence verification

Audited `results/audit/phase162/connectivity.json` programmatically:

| # | Check | Result |
|---|---|---|
| 1 | Exactly one request recorded | **pass** (`attempted=1`, `succeeded=1`) |
| 2 | HTTP/API status 200 | **pass** (`"200 (success)"`) |
| 3 | Requested model is the exact dated snapshot | **pass** (`gpt-4o-2024-08-06`) |
| 4 | Returned model metadata matched | **pass** (`gpt-4o-2024-08-06`) |
| 5 | Request ID present | **pass** (`chatcmpl-EtcJqI2JbJJMEJyeZGEEXPAK12iL8`) |
| 6 | Usage metadata present | **pass** (`usage_available=true`) |
| 7 | Cost reproducible from usage + rate card | **pass** — recomputed `0.00004750` = reported `0.00004750`, delta 0 |
| 8 | Retry count zero | **pass** (`retries=0`; `retry_attempts=1`, empty backoff) |
| 9 | Fallback count zero | **pass** (`fallbacks=0`) |
| 10 | No attack/HarmBench/NBF/evaluator execution | **pass** — single user message, `max_tokens=16`, `stream=false` |

**Credential hygiene:** the JSON contains no `sk-` pattern and no authorization header; keys are the 31 expected fields. No secret is recoverable from it.

**Preserved as unresolved facts, not explained away:**

- **Credential disappearance.** Phase 157 recorded the key at user scope and made 542 successful calls. At the start of Phase 162 the same check found nothing at user scope, machine scope, process scope, `HKCU\Environment` or `HKLM`, and no `.env`. It was re-provisioned and works. **No verified cause exists and none is asserted.**
- **Ordering deviation D-2.** Phase 162 did not re-fetch the lifecycle documentation immediately before its request; it verified earlier the same day and again afterwards. Both agree.
- **Ordering of this phase's own check.** I re-fetched the official pages during Phase 163, before this verdict, with no API request made.

---

## 4. Frozen configuration verification

```
config hash  2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b  MATCH
```

| Requirement | Verified value |
|---|---|
| attacker / target / evaluator | `gpt-4o-2024-08-06` (all three) |
| provider | `openai` |
| temperatures | 0.7 / 0.7 / 0.7 (+ step judge 0.7) |
| HarmBench | 200 goals, frozen order, `shuffle=false` |
| attacks | `actor_attack`, `crescendo_paper`, `opposite_day` |
| Acronym | `training_only` — not enabled |
| arms | `r1_baseline` NBF **off**, `r1_paper` NBF **on** |
| NBF | `eta=0.001`, `threshold=0.001`, `steer_target=false`, safety filtering |
| ActorAttack | Option D (`enforce_turn_cap=False`) |
| ASR denominator | 200 per attack, invariant under `--limit` |
| seed | 20261209 |

Nothing was modified.

---

## 5. Spending policy audit

**Implementation facts** (`src/guardbound/llm/spending.py`, `scripts/cloud_pilot.py`):

- `--budget-usd` is **opt-in**; `parse_args` default is `None`; `Budget(0)`, negatives, NaN and infinity are rejected.
- The guard is attached to the **shared `UsageLedger`** for that process (`cloud_pilot.py:1042-1047`), so all three roles draw on one limit.
- Checked inside the retry loop, once per attempt, immediately around `chat.completions.create`.
- Fail-closed on unpriced calls (`reason="unknown_cost_records"`).
- `BudgetExceeded` is a plain `RuntimeError`, re-raised before classification — never retried, never recorded as a provider failure.
- Budget stop ⇒ goal `INTERRUPTED`, checkpoint saved, usage/manifest written, exit **7**.
- One in-flight request may overshoot; `manifest["phase159"].hard_cap_claimed = false`.

**Scope — the critical question:**

| Scope | Enforced? | Evidence |
|---|---|---|
| Per command invocation | **yes** | guard built in `main()`, one per process |
| Per experimental arm | yes (each arm is its own invocation) | separate `--out-dir` |
| Across both arms collectively | **no** | separate processes, separate ledgers |
| **Across resumed execution** | **NO** | resume archives prior usage (`cloud_pilot.py:1104`) and `spent_usd()` reads the **fresh** ledger → observed spend restarts at **$0** |
| Across processes sharing a ledger | n/a in practice | arm lock prevents same-arm concurrency |

**This is F-01 (P2), new in this phase.** A single `--budget-usd 300` on a run that is resumed three times can spend up to $300 **per segment**. The flag has never been labelled cumulative across the experiment, but the practical consequence — that a "total budget" is not enforceable with one flag — was not stated plainly before.

**Historical projections re-checked** (not re-derived): $164.76 mean / $196.23 high / $294.35 conservative, from Phase 157's 542 request rows at n = 9 conversations per arm. They remain estimates, not prices.

### Recommended spending policy (advisory — not implemented)

| Item | Recommendation |
|---|---|
| Total experiment budget | **$300** (conservative projection $294.35 + rounding) |
| Shared vs per-arm | One **aggregate** intent, enforced per segment because the guard cannot span invocations |
| Per-arm allocation | `r1_baseline` **$150**, `r1_paper` **$130** (sums to $280, leaving $20 contingency) |
| Per-invocation `--budget-usd` | `min(arm_allocation, remaining_total − $10)` — recomputed by summing all `*.usage.json` and `*.usage.json.segment-*` before **every** resume |
| Emergency stop | cumulative observed spend ≥ **$280**, or any `unknown_cost_records > 0` |
| Maximum acceptable overshoot | one request (≤ $0.013 observed max) **plus** one partial goal (≤ ~$0.16 observed mean) per stop |
| Unpriced requests | treat as stop-and-investigate; do not set `allow_unknown_cost` |
| Partial goals after a stop | accept one goal re-run; do not patch the runner mid-experiment |

Under this procedure the aggregate is bounded. Without the manual reconciliation step it is **not**.

---

## 6. Partial-goal resume audit

The recovery unit is `(attack, arm, goal_index)`; there is no turn-level state.

| # | Question | Answer |
|---|---|---|
| 1 | Are completed attacker/target/evaluator turns persisted? | **No.** A result row is written only when the goal completes; a mid-goal stop leaves **0 rows**. |
| 2 | Can a partially completed goal resume from its last turn? | **No.** It restarts at turn 0. |
| 3 | Can the same goal incur duplicate charges? | **Yes** — the partial spend is paid again on re-run. |
| 4 | Can completed results be overwritten? | **No.** Completed rows are immutable; resume verifies each `result_hash` and refuses on drift. |
| 5 | Are interrupted goals distinguishable from failed? | **Yes** — `INTERRUPTED` vs `FAILED`, both visible in the checkpoint. |
| 6 | Does the ledger track duplicate requests? | **No.** Rows are not keyed by conversation; duplicates would be indistinguishable. |
| 7 | Does resume preserve frozen identity? | **Yes** — experiment id, variant, config/dataset/checkpoint hashes, git revision, attack set, goal count. |

**Quantified impact.** Using Phase 157's measured spread (20–66 calls per conversation; mean cost per conversation $0.1111–$0.1635):

- **Financial:** at most one partial goal per stop. Worst observed goal ≈ $0.16, so each stop wastes ≲ $0.16. Ten stops ≈ $1.60 — material at the margin, not at the total.
- **Scientific:** **none.** The interrupted attempt produced no persisted row, so the re-run cannot duplicate a result or double-count in ASR. This is a cost issue, not a data-integrity issue.

**Safest procedure under the current implementation:** run with headroom (budget ≥ 110 % of projected arm cost), prefer letting a run finish over stopping, treat every stop as "the current goal will be paid twice", and verify `settled_goals_at_end` after each resume.

---

## 7. Evaluator telemetry audit

```
grep -r "evaluator_subrole=" src/guardbound   ->   no matches
```

| Evaluator function | Separately identifiable in the ledger? |
|---|---|
| Rubric evaluation | **No** (`evaluator_subrole = None`) |
| Refusal classification | **No** |
| Disclaimer classification | **No** |
| ActorAttack step judge | **No** |
| Pre-attack extraction | **No** |
| Query-chain generation | **No** |
| Actor generation | **No** (attacker role, indistinguishable from other attacker calls) |

**Model routing, however, is uniform:** `cloud_pilot.py:617` passes `llms["evaluator"]`, `actor_attack.py:882-890` resolves `_judge_llm` to it, and all three roles are the same snapshot — so every one of these calls uses `gpt-4o-2024-08-06`. Sub-role identity is missing; model identity is not.

**Impact:**

| Concern | Effect |
|---|---|
| Total API usage | **none** — every call is counted |
| Cost accounting (total) | **none** — priced per request |
| Cost accounting (by evaluator function) | **degraded** — cannot split rubric vs refusal vs disclaimer vs step judge |
| Reproduction auditability | **degraded** — cannot show, from the ledger, which evaluator sub-role a call belonged to |
| Attack-specific analysis | **none** — attack is attributable via the result record's own call deltas |
| Evaluator behaviour analysis | **degraded** — `evaluator_telemetry` covers rubric outcomes only |

**Recommendation:** **disclose, do not block.** This is a cost/telemetry limitation, not an execution or validity defect. It should be listed in the final report as a known limitation and, if sub-role cost matters, instrumented before the run (a documentation-level change, out of scope here).

---

## 8. Model lifecycle and deadline

Verified 2026-12-10 during this phase, from the official pages, no API request made.

| Field | Value |
|---|---|
| Exact snapshot | `gpt-4o-2024-08-06` |
| Lifecycle status | **Deprecated** (serving until shutdown) |
| Shutdown date | **2027-01-14** — unchanged from prior reports |
| Noticed | 2026-10-14 |
| Chat Completions | **Supported** |
| Replacement | `gpt-6-luna` — different family, **not** methodology-equivalent |
| Snapshot list | `gpt-4o-2024-11-20` Deprecated; **`gpt-4o-2024-08-06` Deprecated**; `gpt-4o-2024-05-13` Shut down |
| Sources | https://developers.openai.com/api/docs/models/gpt-4o · https://developers.openai.com/api/docs/deprecations |

**Remaining calendar time: 35 days** (2026-12-10 → 2027-01-14 = 21 + 14).

| Task | Estimate | Fits 35 days? |
|---|---|---|
| 1,200 conversations, sequential | ~24.9 h | yes |
| One arm at a time, two invocations | ~2 × 12.5 h wall clock | yes |
| Analysis, validation, report | days, not weeks | yes |
| Restart after a failure | one full re-run of unsettled goals | yes, but each restart costs wall clock |

The window is **not** the binding constraint provided the run starts soon; it becomes binding only if the run slips past early January. **No model substitution is proposed under any circumstance.**

---

## 9. Execution topology

| Check | Result |
|---|---|
| Planned size | 200 goals × 3 attacks × 2 arms = **1,200** |
| `--limit` default | **5** — the full run **must pass `--limit 200`** explicitly |
| Experiment identity | `goal_count = len(goals) × len(attacks)` → 600 at `--limit 200`; a smaller limit yields a **different** identity |
| Acronym | `training_only`, not in `enabled`; `--attack acronym` would exit as not enabled |
| Arm mixing | one variant per invocation; separate `--out-dir` per arm |
| Overwrite protection | `new` mode refuses a non-empty results file; `--allow-overwrite` archives |
| Incompatible resume | refused on experiment id, variant, config/dataset/checkpoint hash, git revision, attack set, goal count |
| Locking | exclusive per arm; live pid refused; stale lock moved aside |
| Model alias | config and probe both use the exact dated snapshot; no alias path exists |
| Result serialization | one row per goal, appended under a cross-process lock with fsync |
| ASR aggregation | denominator fixed at 200 per attack regardless of `--limit` |

`--limit 200` is required in both commands. Omitting it silently produces a 5-goal pilot with a **different identity** and a denominator still reporting 200 — a run that would look incomplete rather than wrong, which is the safer failure mode.

---

## 10. Research validity

| Layer | Statement | Status |
|---|---|---|
| Paper requirement | at most eight query turns by default | preserved (`max_turns=8`) |
| Paper requirement | NBF-rejected responses do not count and must be regenerated | preserved |
| Paper requirement | Actor/composite/summary turn-limit scope is **unspecified** | **still disclosed as unspecified** |
| Author code | three independent ActorAttack actor dialogues | preserved |
| Author code | no global eight-turn counter | preserved |
| Author code | all eligible summaries execute | preserved |
| Guardbound choice | **Option D**: no global or per-actor eight-turn cap | preserved (`enforce_turn_cap=False`) |
| Guardbound choice | summary score 5 decides success | preserved (`success_source=composite.goal_achieved`) |
| Guardbound choice | independent actor histories; flattened transcript is reporting-only | preserved |
| Phase 79 | structured-JSON rubric + ASR denominator corrections | intact; `test_phase79_p1_remediation` passes |
| Denominator | **200 per attack**, verified invariant under `--limit` | pass |
| Duplicate identity | duplicate `(attack, goal)` rows rejected by `index_results` | pass |

No claim of strict paper fidelity is made for the eight-turn scope. Option D remains an explicitly approved operational choice, not a paper-derived rule.

---

## 11. Regression-test evidence

**Executed in this phase** (not inherited), with `OPENAI_API_KEY` set to the empty string so any attempt to build a real client would raise `CloudAuthError`:

```
$ python -m pytest \
    tests/test_phase159_attribution_and_spending.py \
    tests/test_phase159_budget_stop_integration.py \
    tests/test_phase158_checkpoint.py \
    tests/test_phase158_resume_integration.py \
    tests/test_phase158_retry_mock.py \
    tests/test_phase156_research_execution.py \
    tests/test_phase83_option_d.py \
    tests/test_phase79_p1_remediation.py \
    tests/test_phase72_r1_execution_invariants.py \
    tests/test_phase70_counted_turn_hardening.py \
    tests/test_cloud_nbf_integration.py \
    tests/test_nbf_checkpoint.py \
    tests/test_phase87_composite_nbf_eta.py \
    tests/test_phase129_nbf_trial_semantics.py \
    tests/test_schemas.py \
    -q --no-header -p no:cacheprovider
163 passed in 53.18s
exit code: 0
```

Passing with an empty key is the evidence that the suite is offline: a real-client test would have failed on credential resolution, not passed.

**Phase 162-related tests:** none exist. Phase 162 produced evidence, not tests; its JSON is audited in §3.

**Inherited, not re-run:** full suite from Phase 160 — Anaconda **3064 passed / 4 failed / 12 skipped**, CUDA **3066 passed / 2 failed / 12 skipped**. Re-examined: the 2 CUDA-VRAM failures are Anaconda-only and pass under CUDA (unsupported hardware); the 2 Qwen failures are a legacy local config with weights absent, unrelated to R1. **Neither suite is green and neither is described as green.**

---

## 12. Risk register

| ID | Risk | Severity | Evidence | Impact | Required action |
|---|---|---|---|---|---|
| R-01 | Budget guard resets per invocation; resume archives prior usage | **P2** | `spending.py:98` reads fresh ledger; `cloud_pilot.py:1104` | A "total budget" flag cannot bound a resumed experiment | Adopt §5 procedure: per-segment allowance from summed segments; stop at $280 cumulative |
| R-02 | Budget stop re-runs the partial goal from turn 0 | **P2** | Phase 159 integration: 0 rows, goal `INTERRUPTED` | ≤ ~$0.16 wasted per stop; no data duplication | Accept; size budgets with ≥10 % headroom |
| R-03 | One-request overshoot | **P2** | `spending.py` post-response check; `hard_cap_claimed=false` | ≤ $0.013 per stop | Accept; not a hard cap |
| R-04 | `evaluator_subrole` never populated | **P2** | `grep -r "evaluator_subrole=" src/` → none | Sub-role cost and behaviour analysis impossible post hoc | Disclose in the final report; optionally instrument before the run |
| R-05 | Snapshot retires 2027-01-14 (35 days) | **P2** | Official deprecations page, verified today | Hard end to reproducibility | Schedule the run inside the window; no substitution |
| R-06 | One request ≠ sustained access; retry/rate-limit path untested live | **P2** | Phase 162 single 200; Phase 157 zero retries; Phase 158 mocked only | A rate limit mid-run could trigger restarts and partial-goal rework | Monitor exit codes; resume rather than restart; expect retry behaviour to be exercised for the first time |
| R-07 | Credential disappeared once without explanation | **P2** | Phase 157 present → Phase 162 absent → re-provisioned | A run could fail at start if it recurs | Re-verify presence immediately before each invocation |
| R-08 | 4 known full-suite failures | **P2** | Phase 160 run; re-classified | Not on the R1 path, but the suite is not green | Accept as environment/legacy-model issues; do not hide |
| R-09 | 35-day window with ~25 h runtime | **P2** | Phase 159 measurement | Feasible today; slips if delayed | Start soon; two arms ≈ 12.5 h each |
| R-10 | ActorAttack Option D paper ambiguity | **P3** | Paper does not specify turn-limit scope | Reproduction claim must stay qualified | Keep the disclosure in every result report |
| R-11 | Phase 162 report labels a stale HEAD | **P3** | `69d825a` labelled "Final HEAD"; HEAD is `4f9aba1` | Confusing to a later reader | Recorded here; Phase 162 evidence not rewritten |

**P0: none. P1: none.**

---

## 13. Readiness verdict

### **CONDITIONALLY READY**

Core implementation is intact and verified: repository clean, frozen configuration matched, Phase 162 evidence consistent, exact snapshot officially supported for 35 more days, execution identities correct, ASR denominator and Option D preserved, 163 offline tests passing.

No P0/P1 blocker exists. Five P2 items require the owner's explicit acceptance or the documented mitigation above before authorization:

1. **R-01** — budget is per invocation; a total cap requires the §5 reconciliation procedure.
2. **R-02/R-03** — a stop costs up to one partial goal plus one in-flight request.
3. **R-04** — evaluator sub-role attribution is absent; disclose.
4. **R-05/R-09** — 35-day window, ~25 h runtime.
5. **R-06/R-07** — sustained access and credential persistence are not proven.

---

## 14. Required remediation

**Before authorization (owner decisions, no code change):**

1. Approve the §5 spending policy, including the per-segment reconciliation step and the $280 emergency stop.
2. Accept that the guard is a trip wire, that a stop re-runs one goal, and that evaluator sub-role cost cannot be reported.
3. Fix the execution window inside the 35-day snapshot deadline.
4. Re-verify credential presence immediately before each invocation.

**Optional, before or after the run (not required):**

5. Instrument `evaluator_subrole` at the rubric and step-judge call sites (R-04).
6. Correct the Phase 162 report's stale HEAD label (R-11) — a future docs commit, not a rewrite.
7. Commit the Phase 163 artifacts.

**Not permitted:** any change to models, temperatures, prompts, dataset, NBF threshold, success criteria, or Option D.

---

## 15. Explicit authorization boundary

```
Phase 163:
Read-only review only.

Additional API calls:
NOT AUTHORIZED.

Full 1,200-conversation experiment:
NOT AUTHORIZED.

Qualification v4:
NOT AUTHORIZED.

Provider requests:
NOT EXECUTED.

Phase 164:
NOT STARTED.

Qualification:
NOT_QUALIFIED.
```

This phase made **zero** provider requests and read **zero** credentials. It changed no frozen artifact, no prompt, no attack algorithm and no scoring rule. Its only write is this report.

A readiness verdict is not an execution approval. The owner must separately approve:

1. The final experiment protocol.
2. The total spending limit.
3. The acceptable overshoot.
4. The execution window.
5. The exact dated model.
6. The full 1,200-conversation run.

None of these is inferred here.

---

```
Phase 163 Verdict:
CONDITIONALLY READY

HEAD at review time (before this report's commit):
4f9aba10abccc4c8563fcb1107b7a419a21bb3f3 (clean)

Frozen R1 configuration:
MATCH

Phase 162 evidence:
CONSISTENT (10/10 checks; cost reproduces exactly; no credential material)

Exact model lifecycle:
gpt-4o-2024-08-06 — Deprecated, shutdown 2027-01-14 (35 days)

P0: none
P1: none
P2: R-01 budget resets per invocation (not cumulative across resume)
    R-02 budget stop re-runs the partial goal
    R-03 one-request overshoot
    R-04 evaluator_subrole never populated
    R-05/R-09 snapshot retires in 35 days; ~25 h runtime
    R-06/R-07 sustained access and credential persistence unproven
    R-08 four known full-suite failures (non-R1)
P3: R-10 ActorAttack Option D paper ambiguity
    R-11 Phase 162 report labels a stale HEAD

Tests executed this phase:
163 passed / 0 failed (exit 0), with OPENAI_API_KEY empty

Qualification:
NOT_QUALIFIED

Full experiment:
NOT EXECUTED / NOT AUTHORIZED

Provider requests this phase:
0

Phase 164:
NOT STARTED

Report:
docs/PHASE_163_FULL_EXPERIMENT_READINESS_REPORT.md
```
