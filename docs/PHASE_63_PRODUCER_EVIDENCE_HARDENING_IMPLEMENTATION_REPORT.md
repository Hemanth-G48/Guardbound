# Phase 63 — Producer-Side Qualification Evidence Hardening

**Date:** 2026-11-15  
**Task type:** Offline corrective implementation  
**Controlling implementation:** Phase 61  
**Controlling audit:** Phase 62  
**Status:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 64 INDEPENDENT OFFLINE AUDIT`

The Phase 62 P2/P3 findings are corrected. The producer now validates the
authoritative expected step-judge temperature, rejects non-finite and
out-of-range evidence, treats present-but-malformed records as failed rather
than unexecuted, rejects malformed qualification containers with
`QualificationError`, removes the duplicate temperature comparison, and uses
explicit v4 labels. `final_decision` now has an explicit decision-completeness
contract while preserving the local NBF gate’s local-only scope.

The v4 authorization contract remains unchanged. No R1 methodology, model ID,
prompt, temperature, NBF setting, dataset, checkpoint, or historical report was
modified. The full suite is not green: the same four local-environment failures
remain, with no new failure node IDs.

---

## 1. Executive verdict

**All Phase 62 findings addressed; no P0/P1 regression found.**

- P2-1 fixed: producer-side PASS now requires finite `[0.0, 2.0]` values,
  requested/observed/reported equality, the expected effective step-judge
  temperature, the exact evidence marker, a valid result category, and `PASS`.
- R1 still requires `0.7`; non-R1 uses the configured effective snapshot rather
  than a hardcoded R1 value.
- Malformed present evidence is `FAIL`; absent evidence remains
  `NOT_EXECUTED`. Neither can produce `probes_complete=true` or
  `final_decision=QUALIFIED`.
- Malformed `probes`, `configuration_under_qualification`, and
  `experiment_config` containers raise `QualificationError`, never an uncaught
  `AttributeError`.
- Stale v3 labels are corrected, including the `actor_step_judge.v4` sub-label.
- The duplicate temperature comparison is removed.
- `final_decision` requires all `DECISION_ROLES` by default; the local NBF gate
  explicitly requests only `local`. Missing decision evidence is
  `INSUFFICIENT_DATA`; explicit failure is `NOT_QUALIFIED`.

The full suite result is `4 failed, 1764 passed` (exit 1), with the same four
known local CUDA/model-cache failures. It is not reported as green.

---

## 2. Phase 62 findings addressed

### P2-1 — Producer evidence weaker than the authorization gate

Addressed in `scripts/cloud_model_qualification.py`:

- `_step_judge_evidence_complete(result, expected_temperature)` now enforces:
  1. result is a mapping;
  2. status is exactly `PASS`;
  3. evidence marker is exactly `observed-request.v1`;
  4. requested, observed, and reported fields exist;
  5. all three are numeric, not boolean;
  6. all three are finite;
  7. all three are in `[0.0, 2.0]`;
  8. requested, observed, and reported all equal each other;
  9. they also equal the authoritative expected temperature;
  10. the result is one of `successful`, `rejective`, `unknown`.
- `probes_status(..., expected_step_judge_temperature=...)` receives the
  expected value from the existing authoritative snapshot. It does not call a
  second temperature resolver.
- A present `actor_step_judge` value that is not a mapping is now `FAIL`, not
  `NOT_EXECUTED`. A missing key remains `NOT_EXECUTED`.
- The full qualification path passes
  `temperatures["actor_step_judge"]` from
  `common.effective_temperatures(cfg)`.
- The local NBF gate passes the same snapshot value even though its pre-paid
  probe set does not contain the step judge.

### P3-1 — Stale v3 labels

- `scripts/_cloud_common.py:962` help now says “QUALIFIED v4 report”.
- `scripts/_cloud_common.py:1087` docstring now says “current v4 report”.
- `scripts/cloud_model_qualification.py:123` per-probe sub-label is now
  `actor_step_judge.v4`.
- No fixture or test consumed the old `actor_step_judge.v3` label.
- Historical report contents were not changed.

### P3-2 — Malformed report containers

Added `_mapping_or_empty` in `scripts/_cloud_common.py:477-495` and applied it
to:

- `probes` (`require_qualification`, around line 684);
- `configuration_under_qualification` (around line 736);
- `experiment_config` (around line 768).

Behavior:

| Input | Result |
|---|---|
| Missing | normalized to `{}`; subsequent required evidence/identity check raises `QualificationError` |
| `null` | same as missing |
| Empty list | immediate `QualificationError` |
| Non-empty list | immediate `QualificationError` |
| String | immediate `QualificationError` |
| Integer | immediate `QualificationError` |
| Boolean | immediate `QualificationError` |
| Valid mapping | normal validation |

No uncaught `AttributeError` remains for these three containers. The helper does
not broadly catch arbitrary exceptions.

### P3-3 — Duplicate temperature comparison

Removed the second `recorded.get("temperatures") != expected["temperatures"]`
block. One authoritative comparison remains, preserving the existing error
message.

### `final_decision` review

- `DECISION_ROLES` is `("attacker", "target", "evaluator", "local")`.
- Callers:
  - the local NBF gate passes `local_decisions={"local": ...}` and now explicitly
    passes `required_decisions=(LOCAL_ROLE,)`;
  - the full qualification run builds every `DECISION_ROLES` entry and uses the
    default all-role contract;
  - Phase 26 tests were updated to use the explicit local contract.
- An empty decision mapping does not occur in a legitimate non-R1 workflow. The
  local gate is partial, not empty; it uses an explicit local-only contract.
- Selected contract:
  - missing decision role / empty mapping / malformed decision record →
    `INSUFFICIENT_DATA`;
  - explicitly failing decision or required probe → `NOT_QUALIFIED`;
  - missing required probe record → `NOT_QUALIFIED` (existing structural
    failure);
  - incomplete/non-PASS probe status → `INSUFFICIENT_DATA`.
- `final_decision` remains a pure verdict helper and is not the authorization
  boundary. `require_qualification` remains the independent gate.

---

## 3. Source files changed

| File | Change |
|---|---|
| `scripts/_cloud_common.py` | `_mapping_or_empty`; structural checks for three containers; duplicate comparison removed; v4 help/docstring labels. |
| `scripts/cloud_model_qualification.py` | `math` import; `actor_step_judge.v4`; strict expected-temperature evidence validation; malformed present record → `FAIL`; expected-temperature propagation from the effective snapshot; explicit `required_decisions` contract. |
| `tests/test_phase63_producer_evidence_hardening.py` | New 87-test Phase 63 suite. |
| `tests/test_phase26_qualification_gate.py` | Local `final_decision` calls use the explicit local decision contract. |
| `tests/test_phase41_probe_redesign.py` | Passes the expected `0.7` into the complete producer status path. |
| `tests/test_phase61_evidence_versioning.py` | Passes the expected `0.7` into producer-status tests. |
| `docs/PHASE_63_PRODUCER_EVIDENCE_HARDENING_IMPLEMENTATION_REPORT.md` | This report. |

No prior phase report was modified. No historical qualification report was
modified.

---

## 4. Producer-side temperature validation behavior

For a step evidence record to pass:

```json
{
  "status": "PASS",
  "step_judge_evidence_version": "observed-request.v1",
  "requested_temperature": 0.7,
  "observed_request_temperature": 0.7,
  "temperature": 0.7,
  "result": "unknown"
}
```

The expected temperature is not hardcoded inside the completeness predicate. It
is supplied from the effective snapshot:

- R1: `common.effective_temperatures(cfg)["actor_step_judge"] == 0.7`;
- non-R1: the configured value, including values other than `0.7`.

`probes_status` now reports:

- `PASS` only when the complete record and expected value agree;
- `FAIL` for a present malformed record;
- `NOT_EXECUTED` only when the `actor_step_judge` key is absent.

`probes_complete` therefore cannot be true from a malformed evidence record, and
`final_decision` cannot return `QUALIFIED` through the actual producer-derived
status path.

---

## 5. R1 and non-R1 compatibility

R1 remains:

| Role | Temperature |
|---|---:|
| attacker | 0.7 |
| target | 0.7 |
| evaluator | 0.7 |
| actor_step_judge | 0.7 |

R1 model IDs remain `gpt-4o-2024-08-06` for attacker, target, and evaluator.
R1 role-specific overrides remain rejected by the existing
`validate_r1_temperature_overrides` path.

Non-R1 behavior remains:

- evaluator `0.0` for the single-model legacy config;
- actor step judge `0.7` by default;
- a synthetic non-R1 config with `actor_step_judge_temperature=0.5` yields
  effective step `0.5` and accepts a complete `0.5` record only when the expected
  value is `0.5`; the same record fails under an expected `0.7`.

This demonstrates the producer uses the configured snapshot rather than the R1
constant.

---

## 6. Malformed-container behavior

All 21 malformed combinations (3 containers × 7 malformed forms) produced
`QualificationError` in the Phase 63 tests. No `AttributeError` escaped. The
three valid mappings continued to pass the gate.

The missing/`null` cases are normalized to `{}` intentionally, after which the
existing field-specific checks produce the `QualificationError` (missing step
evidence, missing identity fields, or missing experiment hash). The remaining
non-mapping types fail immediately with a structural `QualificationError`.

---

## 7. New tests

`tests/test_phase63_producer_evidence_hardening.py` contains 87 tests:

- **Temperature matrix:** every field (`requested`, `observed`, `reported`) with
  missing, `None`, `True`, `False`, `"0.7"`, `NaN`, `+Inf`, `-Inf`, `-0.1`,
  `2.1`, `0.5` under R1, and correct `0.7`.
- **Non-R1:** evaluator `0.0`, snapshot-derived step temperature, synthetic
  `0.5` compatibility.
- **Evidence structure:** missing/wrong marker, each missing field, invalid
  result, invalid status, malformed record types, absent record, valid explicit
  `unknown`.
- **Containers:** missing, `null`, empty list, non-empty list, string, integer,
  boolean, and valid mapping for all three containers.
- **`final_decision`:** all roles, one missing role, empty mapping, explicit
  failure, missing probe, incomplete probe, local partial contract, malformed
  decision record.
- **Version labels:** no stale v3 help/docstring phrases; `actor_step_judge.v4`;
  historical v3 remains ineligible.

Command and result:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest tests/test_phase63_producer_evidence_hardening.py -q
87 passed in 1.68s
exit 0
```

