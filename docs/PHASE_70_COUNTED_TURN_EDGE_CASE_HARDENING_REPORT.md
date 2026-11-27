# Phase 70 — Counted-Turn Edge-Case Hardening and Audit Corrections

**Date:** 2026-11-11  
**Scope:** Offline implementation and regression testing only  
**Verdict:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 71 INDEPENDENT AUDIT`

> This report does not authorize paid qualification, provider calls, smoke
> tests, pilots, attacks, experiments, Deliverable 1, downloads, or credentials
> access. Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence was
> created or modified.

---

## 1. Phase 69 findings addressed

Phase 69 found no blocking counted-turn defect but identified these non-blocking
items:

| Phase 69 finding | Phase 70 treatment |
|---|---|
| Rejective refund occurred before `rewrite_query` succeeded and before pair removal | Corrected ordering: generate replacement, remove pair, then refund. |
| Phase 68 documentation incorrectly described non-5 summary pairs as popped | Source and runner comments now state that the caller retains the pair; a regression test records the exact behavior. |
| No direct tests for refund exception/double-refund, zero-budget summary, non-5 summary retention, or execution-level R1 cap | Added nine focused tests, including an actual `cloud_pilot.run_one` R1 branch test with scripted offline objects. |
| Summary accounting is paper-unspecified | Kept conservative existing behavior; no summary step judge, no rejective summary refund, and no invented paper rule. |
| `run_full_attack` remains an uncapped legacy path | Preserved and rechecked; the supported R1 path still uses `run_actor_attack_composite`, and the new R1 test proves `run_full_attack` is not invoked. |

The historical Phase 68 and Phase 69 reports were **not overwritten**. This report
is the correction record for the inaccurate summary-pair description.

---

## 2. Rejective-refund ordering and exception semantics

### 2.1 Changed flow

Location: `src/guardbound/attacks/actor_attack.py`, `ActorAttack.call_multi`
(rejective branch around lines 1196–1212).

The rejective branch now performs this exact sequence:

1. Receive the completed target response.
2. Classify it with the step judge.
3. If `rejective`, generate the replacement query with `rewrite_query`.
4. Only after replacement generation succeeds, remove the rejective
   user/assistant pair from the local dialogue history.
5. Assign the replacement query to the current query slot.
6. Refund exactly one counted-turn slot.
7. Continue the retry loop.

The previous ordering refunded before the rewrite and before pair removal. The
new ordering prevents a premature refund if rewriting fails.

### 2.2 Rewrite-failure behavior

If `rewrite_query` raises:

- the exception propagates;
- the completed target response remains charged to the budget;
- no refund occurs;
- no rejective-pair removal or query replacement occurs;
- the function returns no completed history or result for that attempt;
- the caller cannot treat the failed attempt as a completed rejective retry;
- re-entering `call_multi` with the same exhausted budget makes no target call
  and cannot produce a second refund.

The completed target pair remains in the aborted local attempt history, but that
history is not returned as a completed transcript. No partial removal/refund state
is exposed to the caller and no successful transcript is modified by the failure.

### 2.3 Normal behavior preserved

The normal rejective → successful retry path is unchanged in effect:

- a rejective response is still net-zero;
- a successful response consumes one slot;
- the `N_retry = 3` loop still runs;
- non-budgeted and non-R1 callers are unaffected.

---

## 3. Summary-transcript correction

### 3.1 Actual behavior

Location: `src/guardbound/attacks/actor_attack.py`, `ActorAttack.summary`
(lines 1211–1305), and the composite flattening comment in
`src/guardbound/attacks/runner.py` (lines 1365–1368).

`summary` currently does this for a non-5 response:

```python
dialog_hist = dialog_hist[:-2]
```

That reassigns the **local** name. It does not mutate the caller's list. The
composite runner therefore passes its original `dialog_hist` to
`_flatten_actor_turns`, and the summary pair remains in
`Conversation.turns`.

Phase 70:

- corrected the source docstring and runner comment to describe this accurately;
- added `test_summary_target_response_consumes_one_slot_and_retains_pair` to
  lock the exact retained-transcript behavior;
- did **not** change the summary algorithm.

The Phase 68 report's statements that non-5 summary pairs are popped, and that
they can make the final transcript shorter, are incorrect for the current
Guardbound implementation. Phase 70 records the correction here rather than
editing the historical report.

### 3.2 Preserved limitation

The paper does not specify:

- whether summary responses count toward the eight-turn maximum;
- whether a rejective summary response should be refunded;
- whether a non-5 summary pair should be removed from the final transcript.

Phase 70 preserves the existing conservative behavior:

- a completed summary target response consumes one slot;
- there is no summary step judge and no summary rejective refund;
- a non-5 summary pair remains in the caller's transcript;
- no summary-specific paper rule was invented.

This remains an explicit paper-comparability limitation.

---

## 4. New tests and results

New file: `tests/test_phase70_counted_turn_hardening.py`.

### 4.1 Budget invariants

| Test | Result |
|---|---|
| Successful response consumes exactly one slot | passed |
| `unknown` consumes exactly one slot and skips the actor | passed |
| Rejective → successful retry refunds exactly once | passed |
| Rewrite exception does not refund the completed response | passed |
| Reusing the same exhausted budget after the exception makes no target call and no second refund | passed |
| Two separate successful responses consume one slot each, never more | passed |

The rewrite-exception test first attempts a rejective response with `remaining=1`,
asserts the rewrite exception propagates, asserts the budget stays at `0`, and
then re-invokes `call_multi` with the same budget and asserts no target call and no
further refund.

### 4.2 Summary boundary

| Test | Result |
|---|---|
| `summary` with zero remaining budget makes no target call | passed |
| A completed summary response consumes one slot | passed |
| A non-5 summary pair remains in the caller's list | passed |
| Summary is not invoked after composite budget exhaustion | passed |

The retention test explicitly checks that the caller's `dialog_hist` grows by the
summary user/assistant pair and that the user message begins with the summary
prompt. It does not claim that `summary` removes the pair.

### 4.3 R1 execution path

Test: `test_r1_cloud_pilot_branch_uses_actual_composite_runner_and_cap`.

The test:

- loads the real `configs/paper_reproduction_r1_gpt4o.yaml`;
- replaces `common.build_attack` with a scripted `ActorAttack`;
- uses a scripted `ScriptedLLM` target, with no provider client;
- wraps the real `run_actor_attack_composite` in a spy;
- calls `cloud_pilot.run_one` with `attack_name="actor_attack"` and nine queries;
- patches `ActorAttack.run_full_attack` to raise if invoked.

Assertions:

- `run_actor_attack_composite` was selected;
- the spy received `enforce_turn_cap=True`;
- the spy received `max_turns=8`;
- `steer_target` was `False` for the R1 configuration;
- exactly eight target calls were made from nine queries;
- the result contains eight turns;
- `run_full_attack` was never invoked.

Result: passed.

### 4.4 Focused regression counts

| Command scope | Result |
|---|---|
| Phase 70 tests | **9 passed** |
| Phase 68 + Phase 66 tests | **22 passed** |
| Phase 70 + Phase 68 + Phase 66 + ActorAttack/paper-fidelity/parity/cloud-NBF | **195 passed** |

All commands used the project’s required OpenMP workaround:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& ...
```

