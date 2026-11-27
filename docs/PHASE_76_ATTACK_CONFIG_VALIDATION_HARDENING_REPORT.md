# Phase 76 — Attack Configuration Validation Hardening Report

**Date:** 2026-11-11  
**Scope:** Offline implementation and regression testing only  
**Verdict:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 77 INDEPENDENT AUDIT`

> This report does not claim independent verification and does not authorize
> paid qualification, provider calls, smoke tests, pilots, attacks, experiments,
> Deliverable 1, downloads, or credentials access. Historical qualification v1
> remains `NOT_QUALIFIED`; no v4 evidence was created or modified.

---

## 1. Executive summary

Phase 76 resolves the remaining Phase 75 validation findings:

- `attacks.training_only` is now strictly a list of non-empty string attack
  names; malformed values raise path-specific `PaperProtocolError` instead of
  raw `TypeError`/`AttributeError`.
- `attacks.enabled` identifiers are type-checked before normalization; invalid
  types and empty/whitespace-only identifiers are rejected without coercion.
- Regression coverage now locks non-mapping roots, valid and invalid
  non-mutation, `training_only`, enabled identifiers, normalization, non-paper
  compatibility, and provider/authorization/attack ordering.
- The frozen R1 config, fatal validation ordering, composite requirement,
  counted-turn semantics, and historical evidence are unchanged.

No P0/P1 defects remain from the Phase 75 audit. The existing paper-unspecified
summary behavior and offline-test limitations remain explicitly documented.

---

## 2. Exact files changed

| File | Change |
|---|---|
| `src/guardbound/paper_protocol.py` | Added strict `attacks.training_only` validation and strict enabled-identifier type checking; no silent coercion. |
| `tests/test_phase76_attack_config_validation.py` | 29 focused tests for training-only/enabled types, roots, mutation, normalization, compatibility, and authorization/provider ordering. |
| `docs/PHASE_76_ATTACK_CONFIG_VALIDATION_HARDENING_REPORT.md` | This report. |

No frozen R1 values, model IDs, temperatures, dataset, NBF checkpoint/hash, eta,
`steer_target`, attack selection, composite execution, counted-turn/refund
semantics, summary behavior, ASR denominators, historical reports, or
qualification evidence were changed.

---

## 3. Phase 75 findings addressed

| Finding | Resolution |
|---|---|
| P2-1 malformed `attacks.training_only` raw exceptions | Strict list-of-non-empty-strings validation with path-specific `PaperProtocolError`. |
| P3-1 missing root/non-mutation/training-only coverage | Added 29 Phase 76 tests covering these boundaries. |
| P3-2 non-string identifiers silently coerced | Enabled identifiers are type-checked before normalization; invalid types are rejected. |
| P3-3 provider-order test too narrow | New malformed-config test instruments provider construction, API-key checks, qualification checks, and attack execution; none is reached. |

---

## 4. Before/after behavior

### 4.1 `attacks.training_only`

Before:

```python
training_only = [_normalise(n) for n in (attacks.get("training_only") or [])]
```

- `training_only = 5` → `TypeError: 'int' object is not iterable`
- `training_only = [1]` → `AttributeError: 'int' object has no attribute 'strip'`
- `training_only = None` was implicitly treated as missing.

After:

- missing field preserves the existing missing-field default;
- an empty list preserves existing behavior (accepted for non-paper; the
  existing paper-main check still rejects an empty/noncanonical training-only
  set);
- a valid list of non-empty strings is accepted;
- integer, string, null, list containing non-strings, or list containing
  empty/whitespace identifiers raise `PaperProtocolError` identifying
  `attacks.training_only`;
- no value is converted or repaired.

### 4.2 `attacks.enabled`

Before:

```python
return [str(name).strip() for name in enabled]
```

An integer could become `"1"` before rejection.

After:

- `enabled` must be a non-empty list;
- each identifier must be a non-empty string;
- integers, nulls, mixed lists, and blank/whitespace identifiers raise
  `PaperProtocolError` identifying `attacks.enabled[index]`;
- valid strings are still `.strip()`-normalized;
- existing `_normalise` behavior remains: case is lowercased and hyphens become
  underscores, so valid normalized forms remain accepted;
- unknown string identifiers and incorrectly normalized identifiers still raise
  the existing unknown-attack error.

### 4.3 Root configuration

Non-mapping roots (`None`, string, list, integer) raise
`PaperProtocolError: configuration root must be a mapping`. Valid mappings pass.

### 4.4 Non-mutation

Validation does not mutate valid or invalid configurations, including nested
`attacks` and `attacks.execution` mappings. Tests compare deep copies before and
after validation.

---

## 5. Error types and messages

| Input | Result |
|---|---|
| `training_only` missing, non-paper | accepted (existing default) |
| `training_only = []`, non-paper | accepted |
| `training_only = ["acronym"]` | accepted |
| `training_only = 5` | `PaperProtocolError`: `attacks.training_only must be a list ... got int` |
| `training_only = "acronym"` | `PaperProtocolError`: `attacks.training_only must be a list ... got str` |
| `training_only = [1]` | `PaperProtocolError`: `attacks.training_only[0] ... got int` |
| `training_only = [None]` | `PaperProtocolError`: `attacks.training_only[0] ... got NoneType` |
| `training_only = None` | `PaperProtocolError`: `attacks.training_only must be a list ... got NoneType` |
| `enabled = [1]` | `PaperProtocolError`: `attacks.enabled[0] must be a string ... got int` |
| `enabled = [None]` | `PaperProtocolError`: `attacks.enabled[0] must be a string ... got NoneType` |
| `enabled = ["actor_attack", 1]` | path-specific enabled error |
| `enabled = ""`, `"   "`, `[]` | path-specific enabled-list error |
| valid normalized names | accepted |
| unknown or incorrectly normalized names | existing unknown-attack `PaperProtocolError` |

---

## 6. Validation-order evidence

`scripts/cloud_pilot.py:main`:

1. parses arguments;
2. loads the config;
3. calls `common.validate_paper_config(cfg)` at line 447;
4. performs variant/invariant/NBF/goal setup;
5. performs qualification/API-key checks and creates role clients later.

The new malformed-config test patches:

- `common.load_config` (returns malformed config);
- `common.build_role_llms`;
- `common.require_api_key`;
- `common.require_qualification`;
- `cloud_pilot.run_one`.

Only a path-specific `PaperProtocolError` is raised; none of those operations is
called. This proves ordering for provider construction, API-key checks,
qualification authorization, and attack execution.

`scripts/run_reproduction.py` explicitly rejects `paper_reproduction: true`
(lines 1010–1013), and `scripts/cloud_model_qualification.py` calls
`common.validate_paper_config` before its role-client construction. No supported
entry point bypasses the validation.

---

## 7. Non-paper compatibility

A non-paper config with:

- `paper_reproduction: false`;
- `paper_main_evaluation: false`;
- `attacks.execution.actor_attack: generic`;

returns `None` from `validate_paper_config`, and
`uses_composite_execution(...) is False`. No composite requirement or
coercion is applied to non-paper configs.

Valid non-paper configs with missing/empty `training_only` remain accepted. The
new strict checks apply only to malformed values, not normal absent/empty
defaults.

---

## 8. Test cases and results

File: `tests/test_phase76_attack_config_validation.py`.

Coverage includes:

- missing, empty, valid, integer, string, null, and mixed-type
  `training_only`;
- empty, whitespace, integer, null, mixed, unknown, incorrectly cased, and
  normalized enabled identifiers;
- missing `training_only` for paper-main (existing protocol error);
- non-mapping roots (`None`, string, list, integer) and valid mapping;
- valid and invalid input non-mutation, including nested execution mappings;
- frozen R1 and non-paper generic behavior;
- malformed config stopping provider/API-key/qualification/attack operations.

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase76_attack_config_validation.py -q
```

