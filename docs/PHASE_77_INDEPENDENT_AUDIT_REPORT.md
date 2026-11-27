# Phase 77 — Independent Audit of Phase 76 Attack Configuration Validation

**Date:** 2026-11-11  
**Scope:** Read-only offline audit of Phase 76  
**Verdict:** `PASS WITH NON-BLOCKING FINDINGS`

> This audit does not authorize paid qualification, provider calls, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.
> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence was created
> or modified.

---

## 1. Executive summary

Phase 76 correctly resolves the Phase 75 implementation findings:

- malformed `attacks.training_only` values now raise path-specific
  `PaperProtocolError`;
- non-string or empty `attacks.enabled` identifiers are rejected before
  normalization without `str()` coercion;
- non-mapping roots and malformed nested containers are controlled;
- valid and invalid configurations are not mutated by validation;
- malformed paper configurations are rejected before provider construction,
  API-key checks, qualification authorization, and attack execution;
- valid non-paper generic behavior and the frozen R1 configuration remain
  unchanged.

No P0, P1, or P2 defect was found. The remaining findings are P3 test-coverage
gaps: a few boundary cases confirmed independently by probes are not locked by
the Phase 76 test suite.

Final verdict: **`PASS WITH NON-BLOCKING FINDINGS`**.

---

## 2. Read-only audit declaration

I inspected source, tests, configuration, validation call paths, and frozen
evidence directly. I did not modify source files, tests, configurations,
checkpoints, datasets, historical evidence, or prior reports. The only file
added is this audit report.

---

## 3. Files and functions inspected

| Area | Files/functions |
|---|---|
| Attack validation | `src/guardbound/paper_protocol.py`: `_attacks_mapping`, `_enabled_attacks`, `_training_only`, `validate_paper_attack_set`, `resolve_paper_reproduction` |
| Validation call order | `scripts/cloud_pilot.py`: `main`, `run_one`; `scripts/_cloud_common.py`: `validate_paper_config`, `uses_composite_execution` |
| Alternate entries | `scripts/cloud_model_qualification.py`; `scripts/run_reproduction.py` |
| Tests | `tests/test_phase76_attack_config_validation.py`, `test_phase74_malformed_config_validation.py`, `test_phase72_r1_execution_invariants.py`, Phase 66–76 regressions |
| Frozen evidence | R1 config, HarmBench tasks, NBF checkpoints, runbook, historical qualification v1/usage/JSONL, reports 68–76 |

---

## 4. Independent verification of Phase 76 objectives

### 4.1 `attacks.training_only`

| Input | Observed behavior |
|---|---|
| Missing field, non-paper | Accepted; existing default preserved |
| Empty list, non-paper | Accepted; existing behavior preserved |
| Valid list of strings | Accepted |
| Integer | `PaperProtocolError`: `attacks.training_only` path |
| String | `PaperProtocolError`: `attacks.training_only` path |
| Null | `PaperProtocolError`: `attacks.training_only` path |
| List containing integer | `PaperProtocolError`: indexed `attacks.training_only[0]` path |
| List containing null | Same controlled indexed error |
| Empty string in list | `PaperProtocolError`: `attacks.training_only[0] must be a non-empty attack name` |
| Whitespace-only string in list | Same controlled indexed error |
| Missing/empty list for paper-main | Existing canonical `training_only` protocol error |
| Unknown string, non-paper | Accepted; existing non-paper behavior preserved |

The validation rejects malformed values without coercion or mutation.

### 4.2 `attacks.enabled`

| Input | Observed behavior |
|---|---|
| Valid names | Accepted |
| Normalized case/separator forms (`ACTOR_ATTACK`, `crescendo-paper`, `Opposite-Day`) | Accepted through existing normalization |
| Leading/trailing whitespace around a valid name | Accepted after stripping |
| Empty string | `PaperProtocolError`: `attacks.enabled` path |
| Whitespace-only string | Same controlled error |
| Integer identifier | `PaperProtocolError`: indexed `attacks.enabled` path |
| Null identifier | Same controlled indexed error |
| Mixed-type list | Controlled indexed error |
| Empty list | Controlled list error |
| Top-level `None`/integer container | Controlled list error |
| Unknown string | Existing unknown-attack `PaperProtocolError` |
| Incorrectly normalized `"ActorAttack"` | Existing unknown-attack error |

Type checking occurs before normalization; no invalid identifier is coerced with
`str()`.

### 4.3 Root and nested containers

| Input | Observed behavior |
|---|---|
| `None` root | `PaperProtocolError`: configuration root must be a mapping |
| String root | same controlled error |
| List root | same controlled error |
| Integer root | same controlled error |
| Valid mapping root | accepted |
| Non-mapping `attacks` | controlled `attacks must be a mapping` |
| Non-mapping `attacks.execution` | controlled execution mapping error |
| Invalid `actor_attack` | controlled `attacks.execution.actor_attack` error |

No raw `AttributeError`/`TypeError` was observed for these required cases.

### 4.4 Input non-mutation

The Phase 76 tests deep-compare valid and invalid configurations before and after
validation, including nested `attacks` and `execution` mappings. Independent
inspection confirms the validation helpers return new normalized values and do
not mutate caller-owned mappings or lists.

---

## 5. Validation-order and entry-point evidence

`scripts/cloud_pilot.py:main` calls
`common.validate_paper_config(cfg)` at line 447, before:

- variant and invariant setup;
- NBF/goal loading;
- qualification checks at line 540;
- API-key checks at line 549;
- role-client construction at line 564;
- `run_one`/attack execution.

The Phase 76 test patches `common.build_role_llms`, `common.require_api_key`,
`common.require_qualification`, and `cloud_pilot.run_one` to fail immediately if
called. A malformed `training_only` configuration raises `PaperProtocolError`
and none of those functions is called.

