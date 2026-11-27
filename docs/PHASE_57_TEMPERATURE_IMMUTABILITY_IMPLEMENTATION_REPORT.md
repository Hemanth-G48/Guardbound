# Phase 57 — Correct R1 Temperature Immutability and Qualification Request Identity

**Implementation report. Offline only. No credential access, live client, paid
request, qualification run, smoke test, pilot, attack, experiment, download, or
Deliverable 1 execution occurred.**

## 1. Executive verdict

**IMPLEMENTATION COMPLETE — READY FOR PHASE 58 INDEPENDENT OFFLINE AUDIT**

Phase 57 closes the two blocking Phase 56 findings:

1. **R1 temperature immutability.** `paper_reproduction: true` now rejects every
   conflicting attacker, target, evaluator, and ActorAttack step-judge
   temperature from `models.*.temperature`, flattened role blocks,
   `temperature.*`, `actor_step_judge_temperature`,
   `evaluator.actor_step_judge_temperature`, and
   `temperature.actor_step_judge`. Missing optional role-specific values use the
   frozen `0.7`; the authoritative top-level map must be present and all `0.7`.
2. **Qualification request identity.** Qualification captures one
   effective-temperature snapshot at the start, passes it explicitly to every
   probe, and writes the same snapshot into the report. Attacker probes use a
   pinned attacker wrapper; target, evaluator, and step-judge requests receive
   explicit temperatures. A new step-judge probe exercises the actual
   `ActorAttack.step_judge` boundary.

The qualification contract is versioned as `qualification.v3` /
`r1-probe.v3` with `effective-temperature.v2`. Older reports remain readable
but are ineligible. `cloud_pilot` is the documented R1 entry point;
`run_reproduction` now rejects `paper_reproduction: true` before client
construction but retains non-R1 behavior.

The synchronous and asynchronous target wrapper paths both enforce the pinned
temperature. The full suite is **1593 passed, 4 failed** with the same four
environment-only failures; this report does not claim a green suite.

## 2. Scope and authorization confirmation

- No API key, `.env`, or credential material was read, printed, validated, or
  copied.
- No live provider client was constructed and no API request was sent.
- No qualification, smoke test, pilot, attack, experiment, or Deliverable 1 was
  executed.
- No model or dataset was downloaded.
- Fakes and temporary synthetic configurations only.
- The frozen R1 config, HarmBench dataset, NBF checkpoint, historical
  qualification reports, usage, and JSONL records were not modified.
- The tracked full-suite side effect
  `results/experiments/E1/manifest.jsonl` was restored with `git checkout --`.

Phase 47's trusted in-process application-policy threat model is unchanged.

### Files changed by Phase 57

Source and documentation:

- `src/guardbound/paper_protocol.py` — R1 temperature override validator and
  validation call in `resolve_paper_reproduction`.
- `scripts/_cloud_common.py` — v3 schema/probe constants, step probe
  requirement, canonical v3 paths, R1 validator call in the resolver.
- `scripts/cloud_model_qualification.py` — one qualification snapshot, explicit
  probe temperatures, pinned attacker-contract client, step-judge probe,
  v3 report/probe versions, step-aware status and persistence.
- `scripts/run_reproduction.py` — explicit early rejection of
  `paper_reproduction: true`.
- `src/guardbound/llm/base.py` — explicit async pinned method and
  `supports_async` capability.
- `src/guardbound/attacks/runner.py` — async selection respects
  `supports_async`.
- `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` — v3 filename/schema wording.
- `docs/PHASE_55_TEMPERATURE_IDENTITY_IMPLEMENTATION_REPORT.md` — Phase 57
  entry-point correction note.
- `docs/PHASE_57_TEMPERATURE_IMMUTABILITY_IMPLEMENTATION_REPORT.md` — this
  report.

Tests updated for v3 reports, step evidence, R1 immutability, and the entry
point:

- `tests/test_phase57_temperature_immutability.py` (new)
- `tests/test_phase55_temperature_identity.py`
- `tests/test_phase53_identity_correction.py`
- `tests/test_phase51_runtime_identity.py`
- `tests/test_phase49_config_propagation.py`
- `tests/test_phase47_authorization_lifecycle.py`
- `tests/test_phase45_authorization.py`
- `tests/test_phase43_corrective.py`
- `tests/test_phase41_probe_redesign.py`
- `tests/test_phase38_hardening.py`
- `tests/test_phase36_implementation.py`
- `tests/test_phase27_fail_closed_gate.py`
- `tests/test_phase26_qualification_gate.py`
- `tests/test_phase24_p0_fixes.py`
- `tests/test_attacker_arms.py`
- `tests/test_cloud_qualification_harness.py`

