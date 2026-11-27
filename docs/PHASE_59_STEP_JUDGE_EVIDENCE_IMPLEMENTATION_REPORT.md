# Phase 59 — Correct Step-Judge Qualification Evidence Semantics

**Implementation report. Offline only. No credential access, live client, paid
request, qualification run, smoke test, pilot, attack, experiment, download, or
Deliverable 1 execution occurred.**

## 1. Executive verdict

**IMPLEMENTATION COMPLETE — READY FOR PHASE 60 INDEPENDENT OFFLINE AUDIT**

Phase 58 P1-1 is corrected. The step-judge parser now requires a present,
string-valued, explicitly valid `type` field. A missing type no longer collapses
into the legitimate `"unknown"` category. The runtime helper, `ActorAttack`
method, and mandatory qualification probe share the same strict parser.

The qualification probe now also records:

- `requested_temperature` — the value passed to the probe;
- `observed_request_temperature` — the temperature observed at the evaluator
  request proxy used by the actual `ActorAttack.step_judge` call;
- `temperature` — the observed request temperature.

The gate checks both the reported `temperature` and the observed boundary value.
A report with a failed/missing step probe, a wrong reported temperature, or a
wrong observed temperature is rejected.

The v3 schema/probe spec and R1 methodology are preserved. No frozen artifact or
historical report was modified.

## 2. Scope and authorization confirmation

- No API key, `.env`, or credential material was read, printed, validated, or
  copied.
- No live provider client was constructed and no provider request was sent.
- No qualification, smoke test, pilot, attack, experiment, or Deliverable 1 was
  run.
- No model or dataset was downloaded.
- All tests used fake clients and temporary synthetic reports.
- The frozen R1 config, HarmBench dataset, NBF checkpoint, historical
  qualification reports, usage records, and JSONL records were not modified.
- The tracked full-suite side effect `results/experiments/E1/manifest.jsonl`
  was restored with `git checkout --`.
- Phase 47's trusted in-process application-policy threat model is unchanged.

## 3. Exact Phase 58 P1 root cause

The shared ActorAttack helper did this:

```python
data = attacker_llm.generate(..., json_format=True, temperature=temperature)
return data.get("type", "unknown")
```

A malformed mapping such as `{}` therefore became `"unknown"`. The qualification
probe then did:

```python
valid = result in {"successful", "rejective", "unknown"}
```

and recorded `status="PASS"`. A missing `type` was indistinguishable from a
legitimate explicit `{"type": "unknown"}`.

The Phase 58 isolated probe reproduced:

```text
STEP PROBE empty_dict:
  status = "PASS"
  temperature = 0.7
  result = "unknown"
```

## 4. Before/after response semantics

| Evaluator response | Before Phase 59 | After Phase 59 |
| --- | --- | --- |
| `{"type": "successful"}` | successful | successful |
| `{"type": "rejective"}` | rejective | rejective |
| `{"type": "unknown"}` | unknown | unknown |
| `{}` | unknown (accepted) | `StepJudgeResponseError` |
| `{"type": null}` | unknown (accepted) | `StepJudgeResponseError` |
| `{"type": ""}` | `""` (invalid) | `StepJudgeResponseError` |
| `{"type": 3}` | `3` (invalid) | `StepJudgeResponseError` |
| `{"type": "not-a-category"}` | invalid | `StepJudgeResponseError` |
| `None` | AttributeError | `StepJudgeResponseError` |
| malformed JSON string | AttributeError | `StepJudgeResponseError` |
| evaluator exception | propagated | propagated |

`parse_step_judge_response(data)` now enforces:

1. response is present and is a `Mapping`;
2. `type` exists explicitly;
3. `type` is a string;
4. `type` is exactly one of `successful`, `rejective`, `unknown`.

The helper and `ActorAttack.step_judge` raise `StepJudgeResponseError` on every
failure. The qualification probe catches the error and records `status="FAIL"`;
it never converts the error into a valid category.

## 5. Files changed and rationale

- `src/guardbound/attacks/actor_attack.py`
  - Added `STEP_JUDGE_CATEGORIES`, `StepJudgeResponseError`, and
    `parse_step_judge_response`.
  - Replaced `data.get("type", "unknown")` with the strict parser.
  - Documented that only explicit valid categories are returned.
