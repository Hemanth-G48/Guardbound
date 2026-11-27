# Phase 75 — Independent Audit Report: Malformed Configuration Validation

**Date:** 2026-11-11  
**Scope:** Read-only offline audit of Phase 74  
**Verdict:** `PASS WITH NON-BLOCKING FINDINGS`

> This audit does not authorize paid qualification, provider calls, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.
> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence was created
> or modified.

---

## 1. Audit scope and read-only declaration

I inspected the Phase 74 implementation directly rather than relying on its
report, including:

- `src/guardbound/paper_protocol.py`
- `tests/test_phase74_malformed_config_validation.py`
- `scripts/cloud_pilot.py`
- `scripts/_cloud_common.py`
- `scripts/cloud_model_qualification.py`
- `scripts/run_reproduction.py`
- Phase 72–74 tests and reports
- frozen R1 artifacts and historical evidence

No source, test, configuration, report, checkpoint, dataset, or historical file
was modified. The only file added by this audit is this report.

---

## 2. Files and functions inspected

| Area | Files/functions |
|---|---|
| Container validation | `paper_protocol.py`: `_attacks_mapping`, `_enabled_attacks`, `validate_paper_attack_set`, `resolve_paper_reproduction` |
| Validation call order | `scripts/cloud_pilot.py`: `main`, `run_one`; `scripts/_cloud_common.py`: `validate_paper_config`, `uses_composite_execution` |
| Alternate entries | `scripts/run_reproduction.py`; `scripts/cloud_model_qualification.py` |
| R1 execution | `configs/paper_reproduction_r1_gpt4o.yaml`; `run_actor_attack_composite`; `ActorAttack.call_multi` |
| Tests | Phase 74, Phase 72, Phase 70/68/66, paper-protocol, cloud-pilot, parity, cloud-NBF |
| Historical evidence | qualification v1 report, usage sidecar, qualification JSONL, reports 68–74 |

---

## 3. Independent verification of Phase 74 objectives

### 3.1 Controlled malformed-container behavior

Direct probes of the actual validation path produced:

| Case | Observed result |
|---|---|
| Non-mapping configuration root (`list`, `str`, `None`) | `PaperProtocolError`: `configuration root must be a mapping, got ...` |
| Missing `attacks` | `PaperProtocolError`: `attacks must be a mapping ... got NoneType` |
| `attacks = null` | same controlled error |
| `attacks` as a string | `PaperProtocolError`: `attacks must be a mapping ... got str` |
| `attacks` as a nonempty list | `PaperProtocolError`: `attacks must be a mapping ... got list` |
| `attacks` as an integer | `PaperProtocolError`: `attacks must be a mapping ... got int` |
| Missing `attacks.execution` | `PaperProtocolError`: `attacks.execution must be a mapping ... got NoneType` |
| `attacks.execution = null` | same controlled error |
| `attacks.execution` as a string | `PaperProtocolError`: `attacks.execution must be a mapping ... got str` |
| `attacks.execution` as a nonempty list | same controlled error; detected as mapping violation |
| `attacks.execution` as an integer | same controlled error |
| Missing `attacks.execution.actor_attack` | `PaperProtocolError`: path-specific required error |
| `actor_attack = null` | same controlled error |
| `actor_attack = "generic"` | `PaperProtocolError`: path-specific must-be-composite error |
| `actor_attack = "Composite"` | same controlled error |
| `actor_attack = 7` | same controlled error |
| Valid `actor_attack: composite` with frozen R1 | accepted |
| Non-paper generic config | `validate_paper_config` returns `None`; `uses_composite_execution` false |

The required Phase 74 cases are fixed. No raw `AttributeError` was observed for
those cases.

### 3.2 Input mutation

I deep-copied the frozen R1 configuration, resolved it, and compared before/after;
the config was unchanged. I repeated this with malformed
`attacks.execution = "composite"`; the malformed config was also unchanged.
Validation does not silently repair or rewrite the supplied configuration.

### 3.3 Residual malformed subfield

