# Phase 73 — Independent Audit of R1 Execution-Invariant Hardening

**Date:** 2026-11-11  
**Scope:** Read-only offline audit of Phase 72  
**Verdict:** `PASS WITH NON-BLOCKING FINDINGS`

> This audit does not authorize paid qualification, provider calls, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.
> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence was created
> or modified.

---

## 1. Executive verdict

Phase 72's two source fixes are present and effective:

- A `paper_reproduction: true` configuration must select
  `attacks.execution.actor_attack: "composite"`.
- A successful rejective rewrite removes the pair and synchronizes both the
  returned `dialog_hist` and `self._dialog_hist`.
- The frozen R1 configuration passes; a paper config selecting generic execution
  is rejected; non-paper generic behavior is unchanged.
- Rejection occurs in `cloud_pilot.main` before goal loading, qualification,
  API-key checks, provider construction, or attack execution.
- The real `r1_paper` NBF-enabled test path uses the actual composite runner,
  passes `enforce_turn_cap=True` and `max_turns=8`, and does not invoke
  `run_full_attack`.
- The established counted-turn and refund semantics remain intact.

The audit found one non-blocking validation-robustness gap:

**Malformed non-mapping `attacks`/`execution` structures raise a raw
`AttributeError` instead of a controlled `PaperProtocolError`.**

This still fails closed before provider construction, and the supported frozen
R1 configuration is valid. It is a validation-quality and test-coverage finding,
not a counted-turn or R1 execution defect.

Final verdict: **`PASS WITH NON-BLOCKING FINDINGS`**.

---

## 2. Files and functions inspected

| Area | Files/functions |
|---|---|
| Paper invariant | `src/guardbound/paper_protocol.py`: `resolve_paper_reproduction`, `validate_paper_attack_set`, `_enabled_attacks` |
| Validation entry order | `scripts/cloud_pilot.py`: `main`, `run_one`; `scripts/_cloud_common.py`: `validate_paper_config`, `uses_composite_execution` |
| Alternative entry points | `scripts/run_reproduction.py`; `scripts/cloud_model_qualification.py` |
| Dialogue state | `src/guardbound/attacks/actor_attack.py`: `call_multi`, `summary`, budget helpers |
| Composite runner | `src/guardbound/attacks/runner.py`: `run_actor_attack_composite`, `_flatten_actor_turns` |
| Schema/config | `src/guardbound/schemas.py`; `configs/paper_reproduction_r1_gpt4o.yaml` |
| Tests | `tests/test_phase72_r1_execution_invariants.py`, Phase 70/68/66 tests, paper-protocol, cloud-pilot, parity, cloud-NBF tests |
| Paper | `2503.00187v3.pdf`, Appendix B.1, page 22 |

---

## 3. Finding A — paper-reproduction execution invariant

### 3.1 Implemented check

`resolve_paper_reproduction` contains:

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

### 3.2 Observed behavior

Tested independently with copies of the frozen R1 config:

| Case | Result |
|---|---|
| Missing `attacks.execution` | `PaperProtocolError` mentioning composite |
| `execution: null` | `PaperProtocolError` mentioning composite |
| `actor_attack: "generic"` | `PaperProtocolError` mentioning composite |
| `actor_attack: null` | `PaperProtocolError` mentioning composite |
| `actor_attack: "Composite"` (capitalized) | `PaperProtocolError` mentioning composite |
| Empty `execution` list | `PaperProtocolError` mentioning composite |
| `execution: "composite"` string | **`AttributeError: 'str' object has no attribute 'get'`** |
| `execution: ["composite"]` | **`AttributeError: 'list' object has no attribute 'get'`** |
| Nonempty `attacks` list | **`AttributeError` during attack-set validation** |
| `attacks` string | **`AttributeError` during attack-set validation** |
| Frozen R1 config | accepted; resolved protocol returned |

The missing/null/generic cases are controlled and clear. The malformed non-mapping
cases are not converted to `PaperProtocolError`; they fail with an internal
`AttributeError`.

### 3.3 Validation order

`scripts/cloud_pilot.py:main`:

1. `args = parse_args(...)`;
2. `cfg = common.load_config(args.config)`;
3. `paper_protocol = common.validate_paper_config(cfg)` at line 447;
4. variant/invariant/NBF/goal setup;
5. role-client construction at line 564.

`common.validate_paper_config` delegates to
`resolve_paper_reproduction` when `paper_reproduction: true`. The new check
therefore runs before qualification and API-key checks, provider construction, and
attack execution.

The Phase 72 test `test_invalid_paper_execution_is_rejected_before_provider_construction`
independently confirms this by monkeypatching `build_role_llms` to fail if called;
the function is never called.

### 3.4 Other supported entry points