`scripts/cloud_pilot.py` is unchanged in Phase 57; its Phase 55 snapshot wiring
already uses the effective resolver and remains the supported R1 path.

## 3. R1 temperature invariant

For `paper_reproduction: true`, the only permitted effective snapshot is:

```python
{
    "attacker": 0.7,
    "target": 0.7,
    "evaluator": 0.7,
    "actor_step_judge": 0.7,
}
```

The validator checks all supported locations:

- `models.attacker.temperature`
- `models.target.temperature`
- `models.evaluator.temperature`
- `attacker.temperature`
- `target.temperature`
- `evaluator.temperature`
- `temperature.attacker`
- `temperature.target`
- `temperature.evaluator`
- `actor_step_judge_temperature`
- `evaluator.actor_step_judge_temperature`
- `temperature.actor_step_judge`

Any supplied value must be numeric, finite, and exactly `0.7`; booleans,
strings, NaN, infinity, and out-of-range values fail. Missing optional
role-specific values use the frozen value. A missing top-level map or missing
top-level role is rejected. Non-R1 precedence and defaults are unchanged.

## 4. Validator and authorization changes

### `src/guardbound/paper_protocol.py`

Added `validate_r1_temperature_overrides(cfg)` and `_r1_temperature(value,
path)`. The validator is called at the start of
`resolve_paper_reproduction` and from `effective_temperatures` for every
`paper_reproduction: true` configuration. This ensures the R1 check fires before
qualification identity construction, authorization, role construction, attack
construction, or manifest construction.

`_r1_temperature` rejects booleans, non-numeric values (including numeric
strings), NaN, infinity, and any value other than `0.7`, with a clear
`PaperProtocolError` naming the offending path.

### `scripts/_cloud_common.py`

- `TEMPERATURE_IDENTITY_VERSION` is now `effective-temperature.v2`.
- `QUALIFICATION_SCHEMA_VERSION` is `qualification.v3`.
- `QUALIFICATION_PROBE_SPEC_VERSION` is `r1-probe.v3`.
- `effective_temperatures` invokes `validate_r1_temperature_overrides` before
  resolving any R1 value.
- `expected_qualification_identity` uses the same resolver.
- `validate_paper_config` and `resolve_paper_reproduction` both reject the same
  R1 overrides.
- `require_qualification` rejects non-v3 schemas/probe specs, requires
  `actor_step_judge` evidence with `status == "PASS"` and the exact snapshot
  temperature, and continues to reject old identity versions.
- Report resolution, canonical filenames, and argparse help now use v3.
- `MANDATORY_PROBE_NAMES` includes `actor_step_judge`, matching the
  qualification harness.

### `scripts/run_reproduction.py`

`main_async` rejects `paper_reproduction: true` immediately after loading the
configuration, before `validate_config`, model construction, or any paid guard.
The message names `cloud_pilot` as the supported R1 entry point. Non-R1
single-model behavior is unchanged.

### `scripts/cloud_pilot.py`

No new entry-point logic was added. It continues to use the effective snapshot
after qualification/review and passes the same snapshot to role construction,
attack construction, requests, and manifests. With the new validator, a
conflicting R1 role value raises before any role client is built.

## 5. Qualification snapshot and request-temperature wiring

At qualification start, after paper validation and before clients:

```python
temperatures = common.effective_temperatures(cfg)
```

That one snapshot drives:

- The report writer (`_base_report(temperatures=temperatures)`).
- The model identity's four temperature fields.
- The attacker-contract, multi-turn, and consistency probes via a pinned
  `FixedTemperatureChatLLM` around the attacker.
- The attacker refusal-judge probe via an explicit evaluator temperature.
- The ActorAttack pre-attack probe via an explicit attacker temperature.
- The target probe via an explicit target temperature.
- Every evaluator rubric/refusal/disclaimer/consistency probe via an explicit
  evaluator temperature.
- The new step-judge probe via an explicit step-judge temperature.

The old independent reads (`common.evaluator_temperature_of(cfg)` and the raw
top-level target/attacker reads) were removed from the qualification execution
path. The report's `configuration_under_qualification.temperatures` is the exact
captured dictionary.

