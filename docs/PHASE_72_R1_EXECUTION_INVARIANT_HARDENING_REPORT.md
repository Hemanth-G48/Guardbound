# Phase 72 — R1 Execution-Invariant and Transcript-State Hardening Report

**Date:** 2026-11-11  
**Scope:** Offline implementation and regression testing only  
**Verdict:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 73 INDEPENDENT AUDIT`

> This report does not claim independent verification and does not authorize
> paid qualification, provider calls, smoke tests, pilots, attacks, experiments,
> Deliverable 1, downloads, or credentials access. Historical qualification v1
> remains `NOT_QUALIFIED`; no v4 evidence was created or modified.

---

## 1. Exact files changed

| File | Change |
|---|---|
| `src/guardbound/paper_protocol.py` | `resolve_paper_reproduction` now requires `attacks.execution.actor_attack == "composite"` for `paper_reproduction: true`. |
| `src/guardbound/attacks/actor_attack.py` | After a successful rejective rewrite and pair removal, `self._dialog_hist` is synchronized to the shortened local history. |
| `tests/test_phase72_r1_execution_invariants.py` | Eight new focused tests for validation, provider ordering, delivered/private transcript synchronization, controlled refund failure, and the `r1_paper` NBF-enabled path. |
| `docs/PHASE_72_R1_EXECUTION_INVARIANT_HARDENING_REPORT.md` | This report. |

No frozen R1 configuration values, model IDs, temperatures, dataset, NBF
checkpoint/hash, eta, `steer_target`, attack selection, ASR denominators, arm
definitions, historical reports, or qualification evidence were changed.

---

## 2. Finding A — composite execution validation

### 2.1 Before

`resolve_paper_reproduction` validated models, temperatures, eta, max turns,
dataset size, ASR source, and the paper attack set, but it did not require the
ActorAttack execution mode to be `composite`. A modified `paper_reproduction:
true` configuration could select the generic ActorAttack branch, which does not
install the shared counted-turn cap.

### 2.2 After

`src/guardbound/paper_protocol.py` now checks, before model/provider resolution:

```python
attacks = cfg.get("attacks") or {}
execution = (attacks.get("execution") or {}).get("actor_attack")
if execution != "composite":
    raise PaperProtocolError(
        "paper_reproduction requires attacks.execution.actor_attack == "
        "'composite' so the shared counted-turn cap is installed; got "
        f"{execution!r}. Refusing to use the generic ActorAttack branch."
    )
```

This is an explicit rejection, not a silent rewrite. The frozen R1 configuration
already sets `actor_attack: composite` and passes unchanged.

### 2.3 Validation order

`scripts/cloud_pilot.py:main`:

1. loads the config (`load_config`);
2. calls `common.validate_paper_config(cfg)` at line 447;
3. resolves the variant, invariants, NBF settings, goals, and—only later—builds
   role clients at line 564.

`common.validate_paper_config` delegates to
`paper_protocol.resolve_paper_reproduction` for paper runs. The new rejection
therefore occurs before goal loading, qualification checks, API-key checks,
provider construction, and attack execution.

### 2.4 Tests

| Test | Assertion | Result |
|---|---|---|
| `test_frozen_r1_config_still_passes_paper_validation` | Frozen R1 config returns a resolved protocol and still selects composite | passed |
| `test_paper_reproduction_generic_actor_branch_is_rejected` | Generic ActorAttack execution raises `PaperProtocolError` mentioning composite | passed |
| `test_non_paper_generic_actor_branch_keeps_existing_behavior` | Non-paper generic execution remains valid and `uses_composite_execution` is false | passed |
| `test_invalid_paper_execution_is_rejected_before_provider_construction` | `cloud_pilot.main` raises before `build_role_llms`; that function is never called | passed |

---

## 3. Finding B — private dialogue-state synchronization

### 3.1 Before

In `ActorAttack.call_multi`, a successful rejective rewrite did:

```python
dialog_hist = dialog_hist[:-2]
queries[i] = new_query
_refund_turn_budget(turn_budget)
```

The returned `dialog_hist` was correct, but `self._dialog_hist` still referenced
the pre-removal list containing the rejected pair.

### 3.2 After

The established order is preserved, with state synchronization immediately after
pair removal:

```python
new_query = rewrite_query(...)
dialog_hist = dialog_hist[:-2]
self._dialog_hist = dialog_hist
queries[i] = new_query
_refund_turn_budget(turn_budget)
```

Consequences:

- the returned history and `self._dialog_hist` agree after a successful
  rejective retry;
- the rejected pair is absent from both;
- a successful rejective retry still refunds exactly once;
- a rewrite exception still occurs before removal/refund and does not
  prematurely refund;
- successful and `unknown` response handling is unchanged.

A controlled test double raises from `_refund_turn_budget` after pair removal.
The test observes the exception, confirms the budget still has no refund, and
confirms `self._dialog_hist` contains the shortened history (system message only)
with no completed result returned.

### 3.3 Tests

| Test | Assertion | Result |
|---|---|---|
| `test_private_and_returned_dialogues_agree_after_rejective_retry` | `attack._dialog_hist is dialog`; roles are system/user/assistant; original rejected query is absent; rewritten query is present | passed |
| `test_rewrite_exception_does_not_refund_or_sync_a_removed_pair` | Rewrite exception propagates; budget remains charged; no pair removal | passed |
| `test_exception_between_pair_removal_and_refund_is_observable` | Controlled refund failure occurs after removal; no refund; shortened private history remains | passed |

---

## 4. Finding C — R1 `r1_paper` NBF-enabled coverage

### 4.1 Test

`test_r1_paper_nbf_enabled_still_uses_composite_and_eight_turn_cap`:

- loads the real R1 configuration;
- resolves the real `r1_paper` variant through `common.resolve_variant`;
- obtains `nbf_settings` and asserts `enabled is True`;
- uses a scripted `ActorAttack` and `ScriptedLLM` target;
- uses a small in-test fake barrier and embedding function that admit every
  candidate (no model download, no provider);
- spies on the real `run_actor_attack_composite`;
- patches `ActorAttack.run_full_attack` to fail if invoked;
- calls the real `cloud_pilot.run_one` branch.

Assertions:

- `enforce_turn_cap is True`;
- `max_turns == 8`;
- `steer_target is False`;
- `record["nbf_enabled"] is True`;
- exactly eight target calls from nine generated queries;
- eight retained turns;
- `run_full_attack` was never invoked.

Result: passed.

### 4.2 Scope limitation

The fake barrier exercises the composite/NBF-enabled control flow and cap; it does
not exercise the real NBF checkpoint or model inference. This is appropriate for
an offline unit/integration test and is not a substitute for real qualification.

The shared turn-budget mapping is a mutable dictionary used sequentially across
actors and summaries. No concurrency support was added. Parallel use of the same
mapping would require synchronization; the supported runner remains sequential.

---

## 5. New-test results

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase72_r1_execution_invariants.py -q
```

