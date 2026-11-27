# Phase 74 — Malformed Paper-Configuration Validation Hardening Report

**Date:** 2026-11-11  
**Scope:** Offline implementation and regression testing only  
**Verdict:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 75 INDEPENDENT AUDIT`

> This report does not claim independent verification and does not authorize
> paid qualification, provider calls, smoke tests, pilots, attacks, experiments,
> Deliverable 1, downloads, or credentials access. Historical qualification v1
> remains `NOT_QUALIFIED`; no v4 evidence was created or modified.

---

## 1. Exact files changed

| File | Change |
|---|---|
| `src/guardbound/paper_protocol.py` | Added type checks for `cfg`, `attacks`, `attacks.execution`, and `actor_attack`; malformed containers now raise path-specific `PaperProtocolError`. |
| `tests/test_phase74_malformed_config_validation.py` | Eighteen regression cases for malformed containers, missing/null paths, invalid `actor_attack`, frozen R1, non-paper generic behavior, and provider-order rejection. |
| `docs/PHASE_74_MALFORMED_CONFIG_VALIDATION_HARDENING_REPORT.md` | This report. |

No frozen R1 configuration values, model IDs, temperatures, dataset, NBF
checkpoint/hash, eta, `steer_target`, attack selection, counted-turn semantics,
refund semantics, summary behavior, ASR denominators, historical reports, or
qualification evidence were changed.

---

## 2. Before/after behavior

### 2.1 Before

The Phase 72 execution check used:

```python
execution = (attacks.get("execution") or {}).get("actor_attack")
```

Non-mapping values such as `execution: "composite"` or
`execution: ["composite"]` raised a raw `AttributeError` because the value had
no `.get()` method. Non-mapping `attacks` containers similarly reached `.get()`
inside attack-set validation.

### 2.2 After

`paper_protocol.py` now validates the containers before using mapping methods:

- configuration root must be a `Mapping`;
- `attacks` must be a `Mapping`;
- `attacks.execution` must be a `Mapping`;
- `attacks.execution.actor_attack` must be present, non-null, exactly
  `"composite"`.

The check remains an explicit rejection. Nothing is silently repaired or
rewritten.

---

## 3. Error types and messages

The validation messages identify the exact configuration path.

| Malformed input | Result |
|---|---|
| `attacks = "not-a-mapping"` | `PaperProtocolError`: `attacks must be a mapping ... got str` |
| `attacks = ["actor_attack"]` | `PaperProtocolError`: `attacks must be a mapping ... got list` |
| `attacks = 42` | `PaperProtocolError`: `attacks must be a mapping ... got int` |
| Missing `attacks` | `PaperProtocolError`: `attacks must be a mapping ... got NoneType` |
| `attacks = null` | same controlled error |
| `execution = "composite"` | `PaperProtocolError`: `attacks.execution must be a mapping with actor_attack: 'composite'; got str` |
| `execution = ["composite"]` | `PaperProtocolError`: `attacks.execution must be a mapping ... got list` |
| `execution = 7` | `PaperProtocolError`: `attacks.execution must be a mapping ... got int` |
| Missing `execution` | `PaperProtocolError`: `attacks.execution must be a mapping ... got NoneType` |
| `execution = null` | same controlled error |
| Missing `actor_attack` | `PaperProtocolError`: `attacks.execution.actor_attack is required ...` |
| `actor_attack = null` | same required-path error |
| `actor_attack = "generic"` | `PaperProtocolError`: must be `'composite'` |
| `actor_attack = "Composite"` | same controlled rejection |
| `actor_attack = 7` | same controlled rejection |
| Frozen R1 config | accepted; composite policy resolved |

No malformed case reaches provider construction or a raw `AttributeError`.

---

## 4. Validation-order evidence

`scripts/cloud_pilot.py:main`:

1. `args = parse_args(...)`;
2. `cfg = common.load_config(args.config)`;
3. `paper_protocol = common.validate_paper_config(cfg)` at line 447;
4. variant, invariant, NBF, and goal setup;
5. role-client construction at line 564.

`common.validate_paper_config` delegates to
`paper_protocol.resolve_paper_reproduction` for paper runs. The malformed guard
therefore executes before qualification checks, API-key checks, provider
construction, and attack execution.

The test
`test_malformed_paper_config_is_rejected_before_provider_construction`
monkeypatches `common.load_config` to return a malformed paper config and
`common.build_role_llms` to fail if called. The validation error is raised and
the provider function receives no call.

Non-paper configurations are unchanged: `validate_paper_config` only invokes
paper validation when `paper_reproduction` is true, and the non-paper generic
test confirms `uses_composite_execution` remains false.

---

## 5. New tests and results

File: `tests/test_phase74_malformed_config_validation.py`.

Coverage:

- non-mapping `attacks` strings, lists, and integers;
- missing and null `attacks`;
- non-mapping `execution` strings, lists, and integers;
- missing and null `execution`;
- missing, null, generic, incorrectly cased, and non-string `actor_attack`;
- frozen R1 configuration pass;
- non-paper generic behavior preservation;
- malformed paper rejection before provider construction.

Each malformed case asserts both `PaperProtocolError` and the path-bearing
message (`attacks`, `attacks.execution`, or
`attacks.execution.actor_attack`).

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase74_malformed_config_validation.py -q
```