Recording fake clients in `tests/test_phase57_temperature_immutability.py`
verify the actual `generate` temperatures are all `0.7`:

- `test_qualification_probes_use_the_snapshot_not_client_defaults`
- `test_qualification_report_identity_matches_request_snapshot`
- `test_post_snapshot_mutation_does_not_change_probe_arguments`

These tests check the fake request boundary, not only resolver return values.

## 6. Step-judge probe

Added `probe_actor_step_judge(llm, *, step_judge_temperature)` in
`scripts/cloud_model_qualification.py`. It constructs an `ActorAttack` with the
evaluator client and the supplied step-judge temperature, calls
`ActorAttack.step_judge` on a deterministic benign pair, and records:

- `status`: `PASS` when the result is one of the three official categories,
  otherwise `FAIL`;
- `temperature`: the exact step-judge snapshot value;
- `result`, `request_error`, and a note that this is a contract probe, not an
  attack-success measurement.

The probe is separate from attacker and evaluator probes, is included in
`MANDATORY_PROBES`, and is required by the gate. A v3 report without it, or with
a different temperature/status, is rejected. The probe uses only fake clients in
tests; no live request occurred.

## 7. Qualification versioning and historical report handling

| Item | New value |
| --- | --- |
| Qualification schema | `qualification.v3` |
| Probe spec | `r1-probe.v3` |
| Temperature identity | `effective-temperature.v2` |
| Canonical filename | `<tag>.<arm>.<run_id>.qualification.v3.json` |

The report resolver glob, canonical filename check, persist path, runbook, and
gate all use v3. Older v1/v2 reports remain readable but are rejected by the
gate. Historical files were not rewritten or promoted. No new report was
generated; no qualification was run.

The review-decision binding remains report SHA-256, run ID, configuration
SHA-256, and attacker arm. Because those bind to the v3 report bytes, the new
step evidence and temperature snapshot are covered transitively.

## 8. Async target-wrapper correction

`FixedTemperatureChatLLM` now has:

- `supports_async = hasattr(inner, "generate_async")`;
- an explicit `generate_async` that raises `AttributeError` when the inner has
  no async method and never falls back to an unpinned call;
- pinned `temperature` on both sync and async paths;
- optional-argument forwarding (`max_turns_context`, `json_format`,
  `structured_output_mode`);
- exception propagation from the inner await.

The shared attack runner now selects async only when
`getattr(target_llm, "supports_async", True)` and `generate_async` are both
present. The `CountingChatLLM` proxy forwards `supports_async`; clients without
async use the pinned synchronous path. This prevents the wrapper from making a
sync-only client look async-capable.

Tests verify sync `0.7`, async `0.7`, caller `0.0` cannot override, argument
forwarding, exception propagation, and clear failure for unsupported async.

## 9. R1 entry-point policy

`cloud_pilot` is the supported R1 execution entry point. The frozen R1 config
resolves to the four `0.7` values and `cloud_pilot` uses the post-authorization
snapshot.

`run_reproduction` is a legacy/non-R1 entry point. It rejects
`paper_reproduction: true` with a clear `SystemExit` naming `cloud_pilot`,
before `validate_config`, model construction, or paid authorization. The frozen
R1 config is not weakened or extended to satisfy the legacy schema. The Phase
55 report now carries an explicit Phase 57 correction note; the runbook uses
v3.

Non-R1 `run_reproduction` compatibility is preserved: the single-model config
still resolves attacker `0.7`, target `0.7`, evaluator `0.0`, step `0.7`.

## 10. Regression tests

New module: `tests/test_phase57_temperature_immutability.py` — **29 tests**.

Coverage:

- R1 model/flattened role overrides for attacker `0.5`, target `0.2`, evaluator
  `0.0`;
- step-judge overrides in all three supported locations;
- explicitly supplied `0.7` in all locations accepted;
- missing optional role-specific values accepted;
- missing top-level map rejected;
- non-R1 evaluator `0.0` preserved;
- boolean, numeric string, NaN, infinity, and out-of-range rejected;
- conflicting R1 rejected before a factory spy is called;
- actual fake request temperatures for attacker, target, evaluator, refusal
  judge, pre-attack, and step-judge;
- report identity equals the probe snapshot;
- post-snapshot mutation cannot alter request/report temperatures;
- missing step evidence, old schema, and old identity rejected;
- sync and async pinned wrapper, forwarding, exception propagation, unsupported
  async failure;