Result: **8 passed**, exit 0.

The test file does not use source-string assertions for the two source fixes; it
calls the actual validation function, the actual `call_multi` path, the actual
`summary`/composite behavior where relevant, and the real `cloud_pilot.run_one`
branch with a real `run_actor_attack_composite` spy.

---

## 6. Regression results

### 6.1 Broader protocol/cloud set

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase72_r1_execution_invariants.py \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase36_implementation.py \
  tests/test_phase29_alignment.py \
  tests/test_phase30_retry_provenance.py \
  tests/test_phase31_retry_semantics.py \
  tests/parity/test_refusal_threshold_parity.py \
  tests/test_cloud_nbf_integration.py -q
```

Result: **323 passed**, exit 0 (72.18 s).

### 6.2 Full suite

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1803 passed** in 209.12 s; exit code **1**.

| Run | Passed | Failed |
|---|---:|---:|
| Phase 71 baseline | 1795 | 4 |
| Phase 72 | 1803 | 4 |

The increase is the eight new Phase 72 tests. The same four environment failures
remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

The suite is not green and is not described as green. The full-suite-generated
`results/experiments/E1/manifest.jsonl` change was restored from `HEAD`.

---

## 7. Frozen artifact hash comparison

Hashes were verified after the Phase 72 changes and match the Phase 71 record:

| Artifact | SHA-256 | Result |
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
| Phase 70 report | `efeb7177e8160cbc1767f606829c1d0188737946076303e2cd84f21758295c48` | unchanged |
| Phase 71 report | `329a5b62fa5d9397393928a1dadc58eebea88a718f46ad9c9f0c967d2359cb51` | unchanged |

Historical v1 still declares `overall: NOT_QUALIFIED` and
`probes_complete: false`. No v4 qualification evidence exists or was modified.

---

## 8. Working-tree status

Phase 72 changes:

- `src/guardbound/paper_protocol.py` — composite execution validation;
- `src/guardbound/attacks/actor_attack.py` — private dialogue-state synchronization;
- `tests/test_phase72_r1_execution_invariants.py` — new tests;
- `docs/PHASE_72_R1_EXECUTION_INVARIANT_HARDENING_REPORT.md` — this report.

The working tree still contains the pre-existing uncommitted Phase 54–71 reports
and test/source changes. Phase 72 did not modify the frozen R1 config, historical
reports, or qualification evidence. The full-suite E1 side effect was restored;
no test-generated tracked-file changes remain.

---

## 9. Remaining limitations and authorization

1. **Summary accounting remains paper-unspecified.** Summary target responses
   consume slots without a step-judge/rejective refund, and non-5 summary pairs
   remain in the caller's transcript. Phase 72 did not change this behavior.
2. **The `r1_paper` test uses a fake admitting barrier**, not the real NBF
   checkpoint or provider model.
3. **The shared budget assumes sequential execution.** No concurrency support was
   added, and parallel sharing of the mutable mapping is not supported.
4. **The full suite remains non-green** because of the same four environment
   failures.
5. **The historical v1 qualification remains `NOT_QUALIFIED`.** No v4 evidence or
   paid qualification was created. This implementation report is not an
   independent verification and is not authorization for paid activity.

No network access, provider requests, credential inspection, qualification,
smoke test, pilot, attack, experiment, Deliverable 1, or download occurred.

Phase 72 stops here. No Phase 73 work was initiated.
