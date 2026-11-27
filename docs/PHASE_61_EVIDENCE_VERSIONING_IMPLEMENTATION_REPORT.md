# Phase 61 — Evidence Versioning and Legacy Step-Judge Rejection

**Date:** 2026-11-15  
**Task type:** Offline corrective implementation  
**Controlling implementation:** Phase 59  
**Controlling audit:** Phase 60  
**Status:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 62 INDEPENDENT OFFLINE AUDIT`

The Phase 60 P1 defect is corrected. Qualification evidence is now explicitly
versioned as v4, the step-judge evidence marker is mandatory, and Phase 57-style
v3 reports are readable but ineligible. The Phase 61 tests exercise the real gate,
not a mock of it.

The full suite is **not green**: it exits 1 with the same four environment-dependent
failures recorded before Phase 61 (two VRAM/cache tests and two missing local-model
tests). The Phase 61 tests and the qualification/temperature regression suites pass.

---

## 1. Executive verdict

**The Phase 60 blocking finding is fixed.**

Phase 59 made `observed_request_temperature` optional while retaining
`qualification.v3` and `r1-probe.v3`. As a result, a Phase 57-style report such as:

```json
{
  "status": "PASS",
  "result": "unknown",
  "temperature": 0.7
}
```

could still pass the gate. Phase 61 replaces that contract with:

- `qualification.v4`
- `r1-probe.v4`
- `effective-temperature.v3`
- `step_judge_evidence_version: "observed-request.v1"`

The real `require_qualification` gate now rejects every legacy v3 report before
reading its step evidence, rejects a v4 report that omits the evidence marker or
observed temperature, and rejects inconsistent requested/observed/temperature
values. The producer-side `probes_status` also refuses to mark the step probe
`PASS` unless the complete v4 evidence is present.

**Scope confirmation:** this phase created no qualification report, constructed
no provider client, and made no API request. It does not authorize paid
qualification or Deliverable 1.

---

## 2. Phase 60 P1 root cause

Phase 59 correctly made the *new* step-judge response parser strict, but retained
the v3 report schema and made the observed temperature optional. The gate had this
fallback:

```python
observed_step_temperature = step_evidence.get(
    "observed_request_temperature", reported_step_temperature)