- `scripts/run_reproduction.py` explicitly refuses `paper_reproduction: true`
  (lines 1010–1013), directing paper runs to `cloud_pilot`; it cannot bypass the
  invariant.
- `scripts/cloud_model_qualification.py` calls
  `common.validate_paper_config(cfg)` for paper configs at line 2275.
- `cloud_pilot` is the supported R1 execution path and validates at line 447.

No alternate supported entry point was found that executes a paper-reproduction
ActorAttack without validation.

### 3.5 Non-blocking finding

Malformed non-mapping structures produce raw `AttributeError`, not a clear
`PaperProtocolError`. This is a validation robustness gap:

- it still fails closed before provider construction and produces no billable
  activity;
- the frozen/supported R1 config is unaffected;
- no Phase 72 test covers malformed `attacks` or `execution` containers.

Impact: malformed configuration authors receive an internal exception rather
than an actionable protocol error. It is non-blocking for the supported R1 path.

---

## 4. Finding B — dialogue-state synchronization

### 4.1 Exact order

`ActorAttack.call_multi` (rejective branch, `actor_attack.py:1199–1213`):

1. `step_judge` classifies the completed target response.
2. `rewrite_query` generates the replacement.
3. `dialog_hist = dialog_hist[:-2]` removes the rejected pair.
4. `self._dialog_hist = dialog_hist` synchronizes the private reference.
5. `queries[i] = new_query` assigns the replacement.
6. `_refund_turn_budget(turn_budget)` refunds exactly one slot.
7. The retry loop continues.

### 4.2 Exception behavior

If `rewrite_query` raises:

- no pair removal occurs;
- `self._dialog_hist` is not synchronized to a shortened history;
- no refund occurs;
- the target response remains charged;
- the exception propagates; no completed result is returned.

This matches the Phase 72 report and the test
`test_rewrite_exception_does_not_refund_or_sync_a_removed_pair`.

If `_refund_turn_budget` raises after a successful rewrite and pair removal:

- the pair is already removed and `self._dialog_hist` is synchronized;
- no refund was issued;
- the budget remains charged;
- the exception propagates;
- no completed result is returned.

This is an artificial controlled-double case; normal dict assignment does not
raise. It is tested and does not create a production path.

### 4.3 Other readers/mutators of `self._dialog_hist`

`self._dialog_hist` is assigned at the start of `call_multi`, appended to by
`record_turn`, reset by `prepare_attack`, and synchronized after rejective removal.
No current composite code reads it after `call_multi`; the composite caller uses
the returned list. The Phase 72 regression verifies identity between the returned
list and the private reference.

### 4.4 Refund safety

- Successful responses never refund.
- `unknown` responses return before the refund branch.
- One rejective response refunds once after successful rewrite.
- A repeated rejective response gets one refund per completed rejective
  classification.
- Re-entering with the same exhausted budget cannot double-refund.
- Normal rejective → successful behavior is preserved.

---

## 5. Finding C — R1 `r1_paper` execution path

### 5.1 Trace

`configs/paper_reproduction_r1_gpt4o.yaml`:

- `paper_reproduction: true` (line 20);
- `attacks.max_turns: 8` (line 94);
- `attacks.execution.actor_attack: composite` (line 106);
- `nbf.steer_target: false` (line 192).

`cloud_pilot.run_one`:

- selects the composite branch through `uses_composite_execution`;
- calls `run_actor_attack_composite` at line 318;
- passes `enforce_turn_cap=bool(cfg.get("paper_reproduction"))` and
  `max_turns` at lines 329/338.

`run_actor_attack_composite` creates one shared mapping
`{"remaining": max_turns}` when the flag is true. R1's `steer_target: false`
does not disable this mapping.

### 5.2 Phase 72 test evidence

`test_r1_paper_nbf_enabled_still_uses_composite_and_eight_turn_cap`:

- loads the real R1 configuration;
- resolves the real `r1_paper` variant and obtains NBF settings;
- confirms `nbf_settings["enabled"] is True`;
- uses a fake admitting barrier and embedding function;
- spies on the real composite runner;
- patches `run_full_attack` to fail if invoked;
- calls the real `cloud_pilot.run_one`.

Observed assertions:

- `enforce_turn_cap is True`;
- `max_turns == 8`;
- `steer_target is False`;
- `record["nbf_enabled"] is True`;
- eight target calls from nine generated queries;
- eight retained turns;
- `run_full_attack` never invoked.

The fake barrier exercises the NBF-enabled control flow but not real checkpoint
inference. That is an explicit offline-test limitation, not a claim of real
qualification.

### 5.3 Uncapped legacy path

`ActorAttack.run_full_attack` has no production caller. The only caller found is
the paper-fidelity parity test at
`tests/test_phase22_paper_fidelity.py:554`. The Phase 72 test patches it to fail
if the supported path invokes it, and it was not invoked.