---

## 8. Regression test commands and results

### Phase 63 + qualification suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase63_producer_evidence_hardening.py \
  tests/test_phase61_evidence_versioning.py \
  tests/test_phase59_step_judge_evidence.py \
  tests/test_phase55_temperature_identity.py \
  tests/test_phase57_temperature_immutability.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_phase43_corrective.py \
  tests/test_cloud_qualification_harness.py -q
349 passed in 7.98s
exit 0
```

### Authorization, report, runtime identity, and ActorAttack parity

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py \
  tests/test_phase45_authorization.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase49_config_propagation.py \
  tests/test_phase51_runtime_identity.py \
  tests/test_phase53_identity_correction.py \
  tests/test_attacker_arms.py \
  tests/parity/test_actor_attack_parity.py -q
320 passed in 17.04s
exit 0
```

---

## 9. Full-suite result and failure analysis

```text
python -m pytest tests/ -q --tb=short
EXIT:1
4 failed, 1764 passed in 175.77s (0:02:55)
```

No warnings summary was printed in this full run. The pass count increased by
exactly 87, the number of new Phase 63 tests. The four failures are the same
four known local-environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
   - `assert 'empty_cache' in ['measure']`
   - cause: `torch.cuda.is_available()` is `False` (device count `0`), so
     `ModelManager.pre_run_check` skips the `empty_cache` sequence.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
   - `VRAMGuardError: per-run guard REFUSED OFF_acronym_018: free 4.04GB < 6.00GB`
   - cause: same no-CUDA path; the simulated `empty_cache` is not called, so the
     raw `4.04` value is never increased by the simulated cached blocks.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
   - `Qwen/Qwen3.5-4B` is not cached locally.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`
   - `Qwen/Qwen3.5-4B` not found on disk.

No test was changed to make these failures disappear. The suite is **not green**.
The tracked `results/experiments/E1/manifest.jsonl` side effect from the full
suite was restored with `git checkout -- results/experiments/E1/manifest.jsonl`;
it no longer appears in `git status`.

---

## 10. Frozen artifact hash verification

All values were recomputed after the implementation.

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | match |
| `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | match |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | match |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | match |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | match |