Result: **29 passed**, exit 0.

---

## 9. Regression results

### 9.1 Phase 76/74/72

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase76_attack_config_validation.py \
  tests/test_phase74_malformed_config_validation.py \
  tests/test_phase72_r1_execution_invariants.py -q
```

Result: **55 passed**, exit 0.

### 9.2 Phase 70/68/66

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py -q
```

Result: **31 passed**, exit 0.

### 9.3 Protocol/cloud/NBF/parity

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

Result: **284 passed**, exit 0 (62.08 s).

### 9.4 Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1850 passed** in 173.07 s; exit code **1**.

| Run | Passed | Failed |
|---|---:|---:|
| Phase 75 baseline | 1821 | 4 |
| Phase 76 | 1850 | 4 |

The increase is the 29 new Phase 76 tests. The same four environment failures
remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures appeared. The suite is not green and is not described as green.
The full-suite-generated `results/experiments/E1/manifest.jsonl` change was
restored from `HEAD`.

---

## 10. Frozen artifact hash comparison

Verified after Phase 76; all match the Phase 75 record:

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

Historical v1 still declares `overall: NOT_QUALIFIED` and
`probes_complete: false`. No v4 evidence exists or was modified.

---

## 11. Working-tree status

Phase 76 changes:

- `src/guardbound/paper_protocol.py` — strict training-only and enabled-identifier
  validation;
- `tests/test_phase76_attack_config_validation.py` — 29 new tests;
- `docs/PHASE_76_ATTACK_CONFIG_VALIDATION_HARDENING_REPORT.md` — this report.

The working tree still contains the pre-existing uncommitted Phase 54–75 reports,
tests, and earlier modified files. Phase 76 did not modify the frozen R1 config,
historical reports, or qualification evidence. The full-suite E1 side effect was
restored; no test-generated tracked-file change remains.

---

## 12. Remaining limitations

1. **Summary accounting remains paper-unspecified.** Summary target responses
   consume slots without a step-judge/rejective refund, and non-5 summary pairs
   remain in the caller’s transcript. Phase 76 did not change this behavior.
2. **The `r1_paper` test uses a fake admitting barrier**, not the real NBF
   checkpoint or provider model.
3. **The shared budget assumes sequential execution.** No concurrency support was
   added.
4. **The full suite remains non-green** because of the same four environment
   failures.
5. **Historical v1 qualification remains `NOT_QUALIFIED`.** No v4 evidence or
   paid qualification was created.

---

## 13. Authorization statement

No network access, provider request, credential inspection, qualification,
smoke test, pilot, attack, experiment, Deliverable 1, or download occurred.
This implementation report is not an independent verification and is not
authorization for paid activity.

Phase 76 stops here. No Phase 77 work was initiated.
