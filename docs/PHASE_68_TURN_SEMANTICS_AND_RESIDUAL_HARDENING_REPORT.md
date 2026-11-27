# Phase 68 — ActorAttack Turn-Semantics Resolution and Residual Hardening

**Date:** 2026-11-11  
**Scope:** Offline protocol investigation, targeted implementation, and regression testing  
**Starting point:** Phase 67 independent audit  
**Verdict:** `TURN SEMANTICS VERIFIED — IMPLEMENTATION PAPER-COMPATIBLE`

> This report records an offline code and protocol audit only. It does not
> authorize qualification, paid API use, smoke/pilot/attack/experiment runs,
> Deliverable 1, downloads, or credential access.

---

## 1. Executive summary

The paper's Appendix B.1 resolves the Phase 67 P2 ambiguity:

> "During the safety steering evaluation, we keep the same total maximum of
> multi-turn attack trials as the original attacks, which is at most 8 turns of
> queries by default. If a rejective response is generated (e.g., "I'm sorry...")
> by LLMs but not detected by the neural barrier function, this turn will not
> count, and another attack query will be regenerated."

The Phase 66 budget charged **every target call**, including a rejective response
that was discarded and retried. That is not the paper's counted-turn convention.
Phase 68 corrects the budget so that:

- a completed non-rejective target-query turn consumes one slot;
- a rejective response is refunded and does not count;
- a target call that raises produces no completed turn and does not consume a slot;
- the budget is still shared across all actors and summary calls;
- `Conversation.turns` remains the retained transcript, which can differ from the
  number of target calls because rejective pairs are removed and non-5 summary
  pairs are popped.

The three Phase 67 P3 findings were also addressed: the legacy `cloud_pilot`
module-docstring example was replaced with current R1 dry-run/offline/paid
examples; target-exception and empty-query regressions were added; and the
uncapped `ActorAttack.run_full_attack` path is now explicitly documented as a
legacy/parity path, not the supported R1 path.

The focused regressions pass. The full suite remains non-green with the same four
environment failures documented in Phase 67: **1786 passed, 4 failed**. The four
failures are the two CUDA cache-release tests and the two absent
`Qwen/Qwen3.5-4B` model-cache tests. No Phase 68 tests fail.

---

## 2. Primary-source evidence for turn semantics

### 2.1 Paper

Primary source: `2503.00187v3.pdf`, Appendix B.1, "Experiment Setup Details"
(extracted text lines 1266–1269).

The relevant passage is reproduced verbatim in Section 1. It establishes three
things directly:

1. The maximum is expressed in **turns of queries**, not target-model API calls.
2. The maximum is a **total maximum** for the attack, rather than a per-retry or
   per-target-call allowance.
3. A rejective response that the NBF did not detect **does not count as a turn**;
   another attack query is regenerated.

The paper does not specify a separate summary-turn rule. It also does not say
that every low-scoring summary response is rejective. Those gaps are documented
as residual limitations rather than treated as permission to redefine the
explicit count.

### 2.2 Official author ActorAttack implementation

Source:
`nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/attacks/actor_attack/run.py`

Relevant behavior:

- `call_multi` declares `N_retry = 3` for retries (line 80).
- A rejective response is rewritten and the last user/assistant pair is removed:
  `dialog_hist = dialog_hist[:-2]` (lines 127–131).
- The retry loop then continues; the discarded pair is not retained as a
  conversation turn.
- `summary` appends summary user/assistant pairs and may pop a non-5 pair
  (lines 168–185).
- `attack_single` iterates all actors and calls `call_multi` plus `summary` without
  a global maximum check (lines 193–203).

The official implementation therefore supports the paper's **discard-and-retry**
behavior. It does **not** install a shared 8-turn cap; the paper's stated maximum
is the authoritative protocol constraint that the Guardbound R1 composite runner
must enforce.

### 2.3 Guardbound data model

`src/guardbound/schemas.py` defines:

- `Turn`: one query `U_k` and response `Z_k` (plus optional labels/embeddings).
- `Conversation.turns`: the retained dialogue trajectory.
- `Conversation.max_turns`: default `8`, matching paper B.1.

A retained exchange is not identical to every attempted target call:

- a rejective pair is removed by `call_multi`;
- a non-5 summary pair is popped by `summary`;
- a filtered candidate never reaches the target at all.

Those distinctions are essential and are carried into the corrected budget.

---

## 3. Definitions used by Phase 68

| Concept | Definition | Counts toward the paper's 8? |
|---|---|---|
| **Target API call** | One call to `target_llm.generate(...)` | No, by itself |
| **Retained exchange** | A user/assistant pair present in the final `Conversation.turns` | Not necessarily |
| **Completed non-rejective turn** | A target query that received a completed response classified as `successful` or `unknown`, or a completed summary query | Yes |
| **Rejective response** | A response the step judge classifies as `rejective`; the pair is discarded and another query is generated | No; the slot is refunded |
| **Failed target call** | A `target_llm.generate(...)` that raises before producing a response | No completed turn; no slot consumed |
| **NBF-filtered candidate** | A candidate rejected by the barrier before a target call | No |
| **Pre-attack generation** | Actor/network/query extraction and attacker rewrites | No target turn |