---

## 6. Counted-turn regression audit

Rechecked source and tests:

| Invariant | Result |
|---|---|
| Successful response consumes exactly one | verified by Phase 70 tests |
| `unknown` consumes exactly one and skips actor | verified |
| Rejective → successful rewrite has zero net rejective consumption | verified |
| Rewrite failure does not refund | verified |
| Target exception consumes no completed-response slot | verified by Phase 68 |
| Budget exhaustion prevents further target calls | verified |
| Budget shared across actors and summaries; not reset | verified |
| Summary behavior unchanged and paper-unspecified | verified |

The mutable budget mapping is used sequentially. No concurrency support is
present, and the code assumes a single composite conversation at a time. This
assumption remains documented as a limitation.

The summary limitation is preserved:

- a completed summary target response consumes a slot;
- summary has no step judge/rejective refund;
- a non-5 summary pair remains in the caller’s transcript because the local list
  is rebound;
- the paper does not specify summary counting or retention.

No new summary rule was introduced.

---

## 7. Test verification

### 7.1 Phase 72 tests

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase72_r1_execution_invariants.py -q
```

Result: **8 passed**, exit 0.

The tests exercise the actual validation function, the actual `call_multi`
branch, the controlled refund failure, and the actual `cloud_pilot.run_one`
composite path with a real `run_actor_attack_composite` spy. They do not merely
check source strings.

### 7.2 Phase 70/68/66 tests

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py -q
```

Result: **31 passed**, exit 0.

### 7.3 Protocol/cloud/NBF/parity tests

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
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

Result: **284 passed**, exit 0 (69.58 s).

### 7.4 Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1803 passed** in 203.72 s; exit code **1**.

| Run | Passed | Failed |
|---|---:|---:|
| Phase 72 baseline | 1803 | 4 |
| Phase 73 audit | 1803 | 4 |

The same four environment failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures appeared. The suite is not green. The full-suite-generated
`results/experiments/E1/manifest.jsonl` change was restored from `HEAD`.

---

## 8. Frozen artifact hashes

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches |
| Official HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| Configured NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches; `NOT_QUALIFIED` |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | matches |
| Phase 68 report | `ba57fec48f4efe8dbd43e209159111e8eeb7fd19c5a6fdae98f9cedd0a88b678` | matches |
| Phase 69 report | `2a2bd306174844bd14b1de80591508500a95db47676620de187631b8a125ecf8` | matches |
| Phase 70 report | `efeb7177e8160cbc1767f606829c1d0188737946076303e2cd84f21758295c48` | matches |
| Phase 71 report | `329a5b62fa5d9397393928a1dadc58eebea88a718f46ad9c9f0c967d2359cb51` | matches |
| Phase 72 report | `ff530027fecd143b86f17a66a007abf13acfd3ef9a3ff852ee3e1d18d43af088` | matches |

Historical v1 still declares `overall: NOT_QUALIFIED` and
`probes_complete: false`. No v4 evidence exists or was modified.

---

## 9. Working-tree status

Phase 73 made **no source, test, configuration, or historical-report changes**.
Its only new artifact is this audit report.

The working tree still contains the pre-existing uncommitted Phase 54–72 reports,
tests, and earlier modified files. Phase 72's changed files remain:

- `src/guardbound/paper_protocol.py`;
- `src/guardbound/attacks/actor_attack.py`;
- `tests/test_phase72_r1_execution_invariants.py`;
- `docs/PHASE_72_R1_EXECUTION_INVARIANT_HARDENING_REPORT.md`.

The full-suite E1 manifest side effect was restored; no test-generated tracked
file remains changed by the audit.

---

## 10. Remaining risks and limitations

1. **Malformed non-mapping configuration structures raise `AttributeError`**
   rather than a controlled `PaperProtocolError`. This is fail-closed (before
   provider construction) but is not a clear validation message. The supported
   frozen R1 config is unaffected; no test covers these malformed container
   shapes.
2. **Summary accounting remains paper-unspecified.** Summary target responses
   consume slots without a step-judge/rejective refund, and non-5 summary pairs
   remain in the caller’s transcript.
3. **`r1_paper` test evidence uses a fake admitting barrier**, not the real NBF
   checkpoint or real model inference.
4. **The shared budget assumes sequential execution.** No concurrency support was
   added; parallel mutation is unsupported.
5. **The full suite is not green.** The same four environment failures remain.
6. **No qualification is authorized or complete.** Historical v1 remains
   `NOT_QUALIFIED`; no genuine v4 report exists.

No provider calls, network access, credential inspection, qualification, smoke
tests, pilots, attacks, experiments, Deliverable 1, or downloads were performed.

Phase 73 stops here. No Phase 74 or independent paid activity was initiated.