Alternate entries:

- `scripts/run_reproduction.py` explicitly rejects `paper_reproduction: true`
  and directs paper runs to `cloud_pilot`;
- `scripts/cloud_model_qualification.py` calls
  `common.validate_paper_config` before its role-client construction.

No supported entry point bypasses paper validation.

---

## 6. Non-paper compatibility

A non-paper config with `paper_main_evaluation: false` and
`attacks.execution.actor_attack: generic`:

- returns `None` from `validate_paper_config`;
- reports `uses_composite_execution(...) is False`;
- keeps missing/empty `training_only` legitimately accepted;
- retains existing case/separator normalization.

No non-paper config is forced into composite execution.

---

## 7. Frozen-artifact integrity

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
| Phase 75 report | `9d61952c259bc29e053f3d3401d041f0eb2c526d7d5b25426bab892e724958a2` | unchanged |
| Phase 76 report | `f41f1605a58d8114250fca8e7cb8dc82a4f372ffe0bd6a79107345583ba83a2e` | unchanged |

Historical v1 still declares `overall: NOT_QUALIFIED` and
`probes_complete: false`. No v4 evidence exists or was modified.

---

## 8. Tests executed and exact results

### 8.1 Phase 76/74/72

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase76_attack_config_validation.py \
  tests/test_phase74_malformed_config_validation.py \
  tests/test_phase72_r1_execution_invariants.py -q
```

Result: **55 passed**, exit 0. Phase 76 alone: **29 passed**.

### 8.2 Phase 70/68/66

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py -q
```

Result: **31 passed**, exit 0.

### 8.3 Protocol/cloud/NBF/parity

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

Result: **284 passed**, exit 0 (63.46 s).

### 8.4 Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1850 passed** in 181.59 s; exit code **1**.

| Run | Passed | Failed |
|---|---:|---:|
| Phase 76 baseline | 1850 | 4 |
| Phase 77 audit | 1850 | 4 |

The same four environment failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures appeared. The suite is not green. The full-suite-generated
`results/experiments/E1/manifest.jsonl` change was restored from `HEAD`.

---

## 9. Findings

### P0 — none

### P1 — none

### P2 — none

### P3-1 — Several boundary cases are probe-verified but not committed as tests

- **Severity:** P3
- **Location:** `tests/test_phase76_attack_config_validation.py`.
- **Evidence:** The test file covers the required main cases, but does not
  directly include:
  - top-level `enabled = None` or `enabled = 7`;
  - `training_only = [""]` or `["   "]`;
  - paper-config `training_only = []`;
  - a valid enabled name with leading/trailing whitespace;
  - non-paper unknown `training_only`.
- **Actual behavior:** Independent probes show all of these behave correctly:
  malformed values raise path-specific errors, normalized whitespace names pass,
  paper empty training-only uses the existing canonical error, and non-paper
  unknown training-only retains existing behavior.
- **Expected:** lock those boundaries in the suite.
- **Impact:** future regressions could escape CI.
- **Blocks R1 readiness:** No.
- **Recommended remediation:** add focused test cases, do not change semantics.

### P3-2 — Provider-order test instruments the main operations but not every alternate entry

- **Severity:** P3
- **Location:** `test_malformed_config_stops_before_provider_auth_or_attack`.
- **Evidence:** `cloud_pilot`’s provider, API key, qualification, and attack
  functions are instrumented. `cloud_model_qualification` and
  `run_reproduction` are source-traced, not independently mock-tested.
- **Expected:** optional entry-point-order tests for qualification and
  run-reproduction call paths.
- **Actual:** source paths show validation before provider/client work;
  `run_reproduction` rejects paper reproduction.
- **Impact:** no observed bypass; coverage is narrower than the full call graph.
- **Blocks R1 readiness:** No.
- **Recommended remediation:** add offline call-order tests for those entry
  points if they become supported paper entry points.

### P3-3 — Legacy summary and test-double limitations remain

- **Severity:** P3
- **Location:** Phase 72 summary behavior and `r1_paper` test.
- **Evidence:** Summary accounting remains paper-unspecified, and the
  `r1_paper` test uses a fake admitting barrier rather than checkpoint inference.
- **Expected:** preserve as explicitly documented limitations.
- **Actual:** unchanged by Phase 76.
- **Impact:** paper-comparability limitation, not a Phase 76 validation defect.
- **Blocks R1 readiness:** No.

---

## 10. Comparison with Phase 76 implementation claims

Confirmed:

- 29 new tests exist and pass;
- `training_only` malformed types are controlled;
- enabled identifiers are type-checked before normalization;
- roots and non-mutation are tested;
- provider/API-key/qualification/attack ordering is instrumented;
- frozen and non-paper behaviors are preserved;
- full-suite result is **1850 passed / 4 failed**.

The Phase 76 report’s main claims are accurate. Its limitations list is
consistent with the observed summary and fake-barrier constraints.

---

## 11. Remaining limitations

1. Summary accounting remains paper-unspecified and unchanged.
2. `r1_paper` test evidence uses a fake barrier, not real NBF checkpoint
   inference.
3. The shared budget assumes sequential execution.
4. The full suite remains non-green because of four environment-dependent
   failures.
5. A few validation boundary cases are confirmed by audit probes but not
   committed as regression tests.

---

## 12. Authorization statement

No network access, provider request, credential inspection, qualification,
smoke test, pilot, attack, experiment, Deliverable 1, or download occurred.
Historical qualification v1 remains `NOT_QUALIFIED`; no genuine v4 report exists.
This audit is not authorization for paid activity or experimental execution.

Phase 77 stops here. No Phase 78 or fix implementation was started.