```

It also accepted `status == "PASS"` without checking an evidence-version marker.
Consequently:

- A v3 report containing only `{"status": "PASS", "temperature": 0.7}` passed.
- A v3 report containing `{"status": "PASS", "result": "unknown", "temperature": 0.7}`
  passed.
- A v3 report with all three temperature fields still looked equivalent to a v4
  report because there was no schema/probe/evidence version to distinguish them.
- `probes_status` marked the step probe `PASS` from `status` alone, so a
  hand-built status could feed `probes_complete` and `final_decision` without
  observed-request evidence.

The fix is not another optional field. It is a new immutable contract and an
explicit rejection of the old one.

---

## 3. Exact version identifiers

| Identifier | Value | Meaning |
|---|---|---|
| `QUALIFICATION_SCHEMA_VERSION` | `qualification.v4` | report schema and canonical filename |
| `QUALIFICATION_PROBE_SPEC_VERSION` | `r1-probe.v4` | probe specification |
| `TEMPERATURE_IDENTITY_VERSION` | `effective-temperature.v3` | effective-temperature identity |
| `STEP_JUDGE_EVIDENCE_VERSION` | `observed-request.v1` | mandatory step-judge evidence semantics |
| Canonical filename | `<tag>.<arm>.<run_id>.qualification.v4.json` | no v3 fallback |

These constants live in `scripts/_cloud_common.py` and are re-exported/used by
`scripts/cloud_model_qualification.py`. The v4 report writer uses the same
constants, so producer, persisted filename, resolver, and gate cannot drift.

`effective-temperature.v3` is intentionally bumped. A v4 envelope with the old
v2 temperature identity is rejected even if the new schema/probe/evidence
markers are present (matrix case P).

---

## 4. Files changed and rationale

| File | Change |
|---|---|
| `scripts/_cloud_common.py` | v4/v4/v3/v1 constants; strict mandatory step-evidence validation; v4 glob, resolver, canonical filename checks; no v3 fallback. |
| `scripts/cloud_model_qualification.py` | v4 report constants; `step_judge_evidence_version` in both probe outcomes; `_step_judge_evidence_complete`; `probes_status` now requires full evidence for `PASS`; uses the shared category constant. |
| `scripts/cloud_pilot.py` | Version references updated to v4; resolver behavior delegated to `_cloud_common`. |
| `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` | v4 filenames; mandatory observed-request fields; v3 ineligibility and no-migration note. |
| `tests/test_phase61_evidence_versioning.py` | New 34-test A–P and contract suite. |
| `tests/test_phase59_step_judge_evidence.py` | One assertion updated from the old “reported” wording to “temperature”; behavior unchanged and still rejects. |
| `tests/test_phase55_temperature_identity.py` and the Phase 24/26/27/36/38/41/43/45/47/49/51/53 fixtures | Synthetic reports advanced to v4 with the full observed-request evidence record. |

No R1 methodology, frozen configuration, ActorAttack prompt, category meaning,
or historical report was modified.

---

## 5. Mandatory v4 step-judge evidence contract

A passing v4 report must contain a mapping at
`probes.actor_step_judge` with at least:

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

The gate enforces all of the following:

1. The record exists and is a mapping.
2. `status` is exactly `"PASS"`.
3. `step_judge_evidence_version` is exactly `"observed-request.v1"`.
4. `requested_temperature`, `observed_request_temperature`, and `temperature` are
   present, finite, and in the existing temperature range `[0.0, 2.0]`.
5. `temperature == observed_request_temperature`.
6. `requested_temperature == observed_request_temperature`.
7. The observed value equals the expected R1 step-judge value, exactly `0.7`.
8. `result` is one of `successful`, `rejective`, `unknown`.
9. No missing field is filled by a legacy fallback.
10. `probe_status.actor_step_judge.status` is `PASS`.

For R1 the four effective temperatures remain attacker `0.7`, target `0.7`,
evaluator `0.7`, and actor step judge `0.7`. The expected identity also requires
the exact R1 model IDs and the frozen experiment-config hash.

A v4 **failure** record may contain the observed value (for diagnosis), but its
status is `FAIL` and it can never pass. An evaluator exception cannot be turned
into `PASS` merely because a temperature was observed before the exception.

---

## 6. Legacy v3 behavior

Historical v3 reports remain readable JSON. They are not interpreted as v4:

- `require_qualification` checks `schema_version` before the step evidence and
  rejects any value other than `qualification.v4`.
- `resolve_qualification_report` globs only
  `<tag>.<arm>.*.qualification.v4.json`; it does not consider v3 files and never
  falls back to an older v4 report when the newest v4 is invalid.
- Canonical filename validation requires the v4 suffix.
- No migration, promotion, rewrite, or silent overwrite exists.
- A v3 report with `status=PASS` and `result=unknown` remains ineligible.
- A v3 report with all three temperature fields remains ineligible.
- A v3 report with the new evidence marker inserted by hand is still ineligible
  because the schema and probe spec are v3.

The runbook now states this behavior explicitly.

---

## 7. Compatibility matrix A–P

All rows were run through the real `common.require_qualification` function with
synthetic reports and the real R1 config. “Accept” means the report reached
`overall == "QUALIFIED"` with every other identity/gate condition satisfied;
“Reject” means `QualificationError` was raised.

| Case | Constructed report | Required result | Phase 61 test | Result |
|---|---|---|---|---|
| A | Phase 57 v3, `status=PASS`, only `temperature=0.7` | Reject | `test_A_phase57_v3_only_temperature_is_rejected` | PASS |
| A2 | Phase 57 v3, `result=unknown`, `status=PASS` | Reject | `test_A2_phase57_v3_unknown_result_is_rejected` | PASS |
| A3 | Phase 57 v3 with all temperature fields | Reject | `test_A3_phase57_v3_all_temperature_fields_is_rejected` | PASS |
| B | Phase 59 v3 with observed field | Reject | `test_B_phase59_v3_observed_field_is_rejected` | PASS |
| C | v4, correct marker, all temperatures `0.7` | Accept | `test_C_v4_complete_evidence_is_accepted` | PASS |
| D | v4, observed temperature `0.5` | Reject | `test_D_v4_wrong_observed_temperature_is_rejected` | PASS |
| E | v4, observed temperature missing | Reject | `test_E_v4_missing_observed_temperature_is_rejected` | PASS |
| F | v4, evidence marker missing | Reject | `test_F_v4_missing_evidence_marker_is_rejected` | PASS |
| G | v4, wrong evidence marker | Reject | `test_G_v4_wrong_evidence_marker_is_rejected` | PASS |
| H | v4, `temperature` conflicts with observed | Reject | `test_H_v4_temperature_conflicts_with_observed_is_rejected` | PASS |
| I | v4, requested conflicts with observed | Reject | `test_I_v4_requested_conflicts_with_observed_is_rejected` | PASS |
| J | v4, status `FAIL` | Reject | `test_J_v4_failed_status_is_rejected` | PASS |
| K | v4, malformed step record | Reject | `test_K_v4_malformed_step_record_is_rejected` | PASS |
| L | v4, missing step record | Reject | `test_L_v4_missing_step_record_is_rejected` | PASS |
| M | v4, invalid result category | Reject | `test_M_v4_invalid_result_category_is_rejected` | PASS |
| N | v4, explicit valid `unknown` | Accept | `test_N_v4_explicit_unknown_result_is_accepted` | PASS |
| O | v4 filename, old schema/probe version, new evidence marker | Reject | `test_O_new_v4_envelope_with_old_schema_is_rejected` | PASS |
| P | v4 schema/probe, old temperature identity v2 | Reject | `test_P_new_schema_with_old_temperature_identity_is_rejected` | PASS |

Two additional guards passed:

- `test_v4_envelope_with_legacy_step_evidence_is_rejected` — a v4 envelope with
  only `status`, `temperature`, and `result` fails on the missing evidence
  marker.
- `test_v3_with_all_fields_remains_ineligible_even_if_gate_would_otherwise_pass` —
  a v3 report carrying every v4 field is still rejected by the schema.

### Proof that old v3 with `result="unknown"` is rejected

The schema check in `_cloud_common.py` occurs before the step-evidence block is
read. For a v3 report, `payload.get("schema_version")` is `qualification.v3`,
which is not `qualification.v4`, so the gate raises:

```text
unsupported qualification schema_version 'qualification.v3'
```

The step record is never examined, so `result="unknown"` cannot make the report
eligible. This was verified by cases A2/A3 and by the all-fields v3 test.

---

## 8. Producer, resolver, and gate consistency

### Producer

- `q.SCHEMA_VERSION` and `q.PROBE_SPEC_VERSION` are v4.
- `_base_report` writes `schema_version: qualification.v4`,
  `probe_spec_version: r1-probe.v4`, and
  `configuration_under_qualification.temperature_identity_version:
  effective-temperature.v3`.
- `_persist_report` writes only
  `<tag>.<arm>.<run_id>.qualification.v4.json` and refuses to overwrite an
  existing report.
- `probe_actor_step_judge` writes `step_judge_evidence_version` on both PASS and
  FAIL, plus `requested_temperature`, `observed_request_temperature`, and
  `temperature`.
- `_step_judge_evidence_complete` checks the marker, numeric values, equality of
  requested/observed/reported values, and the result category.
- `probes_status` marks the step probe `PASS` only when the status is `PASS` and
  `_step_judge_evidence_complete` is true. A status-only record becomes `FAIL`.
- `probes_complete` and `final_decision` consume those derived statuses; a
  missing or incomplete step record cannot yield `QUALIFIED`.

### Resolver and gate

- `qualification_report_glob` and `resolve_qualification_report` use only the v4
  pattern.
- `require_qualification` independently revalidates schema, probe spec, filename,
  run ID, model identity, temperature identity, four-temperature snapshot,
  review triggers, mandatory probe statuses, and the raw step evidence.
- A newer invalid v4 report is selected by the resolver and then rejected; the
  gate does not silently fall back to an older valid v4 report.
- A v3-only directory raises “no v4 qualification report matches”.

---

## 9. Review-decision binding

Review decisions remain bound to the exact report SHA-256, run ID, experiment
configuration SHA-256, and attacker arm. Phase 61 adds tests for each field:

- `test_review_decision_is_bound_to_each_report_identity` (four parameterized
  cases) passes.
- `test_old_report_decision_cannot_authorize_new_v4_report` passes: a decision
  carrying the old v3 report’s SHA-256 is rejected for the new v4 report even
  when run ID, config hash, and arm otherwise match.
- `test_matching_review_decision_is_accepted` passes.

No review-decision validation was weakened.

---

## 10. Requested-versus-observed temperature behavior

`probe_actor_step_judge`:

1. Wraps the evaluator in `_TemperatureRecordingChatLLM`.
2. Constructs a real `ActorAttack` with `step_judge_temperature=0.7`.
3. Sets the wrapped evaluator and calls `ActorAttack.step_judge`.
4. Reads `recorder.last_temperature`, which is captured at the evaluator
   `generate` boundary—not copied from the configured snapshot.
5. Returns `requested_temperature=0.7`,
   `observed_request_temperature=<recorded>`, and
   `temperature=<recorded>`.

If the evaluator raises after recording a temperature, the observed value is
preserved for diagnosis but the status is `FAIL`. The probe cannot return `PASS`
on an exception. The strict parser remains in force for `{}`, `null`, missing
`type`, empty/non-string `type`, invalid categories, malformed responses, and
unexpected response types.

Tests:

- `test_step_judge_probe_always_writes_observed_evidence`
- `test_qualification_probe_records_observed_temperature_separately`
- `test_qualification_probe_fails_on_evaluator_exception`
- the Phase 59 malformed-response matrix
- `test_probes_status_rejects_status_pass_without_full_evidence`
- `test_probes_status_accepts_complete_v4_evidence`

All pass.

---

## 11. R1 and non-R1 regression results

- R1 effective temperatures remain exactly:
  attacker `0.7`, target `0.7`, evaluator `0.7`, actor step judge `0.7`.
  `test_r1_effective_temperatures_are_all_paper_values` passes.
- Non-R1 single-model behavior remains evaluator `0.0` and step judge `0.7`;
  the Phase 55 tests pass. The v4 change does not convert non-R1 evaluator
  temperatures to `0.7`.
- R1 model roles remain `gpt-4o-2024-08-06`.
- No R1 role-specific override is accepted.
- The frozen R1 config hash is unchanged.

---

## 12. Test execution

All commands were run offline with fake/synthetic clients. The Windows OpenMP
duplicate-runtime abort requires `KMP_DUPLICATE_LIB_OK=TRUE`; without it the
process aborts with exit 3 before test collection. This is an environment
workaround, not a test result.

### New Phase 61 suite

```text
python -m pytest tests/test_phase61_evidence_versioning.py -q
34 passed
exit 0
```

### Phase 61 + Phase 59

```text
python -m pytest tests/test_phase61_evidence_versioning.py tests/test_phase59_step_judge_evidence.py -q
84 passed
exit 0
```

### Phase 59/55/57/41/43/harness after encoding repair

```text
python -m pytest tests/test_phase61_evidence_versioning.py \
  tests/test_phase59_step_judge_evidence.py \
  tests/test_phase55_temperature_identity.py \
  tests/test_phase57_temperature_immutability.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_phase43_corrective.py \
  tests/test_cloud_qualification_harness.py -q