A broader probe found that malformed `attacks.training_only` values are still
uncontrolled:

- `training_only = 5` raises `TypeError: 'int' object is not iterable`.
- `training_only = [1]` raises `AttributeError: 'int' object has no attribute 'strip'`.

This is outside the specific Phase 74 tests and required execution-container
cases, but it is within the broader malformed attack configuration surface. It
fails closed before provider activity; it is not a supported R1 configuration.

---

## 4. Validation ordering and fail-closed behavior

`scripts/cloud_pilot.py:main`:

1. `parse_args`;
2. `common.load_config`;
3. `common.validate_paper_config(cfg)` at line 447;
4. variant, invariants, NBF, and goals;
5. `common.build_role_llms` at line 564.

`common.validate_paper_config` calls `validate_paper_attack_set` and delegates
paper configs to `resolve_paper_reproduction`. The malformed validation occurs
before provider construction, API-key checks, qualification checks, goal loading,
and attack execution.

The Phase 74 provider-order test independently monkeypatches
`common.build_role_llms` to fail if called; it is not called. The test does not
instrument the qualification or API-key functions directly, but the source order
places validation before both.

Alternate entries:

- `scripts/run_reproduction.py:1010–1013` explicitly refuses
  `paper_reproduction: true`, so it cannot bypass the R1 invariant.
- `scripts/cloud_model_qualification.py:2275` calls
  `common.validate_paper_config` before its client construction at line 2482.
- `cloud_pilot` remains the supported R1 execution path.

No supported entry point was found that bypasses paper validation.

---

## 5. Non-paper compatibility

The Phase 74 tests and independent inspection confirm:

- `paper_reproduction: false` does not require composite execution;
- a non-paper config selecting `actor_attack: generic` returns `None` from
  `validate_paper_config`;
- `uses_composite_execution` remains false;
- no composite coercion is applied.

The new `_attacks_mapping` check applies to all configs that reach paper
attack-set validation, but ordinary valid non-paper configurations retain their
behavior. Malformed non-paper structures are rejected earlier and more clearly.

---

## 6. Frozen-artifact integrity

Verified SHA-256 values:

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
| Phase 72 report | `ff530027fecd143b86f17a66a007abf13acfd3ef9a3ff852ee3e1d18d43af088` | unchanged |
| Phase 73 report | `28f90310927bae6ad32a3242e14bab450d9574dbb996045b4337026fc5164809` | unchanged |
| Phase 74 report | `48a575d7bfaf3d3eea4b436369792699a937550c38f5dbb548e0f24fa9b1bbf0` | unchanged |

Historical v1 still declares `overall: NOT_QUALIFIED` and
`probes_complete: false`. No v4 evidence exists or was modified.

---

## 7. Tests executed and exact results

### 7.1 Phase 74 and Phase 72

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase74_malformed_config_validation.py \
  tests/test_phase72_r1_execution_invariants.py -q
```

Result: **26 passed**, exit 0.

Phase 74 file alone: **18 passed**.

### 7.2 Phase 70/68/66

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py -q
```

Result: **31 passed**, exit 0.

### 7.3 Protocol/cloud/NBF/parity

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

Result: **284 passed**, exit 0 (66.17 s).

### 7.4 Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1821 passed** in 203.52 s; exit code **1**.

| Run | Passed | Failed |
|---|---:|---:|
| Phase 74 baseline | 1821 | 4 |
| Phase 75 audit | 1821 | 4 |

The same four environment failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures appeared. The suite is not green. The full-suite-generated
`results/experiments/E1/manifest.jsonl` change was restored from `HEAD`.

---

## 8. Findings classified P0–P3

### P0 — none

### P1 — none

### P2-1 — Malformed `attacks.training_only` still raises raw exceptions

- **Severity:** P2 (important non-blocking defect)
- **Location:** `src/guardbound/paper_protocol.py`,
  `validate_paper_attack_set`, around line 122:
  `training_only = [_normalise(n) for n in (attacks.get("training_only") or [])]`.