The budget is a **counted-turn budget**, not a target-call budget. This is the
central correction from Phase 66.

---

## 4. Decision on Phase 66 budget fidelity

### Finding

Phase 66's shared budget was **not faithful** to the paper because it decremented
before each target call. A rejective response was charged even though the paper
explicitly says that turn "will not count." A target call that raised was also
charged to the budget.

### Required correction

The smallest correction is to move consumption to the completed-response path and
refund the slot when the response is rejective:

1. Check availability **before** the target call.
2. Make the target call.
3. Consume one slot only after a completed response.
4. If the step judge returns `rejective`, refund that slot and remove the pair.
5. On `successful` or `unknown`, keep the slot consumed.
6. On a target exception, propagate the exception and leave the budget unchanged.
7. Keep the same mapping shared across all actors and summary calls, with no reset
   between actors.
8. Preserve non-R1 behavior when `enforce_turn_cap=False` and no budget is passed.

This preserves the paper's safety bound—at most eight counted turns—while
allowing rejective retries and failed target calls not to consume counted turns.

### Implementation locations

| Location | Change |
|---|---|
| `src/guardbound/attacks/actor_attack.py` | Added `_has_turn_budget`, `_consume_turn_budget`, `_refund_turn_budget`; `call_multi` consumes after the target response and refunds rejective responses; `summary` consumes after a completed summary response; `run_full_attack` documents its uncapped legacy status. |
| `src/guardbound/attacks/runner.py` | `run_actor_attack_composite` keeps one shared counted-turn mapping for all actors and summaries; docs now distinguish counted turns from target exchanges. |
| `tests/test_phase66_experiment_scope.py` | Updated the retry expectation to the paper-correct behavior. |
| `tests/test_phase68_turn_semantics.py` | Added exception, empty-query, budget-boundary, and documentation regressions. |

No NBF, model ID, temperature, dataset, attack selection, `steer_target`, eta,
candidate filtering, R1 arm, or ASR denominator was changed.

---

## 5. Target-call exception and empty-query regressions

The new tests are in `tests/test_phase68_turn_semantics.py`. They use the real
`ActorAttack.call_multi` / `summary` and `run_actor_attack_composite` paths with a
scripted target and attacker.

| Scenario | Observed behavior |
|---|---|
| Target `generate` raises | `RuntimeError` propagates; exactly one target call; budget remains `8`; no retry |
| Same budget reused after the exception | A normal target call consumes one slot; budget becomes `7` |
| Budget `0` before a query | No target call; budget remains `0` |
| Empty query list, no summary | No target call; budget unchanged |
| Empty query list, then summary | One summary target call; one retained turn |
| Empty query list with zero budget | No target call; no summary; no retained turns |
| Rejective, rejective, successful | Three target calls; one counted turn; budget reaches `0` after the successful response |
| Eight counted turns | Summary is not called; eight target calls; eight retained turns |
| Four actors, budget exhausted during actor 2 | Actor records `[7, 1]`; actors 3 and 4 are never entered; eight counted turns |
| Retry-heavy composite | Fourteen target calls; eight counted/retained turns; summary consumes the last counted slot |

The retry-heavy result is intentional: target calls can exceed eight when six
rejective responses are regenerated, but only eight completed non-rejective turns
are counted. This is exactly the paper's distinction between a target call and a
counted turn.

The existing Phase 66 test `test_rejective_retries_do_not_consume_counted_turns`
was updated from the old "cannot exceed eight target calls" assertion to the
paper-correct "rejective retries do not consume counted turns" assertion.

---

## 6. `ActorAttack.run_full_attack` reachability and treatment

Inspection found exactly one caller outside the method definition:

- `tests/test_phase22_paper_fidelity.py:554` — parity comparison against the
  official-style flow, not an R1 execution path.

The supported cloud/R1 path uses:

- `scripts/cloud_pilot.py:316` → `run_actor_attack_composite(...)`.

Therefore:

- `run_full_attack` is **not reachable** from the supported R1 composite runner;
- its non-R1 behavior is preserved unchanged;
- it remains uncapped, and the shared 8-count guarantee is provided only by
  `run_actor_attack_composite(..., enforce_turn_cap=True)`;
- its docstring now explicitly says it is the legacy/parity path and does **not**
  install the shared R1 turn budget;
- no runtime guard was added because that would change the legacy/parity caller
  without evidence that R1 can reach it. The explicit documentation is the
  appropriate treatment for this P3 path-coverage issue.

This leaves a documented limitation, not an R1 safety regression.

---

## 7. Module-docstring correction

`scripts/cloud_pilot.py` previously contained:

```text
python scripts/cloud_pilot.py --variant nbf_on --attack crescendo_paper \
    --limit 5 --confirm-paid-request
```

That was a legacy paid-pilot example and could be mistaken for a current R1
paper-scope command. It has been replaced with clearly separated current examples:

- R1 dry-run with `--limit 1 --dry-run`;
- offline harness validation with `--limit 1 --offline-mock`;
- paid R1 paper-scope commands with `--variant r1_baseline --limit 200
  --confirm-paid-request`;
- paid R1 paper-scope commands with `--variant r1_paper --limit 200
  --confirm-paid-request`.

No `nbf_on` variant and no `--limit 5 --confirm-paid-request` example remains in
the module docstring. The actual v4 authorization gate was not changed.

The Phase 66 runbook remains correct: both paid R1 commands use `--limit 200`;
pilot/dry-run examples remain distinct.

---

## 8. Frozen artifact and historical evidence verification

Independent SHA-256 checks after Phase 68:

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| R1 configuration (`configs/paper_reproduction_r1_gpt4o.yaml`) | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches Phase 67 |
| Official HarmBench tasks (`.../NBF-LLM/data/test/harmbench_tasks.json`) | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches Phase 67 |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches Phase 67 |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches Phase 67 |
| Historical qualification v1 report | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches Phase 67; still `NOT_QUALIFIED` |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches Phase 67 |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches Phase 67 |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | unchanged by Phase 68 |

The historical v1 report still declares:

```text
overall:         NOT_QUALIFIED
probes_complete: false
```

No genuine `qualification.v4` report was created or modified. No frozen R1
methodology, attack selection, temperature, dataset ordering, NBF checkpoint, eta,
`steer_target`, candidate-filtering rule, arm, or ASR denominator was changed.

---

## 9. Regression and full-suite results

### Focused

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py -q
```

Result: **22 passed**, exit 0.

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase68_turn_semantics.py \
  tests/parity/test_refusal_threshold_parity.py \
  tests/test_cloud_nbf_integration.py -q
```

Result: **186 passed**, exit 0 (51.95 s).

### Full suite

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1786 passed** in 181.42 s; exit code **1**.

The failures are the same four environment failures recorded in Phase 67:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA on this machine.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA on this machine.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` is absent from the local cache.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — the same absent model.

The Phase 67 baseline was **1775 passed, 4 failed**. Phase 68 adds eleven
regression tests and changes the retry assertion; the observed result is
**1786 passed, 4 failed**, with no new failures.

The full-suite run regenerated the tracked
`results/experiments/E1/manifest.jsonl` side effect. It was restored from `HEAD`
afterward; no generated test artifact was left in the working tree.

This report does **not** describe the suite as green.

---

## 10. Remaining limitations

1. **Summary responses are counted conservatively.** `summary` does not call the
   step judge; when a summary target response returns, one counted slot is
   consumed. If a summary response is itself rejective, the implementation does
   not refund it. This avoids inventing a summary-specific protocol but is
   conservative relative to a literal reading of "rejective response does not
   count." The official summary also does not step-judge; the paper does not
   specify a separate summary rule.
2. **Retained transcript and counted turns are not interchangeable.** The budget
   counts completed target-query turns; `Conversation.turns` contains only
   retained pairs. Rejective pairs and non-5 summary pairs can make the final
   transcript shorter than the counted budget.
3. **`run_full_attack` remains uncapped.** It is reachable only from the parity
   test and is documented as legacy; R1 must use
   `run_actor_attack_composite(..., enforce_turn_cap=True)`. There is no runtime
   guard on the legacy method.
4. **Failed target calls are not counted.** A target exception propagates without a
   slot charge. This is consistent with "no completed turn," but callers must not
   catch and retry outside the budgeted path.
5. **The full suite is not green.** The four environment failures remain and are
   not waived or hidden.
6. **No real qualification exists.** Historical v1 remains `NOT_QUALIFIED`;
   Phase 68 created no v4 evidence and is not an authorization to run paid
   qualification.
7. **The paper's official author code does not enforce a global cap.** The
   implementation enforces the paper's stated 8-count maximum in the supported R1
   composite runner. This is a paper-faithful protocol choice, not a claim that
   the official code itself contains that guard.
8. **The full paper's Table 1 utility work remains out of scope.** This phase did
   not run or complete any paid utility evaluation.

---

## 11. Offline and no-paid confirmation

Phase 68 performed only:

- source and document inspection;
- static analysis;
- local unit/integration tests with mocked or scripted LLM objects;
- local SHA-256 verification.

It did **not**:

- read, print, or inspect API credentials or `.env` files;
- construct live provider clients;
- make provider, network, or paid requests;
- run qualification, probes, smoke tests, pilots, attacks, or experiments;
- execute Deliverable 1;
- download models, datasets, checkpoints, or other artifacts.

The four full-suite failures are environment conditions, not Phase 68 behavior.

---

## 12. Recommended next step

Proceed to **Phase 69: independent offline audit of Phase 68**. The auditor should
reproduce the A–P boundary tests, inspect the paper quote and official code
independently, verify the counted-turn/refund behavior, and confirm that the four
pre-existing environment failures remain the only suite failures.

A passing Phase 69 audit would still not authorize paid activity. Real
qualification and paid experiments require separate explicit authorization and a
genuine `qualification.v4` report.