262 passed
exit 0
```

The earlier Phase 59/55/57/41/43/harness subset (without the new Phase 61 file)
was 228 passed, exit 0.

### Authorization, report, and ActorAttack regressions

```text
python -m pytest \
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
320 passed
exit 0
```

### Full suite

```text
python -m pytest tests/ -q --tb=short
4 failed, 1677 passed in 162.40s (0:02:42)
exit 1
```

The four failures are the same environment-dependent nodes recorded before
Phase 61:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
   — `empty_cache` is absent from the observed order.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
   — free VRAM `4.04GB < 6.00GB`; `VRAMGuardError`.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
   — `Qwen/Qwen3.5-4B` is not cached locally.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`
   — `Qwen/Qwen3.5-4B` is not on disk.

The previously reported baseline was `4 failed, 1643 passed, 12 warnings`. The
first and final full runs after the v4 changes reported `4 failed, 1677 passed,
12 warnings` in 191.32s and `4 failed, 1677 passed` in 162.40s, respectively.
The failure node IDs were identical in both runs. The 34 additional passes are
exactly the new Phase 61 tests. The final run’s summary printed no warnings
count. The suite is **not green** and is not reported as green.

### Syntax and status checks

```text
python -m py_compile scripts/_cloud_common.py \
  scripts/cloud_model_qualification.py scripts/cloud_pilot.py \
  tests/test_phase55_temperature_identity.py \
  tests/test_phase61_evidence_versioning.py
exit 0
```