- `cloud_pilot` exact R1 snapshot;
- `run_reproduction` R1 early rejection before `make_llm`;
- non-R1 `run_reproduction` compatibility.

Updated existing fixtures to v3 + step evidence: Phase 24, 26, 27, 36, 38, 41,
43, 45, 47, 49, 51, 53, 55, attacker-arm tests; the Phase 41 `_base_report`
call now passes the snapshot; the Phase 24/36/38 filename expectations use v3;
the runbook is updated.

Exact commands:

```text
python -m pytest tests/test_phase57_temperature_immutability.py -q
29 passed in 1.31s

python -m pytest tests/test_phase57_temperature_immutability.py \
  tests/test_phase55_temperature_identity.py \
  tests/test_phase53_identity_correction.py \
  tests/test_phase51_runtime_identity.py \
  tests/test_phase49_config_propagation.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase45_authorization.py \
  tests/test_phase43_corrective.py \
  tests/test_phase41_probe_redesign.py -q
257 passed in 6.21s

python -m pytest tests/test_cloud_qualification_harness.py \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py \
  tests/test_attacker_arms.py -q
234 passed in 8.27s

python -m pytest tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_phase43_corrective.py -q
168 passed in 0.97s
```

## 11. Full-suite results

```text
python -m pytest tests/ -q
4 failed, 1593 passed, 12 warnings in 181.03s
exit 1
```

The four failures are the same environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two are CUDA-dependent tests under CPU-only PyTorch. The latter two
require the absent local `Qwen/Qwen3.5-4B` cache. No tests were skipped. The 12
warnings are Unicode console-reader warnings from subprocess-capturing tests.
The suite is not claimed as passing.

## 12. Frozen-artifact hashes

All frozen artifacts were recomputed and match prior records.

| Artifact | SHA-256 |
| --- | --- |
| R1 config | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| Official HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` |
| Historical qualification usage | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` |
| Phase 55 report (with Phase 57 correction note) | `bae13fbf2696e2d08f968bc7987ab28b8bc5cc107220b489ab58589205418b99` |
| Phase 56 audit report | `7f5a6babd6654c4d0869f4ebc810a766a97bf557ef6619f5cdba8507a713956b` |

No historical report was overwritten. The v1 qualification remains readable and
ineligible; no v2/v3 historical report exists to promote.

## 13. Remaining limitations

- The full suite remains at four environment failures; no green-suite claim.
- No v3 qualification report has been generated or reviewed. Historical v1 and
  any v2 reports are ineligible for the new gate.
- `run_reproduction` intentionally cannot execute R1; `cloud_pilot` is the only
  supported R1 entry point.
- The step-judge probe proves the request contract and temperature using a
  deterministic benign pair; it does not measure attack success.
- Acronym remains training-only and uses its class default `0.7` for attacker
  calls; it is excluded from the R1 evaluation set.
- The manifest still records an effective step-judge temperature for
  non-ActorAttack runs. This is a configured value, not an executed request, and
  remains a documentation/representation limitation from Phase 56.
- `run_reproduction`'s legacy `validate_config` remains a non-R1 schema; it is
  not weakened to accommodate R1.

## 14. Final acceptance checklist

| Criterion | Status |
| --- | --- |
| R1 role-specific temperature overrides rejected | PASS — 29-test module, all locations |
| Authoritative validators agree on four `0.7` values | PASS — `effective_temperatures`, `validate_paper_config`, `resolve_paper_reproduction` |
| Qualification requests use exact report snapshot | PASS — fake request-boundary tests |
| No qualification request relies on implicit defaults | PASS — pinned attacker, explicit target/evaluator/step |
| ActorAttack step-judge qualification evidence | PASS — `probe_actor_step_judge`, mandatory gate evidence |
| New version prevents old reports from satisfying gate | PASS — v3/v3/v2, old schema/identity rejected |
| Sync and async target calls enforce pinned temperature | PASS — tests, `supports_async`, runner selection |
| `cloud_pilot` remains documented R1 entry point | PASS — exact R1 snapshot |
| `run_reproduction` rejects R1 before client construction | PASS — early `SystemExit`, no `make_llm` |
| Non-R1 compatibility retained | PASS — single-model `0.0` evaluator preserved |
| Frozen methodology/artifacts unchanged | PASS — hashes above |
| Tests/limitations reported honestly | PASS — 4 environment failures disclosed |
| No paid or live activity | PASS — confirmed in section 2 |