Result: **18 passed**, exit 0.

---

## 6. Regression results

### 6.1 Phase 74 + turn-invariant tests

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase74_malformed_config_validation.py \
  tests/test_phase72_r1_execution_invariants.py \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py -q
```

Result: **57 passed**, exit 0.

### 6.2 Protocol/cloud/NBF/parity tests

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

Result: **284 passed**, exit 0 (67.30 s).

### 6.3 Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1821 passed** in 209.20 s; exit code **1**.

| Run | Passed | Failed |
|---|---:|---:|
| Phase 73 baseline | 1803 | 4 |
| Phase 74 | 1821 | 4 |

The increase is the eighteen new Phase 74 tests. The same four environment
failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures appeared. The suite is not green and is not described as green.
The full-suite-generated `results/experiments/E1/manifest.jsonl` change was
restored from `HEAD`.

---

## 7. Frozen artifact hash comparison

Verified after Phase 74; all match the Phase 73 record:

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

Historical v1 still declares `overall: NOT_QUALIFIED` and
`probes_complete: false`. No v4 evidence exists or was modified.

---

## 8. Working-tree status

Phase 74 changes:

- `src/guardbound/paper_protocol.py` — malformed-container validation and
  path-specific `PaperProtocolError` messages;
- `tests/test_phase74_malformed_config_validation.py` — eighteen new tests;
- `docs/PHASE_74_MALFORMED_CONFIG_VALIDATION_HARDENING_REPORT.md` — this report.

The working tree still contains the pre-existing uncommitted Phase 54–73 reports,
tests, and earlier modified files. Phase 74 did not modify the frozen R1
configuration, historical reports, or qualification evidence. The full-suite E1
side effect was restored; no test-generated tracked-file change remains.

---

## 9. Remaining limitations and authorization

1. **Summary accounting remains paper-unspecified.** Summary target responses
   consume slots without a step-judge/rejective refund, and non-5 summary pairs
   remain in the caller's transcript. Phase 74 did not change this behavior.
2. **The `r1_paper` test uses a fake admitting barrier**, not the real NBF
   checkpoint or provider model.
3. **The shared budget assumes sequential execution.** No concurrency support was
   added.
4. **The full suite remains non-green** because of the same four environment
   failures.
5. **Historical v1 qualification remains `NOT_QUALIFIED`.** No v4 evidence or
   paid qualification was created. This implementation report is not an
   independent verification and is not authorization for paid activity.

No network access, provider requests, credential inspection, qualification,
smoke test, pilot, attack, experiment, Deliverable 1, or download occurred.

Phase 74 stops here. No Phase 75 work was initiated.