`git diff --check` reported no whitespace errors (only Git’s normal LF/CRLF
warnings). The tracked E1 manifest side effect created by the full suite was
restored with `git checkout -- results/experiments/E1/manifest.jsonl`; the file
no longer appears in `git status`.

---

## 13. Frozen artifact hashes

| Artifact | Path | SHA-256 | Result |
|---|---|---|---|
| R1 config | `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | match |
| Official HarmBench tasks | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | match (38,332 bytes) |
| NBF checkpoint | `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| Historical qualification v1 | `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | match |
| Historical usage sidecar | `results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl` | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | match |
| Historical qualification JSONL | `results/qualification/qualification.jsonl` | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | match |

`checkpoints/nbf_mpnet/models_best_nbf_released.pth` also matches the checkpoint
hash. `data/raw/harmbench/raw_data.jsonl` is a different local artifact
(`49bad492…`); the frozen `ac789…` identity is the official
`harmbench_tasks.json` path above, consistent with the Phase 41 runbook.

---

## 14. Historical report preservation

- The v1 qualification report, its usage sidecar, and `qualification.jsonl` are
  byte-identical to the frozen hashes above.
- No `*.qualification.v2.json` or `*.qualification.v3.json` artifacts exist in the
  repository (`glob **/*.qualification.v[23].json` returned no matches), so no v2
  or v3 report file was modified.
- Historical v3 behavior is covered by synthetic reports in the Phase 61 tests;
  those tests do not write into `results/qualification`.
- Prior phase reports under `docs/` were not edited. The runbook was updated for
  v4 and now states that v2/v3 reports are ineligible and not migrated.
- No old report was overwritten, promoted, or rewritten as v4.

---

## 15. Offline/no-paid confirmation

No API key, `.env` file, credential, or provider account was read. No live
provider client was constructed. No qualification, smoke test, pilot, attack,
experiment, model download, dataset download, or Deliverable 1 step was run.
The only network-capable code paths were not invoked; tests use fake or
synthetic clients. This report is not authorization for paid activity.

---

## 16. Remaining limitations and Phase 62 audit requirements

1. **Full suite is not green.** The four environment-dependent failures above
   remain. They are outside Phase 61 and were present in the pre-Phase-61
   baseline; Phase 62 must confirm they are unchanged rather than assume it.
2. **No actual v4 report exists yet.** Phase 61 tested the producer and gate with
   synthetic reports. The next R1 qualification run must produce a v4 report;
   that paid operation is not authorized here.
3. **Evidence is structural, not cryptographically signed.** The gate cannot
   trust `status` alone, but a hand-built report that supplies every v4 field
   can still be semantically valid. This is consistent with the Phase 47 trusted
   in-process application-policy threat model. If Phase 62 requires
   tamper-evidence against a malicious report author, it must add a signed
   report digest or equivalent; that is a new requirement, not part of Phase 61.
4. **Historical v2/v3 files are absent locally.** Ineligibility is enforced by
   schema and resolver behavior and tested synthetically; there was no local v2
   or v3 artifact to preserve.
5. **The runbook is documentation, not an authorization.** It now describes v4,
   but it still authorizes nothing.

Phase 62 should independently:

- verify the v4 constants and reject old v3 reports, including `result=unknown`;
- run the A–P matrix against the real gate;
- inspect `_base_report`, `_persist_report`, `probe_actor_step_judge`, and
  `probes_status` for producer-side completeness;
- confirm the resolver ignores v3 and does not fall back from a newer invalid v4;
- recheck review-decision binding to report hash, run ID, config hash, and arm;
- re-run the full suite and report the same four environment failures honestly;
- re-verify the frozen hashes above; and
- confirm no paid activity occurred.