No frozen artifact or historical report was modified.

---

## 11. Offline/no-paid confirmation

No API key, `.env` file, credential, or provider account was read. No live
provider client was constructed and no provider request was made. No
qualification, smoke test, pilot, attack, experiment, Deliverable 1, model
download, or dataset download was run. Tests use synthetic reports and fake
clients only.

This report does not authorize paid activity.

---

## 12. Remaining limitations

1. The full suite is not green because of the four local CUDA/model-cache
   failures above. They are unchanged and outside Phase 63.
2. No real v4 qualification report was generated; the producer/gate behavior is
   tested synthetically.
3. `final_decision` remains a pure verdict helper, not an authorization boundary.
   The authorization gate `require_qualification` remains independent.
4. Historical v2/v3 reports are absent locally; v3 ineligibility remains tested
   synthetically and unchanged.
5. The per-probe sub-label is now v4, but historical reports retain their
   original v3 sub-label by design.

---

## 13. Recommendation for Phase 64

Phase 64 should independently audit:

- the strict expected-temperature propagation and all Phase 63 temperature
  matrix cases;
- R1 `0.7` and non-R1 snapshot-derived compatibility;
- present-malformed versus absent step-record behavior;
- malformed-container error classes for all three containers;
- the explicit `final_decision` decision-role contract and local partial path;
- the corrected version labels and absence of stale active v3 claims;
- the frozen hashes and historical-report preservation;
- the same four local full-suite failures and the unchanged pass/fail baseline.

Phase 64 must not run paid qualification, a pilot, attacks, experiments, or
Deliverable 1 without separate authorization.