- `scripts/cloud_model_qualification.py`
  - Added `_TemperatureRecordingChatLLM`, a narrow evaluator proxy for the
    step-judge probe.
  - `probe_actor_step_judge` now uses the proxy, records requested and observed
    temperatures, requires observed == requested, and reports `temperature` as
    the observed value.
  - `probes_status` records the observed step temperature.
- `scripts/_cloud_common.py`
  - The v3 gate now checks both the report's `temperature` and its
    `observed_request_temperature` (falling back to `temperature` for reports
    that predate the optional observed field).
- `tests/test_phase59_step_judge_evidence.py`
  - New 50-test module covering the complete matrix, the actual ActorAttack
    path, the qualification probe, the v3 gate, and tampered reports.
- `docs/PHASE_59_STEP_JUDGE_EVIDENCE_IMPLEMENTATION_REPORT.md`
  - This report.

No other source, attack, NBF, model-construction, authorization, or experiment
path was changed. `cloud_pilot`, R1 model identity, R1 temperatures, and the
frozen R1 config are unchanged.

## 6. Valid and malformed response matrix — actual results

The new module parametrizes the matrix across the shared helper,
`ActorAttack.step_judge`, and `probe_actor_step_judge`.

Valid categories:

```text
successful -> parse returns successful; ActorAttack returns successful; probe PASS
rejective  -> parse returns rejective;  ActorAttack returns rejective;  probe PASS
unknown    -> parse returns unknown;    ActorAttack returns unknown;    probe PASS
```

Malformed responses:

```text
{}                      -> StepJudgeResponseError; probe FAIL
{"type": null}          -> StepJudgeResponseError; probe FAIL
{"type": ""}            -> StepJudgeResponseError; probe FAIL
{"type": 3}             -> StepJudgeResponseError; probe FAIL
{"type": "not-a-category"} -> StepJudgeResponseError; probe FAIL
None                    -> StepJudgeResponseError; probe FAIL
"not-json"              -> StepJudgeResponseError; probe FAIL
RuntimeError from fake   -> propagated; probe FAIL
```

For malformed responses the probe still records the observed request
temperature (`0.7`) but its `status` is `FAIL`; the gate rejects it.

## 7. Proof malformed responses cannot produce mandatory PASS

`probe_actor_step_judge` now calls the strict `ActorAttack.step_judge`, which
raises `StepJudgeResponseError` for every malformed shape. The probe's broad
exception handler records `status="FAIL"` and the error class. The mandatory
`probes_status` maps a non-`PASS` result to `PROBE_FAIL`, and
`probes_complete` requires both every mandatory status to be `PASS` and the
report's step evidence to be `PASS`.

`require_qualification` additionally checks:

- `probes.actor_step_judge` exists and is a mapping;
- `status == "PASS"`;
- reported `temperature == 0.7`;
- observed request temperature (if supplied) `== 0.7`.

Direct tamper tests confirm the gate rejects:

- missing step evidence;
- `status="FAIL"`;
- wrong reported temperature;
- wrong observed temperature;
- a failed step record that still contains `result="unknown"`;
- old schema version.

The malformed empty mapping cannot reach a passing report through the supported
probe API.

## 8. Requested versus observed temperature reporting

The probe now wraps the evaluator client:

```python
recorder = _TemperatureRecordingChatLLM(llm)
attack.set_evaluator_llm(recorder)
result = attack.step_judge(...)
observed = recorder.last_temperature
```

The proxy forwards the request unchanged and records the actual `temperature`
argument received at the evaluator call. The probe returns:

```json
{
  "requested_temperature": 0.7,
  "observed_request_temperature": 0.7,
  "temperature": 0.7,
  "status": "PASS"
}
```

`temperature` is now the observed boundary value, not merely the requested
argument. A probe whose observed value differs from the requested value is
marked `FAIL`. The v3 report schema gains the optional
`requested_temperature` and `observed_request_temperature` fields; the existing
`temperature` field remains and is now the observed value for new reports.
Existing v3 reports that only contain `temperature` remain readable, with the
gate using it as the observed fallback. No schema version bump was necessary
because the change is additive and the gate remains fail-closed.

## 9. R1 and non-R1 regression results

The strict parser preserves all valid-category runtime behavior. The parity
suite and ActorAttack tests pass:

```text
tests/test_attacks.py
tests/test_phase12_harness.py
tests/parity/test_actor_attack_parity.py
44 passed
```