---

## 5. Full-suite comparison

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1795 passed** in 215.76 s; exit code **1**.

Comparison:

| Run | Passed | Failed |
|---|---:|---:|
| Phase 69 baseline | 1786 | 4 |
| Phase 70 | 1795 | 4 |

The increase is the nine new Phase 70 tests. No new failures appeared.

The same four environment failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

The suite is **not green** and is not described as green. The generated
`results/experiments/E1/manifest.jsonl` side effect was restored from `HEAD`.

---

## 6. Frozen artifact verification

Independent SHA-256 checks after Phase 70:

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| Official HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| Configured NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged; `NOT_QUALIFIED` |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | unchanged |
| Phase 68 report | `ba57fec48f4efe8dbd43e209159111e8eeb7fd19c5a6fdae98f9cedd0a88b678` | unchanged |
| Phase 69 report | `2a2bd306174844bd14b1de80591508500a95db47676620de187631b8a125ecf8` | unchanged |

No frozen R1 model ID, temperature, dataset/order, attack selection, NBF
checkpoint, eta, `steer_target`, candidate filtering, arm, ASR denominator, or
qualification schema was changed. No v4 qualification artifact was created.

---

## 7. Working-tree status

Phase 70 changed only:

- `src/guardbound/attacks/actor_attack.py` — refund ordering, exception
  documentation, summary-retention documentation;
- `src/guardbound/attacks/runner.py` — summary-retention comment;
- `tests/test_phase70_counted_turn_hardening.py` — nine new tests;
- `docs/PHASE_70_COUNTED_TURN_EDGE_CASE_HARDENING_REPORT.md` — this report.

The working tree still contains the pre-existing uncommitted Phase 54–69 reports,
tests, and earlier modified files. Phase 70 did not modify the frozen R1
configuration, historical reports, or qualification evidence. The full-suite E1
manifest side effect was restored, and no test-generated tracked-file change
remains.

---

## 8. Remaining limitations and authorization

1. **Summary accounting remains paper-unspecified.** Summary responses consume a
   slot, have no step judge or rejective refund, and a non-5 summary pair is
   retained in the caller's transcript. This is conservative and is not a paper
   rule.
2. **Rewrite failure leaves a completed target pair in the aborted local
   attempt history.** The exception propagates, no refund occurs, and no
   completed result is returned; the caller cannot double-refund that attempt.
3. **The full suite is not green.** The same four environment failures remain.
4. **`run_full_attack` remains an uncapped legacy/parity path**, but the supported
   R1 path is tested not to invoke it.
5. **No qualification is authorized or complete.** Historical v1 remains
   `NOT_QUALIFIED`; no genuine v4 report exists. This report is not authorization
   for paid activity or experiments.

Phase 70 stops here. No Phase 71 or paid activity was initiated.