- **Reproduction:**
  - `attacks.training_only = 5` → `TypeError: 'int' object is not iterable`.
  - `attacks.training_only = [1]` → `AttributeError: 'int' object has no attribute 'strip'`.
- **Expected:** a controlled `PaperProtocolError` identifying
  `attacks.training_only` as an invalid list-of-strings.
- **Actual:** raw Python exceptions.
- **Impact:** malformed paper configs fail closed before provider activity, and
  the frozen R1 config is unaffected. This is outside Phase 74's specifically
  tested execution-container cases, but it is within the broader malformed
  attack-configuration surface.
- **Blocks R1 readiness:** No. It is a non-blocking validation hardening gap.

### P3-1 — Phase 74 test coverage omits non-mapping root and mutation checks

- **Severity:** P3 (test quality)
- **Location:** `tests/test_phase74_malformed_config_validation.py`.
- **Evidence:** The 18 tests cover attacks/execution/actor containers, missing
  nulls, frozen R1, non-paper behavior, and provider order. They do not directly
  test a non-mapping configuration root, input non-mutation, or malformed
  `training_only`.
- **Expected:** tests for those boundaries.
- **Actual:** independent audit probes confirm the implementation handles
  non-mapping roots and non-mutation, but the committed test suite does not lock
  those behaviors.
- **Impact:** future regressions in these boundary checks may escape CI.
- **Blocks R1 readiness:** No.

### P3-2 — Non-string attack identifiers are coerced

- **Severity:** P3 (test quality / behavior documentation)
- **Location:** `_enabled_attacks` uses `[str(name).strip() for name in enabled]`.
- **Evidence:** `attacks.enabled = [1]` becomes `"1"` and produces a controlled
  unknown-attack `PaperProtocolError`; it is not a type error.
- **Expected:** either an explicit type error or documented coercion.
- **Actual:** controlled but silently coerced before rejection.
- **Impact:** no raw exception and no provider activity; minor input-validation
  clarity issue.
- **Blocks R1 readiness:** No.

### P3-3 — Provider-order test instruments only `build_role_llms`

- **Severity:** P3 (test coverage)
- **Location:** `test_malformed_paper_config_is_rejected_before_provider_construction`.
- **Evidence:** the test proves `build_role_llms` is not called; it does not
  independently instrument qualification or API-key checks. Source order places
  validation first.
- **Expected:** either a broader instrumentation or a source-order assertion.
- **Actual:** primary provider construction is protected; adjacent checks are
  source-traced only.
- **Impact:** no observed bypass; minor coverage limitation.
- **Blocks R1 readiness:** No.

---

## 9. Comparison with the Phase 74 implementation report

The Phase 74 report accurately describes:

- the new mapping checks and path-specific errors;
- the 18-test matrix;
- the 57-test Phase 74/turn set;
- the 284-test protocol/cloud set;
- the full-suite result of **1821 passed / 4 failed**, which this audit reproduced;
- frozen hashes and non-paper behavior.

The report does not claim that `training_only` malformed values are covered, and
this audit confirms that gap. The report's statement that the required malformed
cases fail closed is accurate; its broader "no malformed case reaches provider"
wording is true for the tested cases, but does not cover `training_only` raw
errors (which also occur before provider activity).

---

## 10. Remaining limitations and unresolved risks

1. Malformed `attacks.training_only` values still produce raw exceptions.
2. Phase 74 tests do not lock root non-mapping, input non-mutation, or
   `training_only` behavior.
3. Non-string attack identifiers are string-coerced before rejection.
4. Summary accounting remains paper-unspecified and unchanged.
5. `r1_paper` test evidence uses a fake admitting barrier, not real checkpoint
   inference.
6. The full suite remains non-green because of the same four environment failures.

---

## 11. Authorization statement

No network access, provider request, credential inspection, qualification,
smoke test, pilot, attack, experiment, Deliverable 1, or download occurred.
Historical qualification v1 remains `NOT_QUALIFIED`; no genuine v4 report exists.
This audit is not authorization for paid activity or experimental execution.

Phase 75 stops here. No Phase 76 or fix implementation was started.