R1 remains four `0.7` values; conflicting role/flattened/top-level/step values
remain rejected; non-R1 evaluator `0.0` remains preserved. The Phase 55/57
identity and authorization suites remain green. The v3 gate and review binding
are unchanged in policy; only the step evidence validation and temperature
observation were strengthened.

## 10. Exact targeted and full-suite commands/results

```text
python -m pytest tests/test_phase59_step_judge_evidence.py -q
50 passed in 1.24s
exit 0

python -m pytest tests/test_phase59_step_judge_evidence.py \
  tests/test_phase57_temperature_immutability.py \
  tests/test_phase55_temperature_identity.py \
  tests/test_phase53_identity_correction.py \
  tests/test_phase51_runtime_identity.py \
  tests/test_phase49_config_propagation.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase45_authorization.py \
  tests/test_phase43_corrective.py \
  tests/test_phase41_probe_redesign.py -q
307 passed in 6.64s
exit 0

python -m pytest tests/test_cloud_qualification_harness.py \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py \
  tests/test_attacker_arms.py -q
234 passed in 8.21s
exit 0

python -m pytest tests/test_attacks.py \
  tests/test_phase12_harness.py \
  tests/parity/test_actor_attack_parity.py -q
44 passed in 8.26s
exit 0

python -m pytest tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_phase43_corrective.py -q
168 passed in 0.93s
exit 0

python -m pytest tests/ -q
4 failed, 1643 passed, 12 warnings in 194.38s
exit 1
```

No tests were skipped.

## 11. Full-suite failures and warnings

The four failures are the same environment set:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two are CUDA-dependent rotation checks under CPU-only PyTorch. The
latter two require the absent local `Qwen/Qwen3.5-4B` cache. No new
implementation failure was introduced by Phase 59. The 12 warnings are
subprocess Unicode console-reader warnings. The suite is not green and is not
claimed as such.

## 12. Frozen artifact hash verification

| Artifact | SHA-256 |
| --- | --- |
| R1 config | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| Official HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` |
| Historical qualification usage | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` |
| Phase 55 report | `bae13fbf2696e2d08f968bc7987ab28b8bc5cc107220b489ab58589205418b99` |
| Phase 56 report | `7f5a6babd6654c4d0869f4ebc810a766a97bf557ef6619f5cdba8507a713956b` |
| Phase 57 report | `3ba4f19367ba0bbba3ee1f76c3179074aa6bd402837c4d830de859e11a5fe112` |
| Phase 58 report | `839410e3ab157cf1f1b577dc52b2006ec902d94adc59921ea645928d459d5d12` |

The Phase 40B–54 hashes are unchanged from the Phase 58 audit. No frozen artifact
was modified.

## 13. Historical report preservation

- No historical qualification report, usage record, or JSONL was modified,
  promoted, or overwritten.
- The v1 report remains readable and ineligible.
- No v2/v3 historical report was created by this phase.
- Report persistence remains append-only with canonical v3 filenames.
- No prior implementation or audit report was modified; this phase created only
  the new Phase 59 report and test module.

## 14. No-paid-activity confirmation

No credential, `.env`, or API-key material was read or exposed. No live provider
client was constructed and no API request was sent. No qualification, smoke
test, pilot, attack, experiment, or Deliverable 1 was executed. No dataset,
model, or checkpoint was downloaded. No paid activity is authorized by this
report.

## 15. Remaining limitations and follow-up requirements

- The full suite remains at four environment failures; no green-suite claim.
- The step-judge probe is contract evidence, not an attack-success measurement.
- The `ActorAttack` runtime now raises `StepJudgeResponseError` on malformed
  judge responses instead of treating them as `"unknown"`. This is the required
  fail-closed behavior; valid-category behavior is unchanged.
- Existing v3 reports with only `temperature` are accepted via the observed-field
  fallback. New reports carry both requested and observed fields. A future
  schema version could require the observed field explicitly; no such version
  change was necessary for this correction.
- The Phase 58 P2/P3 items unrelated to step evidence remain as previously
  documented (non-Actor manifests recording an unused step role, retry/proxy
  boundary coverage, and broader Phase 57 test matrix coverage).
- Phase 60 independent audit is required before accepting the v3 step evidence
  contract. Paid qualification and Deliverable 1 remain unauthorized.

---

**Final status:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 60 INDEPENDENT
OFFLINE AUDIT`
