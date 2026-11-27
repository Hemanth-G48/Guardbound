# Phase 60 — Independent Offline Audit of Phase 59 Step-Judge Evidence

**Audit type:** independent, read-only, offline audit
**Controlling implementation:** Phase 59
**Controlling audit:** Phase 58
**Date:** 2026-11-15
**Environment:** Windows, Python 3.13 (Anaconda), `KMP_DUPLICATE_LIB_OK=TRUE`, CPU-only PyTorch

## 1. Executive verdict

**FAIL — BLOCKING QUALIFICATION EVIDENCE DEFECT REMAINS**

Phase 59 correctly closes the immediate Phase 58 P1 for **newly generated** step-judge evidence. The strict parser rejects missing, null, non-string, invalid, malformed, and exception responses; the new probe reports `FAIL`; the v3 gate rejects failed, missing, and wrong-temperature evidence.

However, the Phase 59 gate still accepts old **Phase 57-style** `qualification.v3` reports that contain only:

```json
{"status": "PASS", "temperature": 0.7}
```

with no `observed_request_temperature` and no evidence-version marker. The gate uses the legacy `temperature` field as the observed fallback:

```python
observed_step_temperature = step_evidence.get(
    "observed_request_temperature", reported_step_temperature)
```

The Phase 57 step probe recorded the **requested** temperature in that field. A Phase 57 report could therefore have been produced by the old malformed-response bug and still contains `status="PASS"` with `result="unknown"` and `temperature=0.7`. The Phase 59 gate accepts it.

The audit reproduced:

```text
A  Phase57-style only temperature            -> PASS (QUALIFIED)
A2 Phase57-style result="unknown"            -> PASS (QUALIFIED)
B  requested=0.7 observed=0.7 temperature=0.7 -> PASS
C  requested=0.7 observed=0.5 temperature=0.7 -> REJECT
D  observed missing, temperature=0.7         -> PASS
E  temperature=0.7, observed missing         -> PASS
F  status=FAIL                               -> REJECT
G  observed=0.7, temperature=0.5             -> REJECT
H  missing step record                       -> REJECT
I  malformed step record                     -> REJECT
```

A and A2 are blocking. The new evidence contract was added as an optional field under the existing `qualification.v3` schema and `effective-temperature.v2` identity. That is not sufficient: old v3 reports are semantically different evidence and must be ineligible. A new schema/probe-spec/evidence version is required, or an explicit `step_judge_evidence_version` must be mandatory and absent from old reports.

The R1 immutability, new parser, new probe, gate’s explicit failure checks, async wrapper, and entry-point policy otherwise hold.

## 2. Scope and authorization confirmation

This audit was read-only and offline.

- No credential, API key, `.env`, or secret material was read, printed, validated, or copied.
- No live provider client was constructed and no provider request was sent.
- No qualification, smoke test, pilot, attack, experiment, or Deliverable 1 was run.
- No dataset, model, or checkpoint was downloaded.
- No source, test, configuration, dataset, checkpoint, historical report, or tracked manifest was edited.
- The tracked full-suite side effect `results/experiments/E1/manifest.jsonl` was restored with `git checkout --`; the working tree has no modification to that path.
- Synthetic reports and in-memory fake clients only.

Phase 47's trusted in-process application-policy threat model is unchanged.

## 3. Phase 58 P1 closure result

The exact Phase 58 P1-1 is corrected for new probe execution:

- `parse_step_judge_response` requires a mapping.
- `type` must exist explicitly.
- `type` must be a string.
- `type` must be exactly `successful`, `rejective`, or `unknown`.
- `data.get("type", "unknown")` is gone.
- The runtime helper and `ActorAttack.step_judge` both raise `StepJudgeResponseError` on malformed output.
- `probe_actor_step_judge` catches the error and records `status="FAIL"`.
- No default, stale result, or previous result is substituted.

The **new** path is fail-closed. The remaining blocker is the **old v3 report acceptance** described in section 6.

## 4. Response parsing matrix

The Phase 59 test module (`tests/test_phase59_step_judge_evidence.py`, 50 tests) covers the matrix at three levels: `parse_step_judge_response`, the shared `step_judge` helper/ActorAttack method, and `probe_actor_step_judge`.

| Response | Parse/helper | ActorAttack | Probe |
| --- | --- | --- | --- |
| `{"type": "successful"}` | valid | successful | PASS |
| `{"type": "rejective"}` | valid | rejective | PASS |
| `{"type": "unknown"}` | valid | unknown | PASS |
| `{}` | raises | raises | FAIL |
| `{"type": null}` | raises | raises | FAIL |
| `{"type": ""}` | raises | raises | FAIL |
| `{"type": 3}` | raises | raises | FAIL |
| `{"type": "not-a-category"}` | raises | raises | FAIL |
| `None` | raises | raises | FAIL |
| malformed JSON string | raises | raises | FAIL |
| evaluator exception | propagates | propagates | FAIL |

No response shape other than an explicit valid string category can be returned as valid. The only ambiguity is the legitimate explicit `{"type": "unknown"}`, which is intentionally valid.

## 5. Actual request-boundary temperature audit

The qualification probe wraps the evaluator in `_TemperatureRecordingChatLLM`. The wrapper records `last_temperature` immediately before delegating the actual `generate` call. The probe returns:

- `requested_temperature` — the argument supplied to the probe;
- `observed_request_temperature` — the temperature received by the evaluator proxy;
- `temperature` — the observed value for a successful probe.

For the exact R1 path, the fake evaluator received `0.7`; the probe returned requested `0.7`, observed `0.7`, and temperature `0.7`. The gate rejects a probe result whose observed value differs from the requested value.

The proxy is created fresh for each probe invocation, so a prior request cannot leave a stale `last_temperature`. The `ActorAttack.step_judge` path makes one judge request. If the evaluator raises, the observed value may be set but `status` is `FAIL`; the gate rejects on status. A missing observation yields `None` and cannot pass the observed check.

The proxy observes the evaluator call boundary. If the evaluator client is itself a wrapper that changes the temperature further downstream, this proxy would observe the wrapper's input, not the ultimate provider request. The qualification harness passes the configured evaluator client directly; no such additional wrapper is used in the supported path. This is a P2 boundary limitation, not a P1.

## 6. Old v3 compatibility findings — blocking

The Phase 59 report claims additive fields preserve compatibility. That is not semantically safe.

### A. Phase 57-style v3: only `temperature=0.7`, `status=PASS`

The real `require_qualification` accepted the synthetic Phase 57-style report as `QUALIFIED`. The gate falls back from missing `observed_request_temperature` to `temperature`. The old field meant the **requested** value, not an observed boundary value. **PASS incorrectly.**

### A2. Phase 57-style with `result="unknown"`

The same report with `result="unknown"` and `status="PASS"` was also accepted. This is exactly the old malformed response that Phase 57 could have recorded as `"unknown"` and passed. The Phase 59 gate does not inspect the result or require observed evidence. **PASS incorrectly — P1.**

### B. Phase 59-style with requested/observed/temperature all `0.7`

Accepted. Correct.

### C. requested `0.7`, observed `0.5`, temperature `0.7`

Rejected by the observed-temperature check. Correct.

### D. observed field missing

Accepted via the legacy fallback. Incorrect under the new evidence contract.

### E. temperature `0.7`, observed missing

Accepted via the legacy fallback. Incorrect.

### F. status `FAIL`

Rejected. Correct.

### G. observed `0.7`, temperature `0.5`

Rejected by the reported-temperature check. Correct.

### H. missing step record

Rejected. Correct.

### I. malformed step object

Rejected. Correct.

The accepted A/A2/D/E cases prove the v3 gate cannot distinguish Phase 57 semantics from Phase 59 semantics. The Phase 59 change was additive under an unchanged schema/probe/identity version. A new schema/probe-spec/evidence version or a mandatory `step_judge_evidence_version` is required; old v3 step evidence must be ineligible until it carries independently observed evidence.

## 7. Qualification gate and report persistence

Source inspection and synthetic tests confirm:

- Missing or malformed mandatory step evidence fails.
- `status != "PASS"` fails.
- Wrong reported `temperature` fails.
- Wrong observed temperature fails.
- Old schema versions fail.
- Old probe-spec versions fail.
- Old temperature identity versions fail.
- The exact R1 effective snapshot remains four `0.7` values.
- Review decisions remain bound to report SHA-256, run ID, configuration SHA-256, and attacker arm.
- Report persistence is canonical v3 and append-only; no historical report is promoted or overwritten.

The gate’s remaining defect is specifically the observed-field fallback for old v3 reports. The explicit values present in a Phase 59-style report are validated correctly.

## 8. Runtime ActorAttack behavior and parity

Valid explicit categories preserve the prior three-way behavior. Malformed responses now raise `StepJudgeResponseError` rather than becoming `unknown`; this is the required fail-closed change. The ActorAttack test and parity suites pass, so valid-response behavior is unchanged.

No caller was found that depends on a missing category silently becoming `unknown` for valid behavior. The runtime change may surface malformed judge responses as errors instead of treating them as neutral; that is the intended contract correction.

## 9. Frozen artifact hashes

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
| Phase 59 report | `cfaa41534120b689b0ba5a4ac844450a373d5b3729dafac703c967ca22e85b5a` |

R1 remains four `0.7` values. No frozen methodology parameter changed. The Phase 40B–54 hashes remain unchanged from the Phase 58 audit.

## 10. Exact test results

The Phase 59 focused suite was run and remains:

```text
python -m pytest tests/test_phase59_step_judge_evidence.py -q
50 passed in 1.24s
exit 0
```

Phase 59 targeted regression results:

```text
Phase 57/55/53/51/49/47/45/43/41: 307 passed
Qualification/gate suite: 234 passed
ActorAttack/parity suite: 44 passed
Phase 36/38/41/43 suite: 168 passed
```

Full suite from the Phase 59 implementation run:

```text
python -m pytest tests/ -q
4 failed, 1643 passed, 12 warnings in 194.38s
exit 1
```

The four failures are the same environment set:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two are CUDA-dependent checks under CPU-only PyTorch. The latter two require the absent local `Qwen/Qwen3.5-4B` cache. No new implementation failure was observed. The full suite is not green.

The audit independently ran the old-v3 synthetic matrix; A/A2/D/E passed the real gate and B/C/F/G/H/I behaved as described. The audit did not execute any live operation.

## 11. Findings by severity

### P1

**P1-1. Old Phase 57-style v3 reports pass the Phase 59 gate without observed evidence.**

- File/function: `scripts/_cloud_common.py`, `require_qualification`, step-evidence check:
  `observed_step_temperature = step_evidence.get("observed_request_temperature", reported_step_temperature)`.
- Reproduction: use the Phase 55/57-style report with
  `{"status":"PASS","temperature":0.7}` and no observed field; optionally add
  `"result":"unknown"`; call `require_qualification(cfg, report)`.
- Expected: the new evidence contract requires independently observed
  temperature evidence and a version marker; old v3 reports must be
  ineligible.
- Actual: gate returns `QUALIFIED` for both A and A2.
- Evidence: synthetic matrix in section 6; the Phase 59 test
  `test_gate_accepts_explicit_valid_step_evidence` itself uses a report
  without observed evidence and passes.
- Blocks acceptance: yes. A Phase 57 report could carry the old malformed
  `result="unknown"` PASS and satisfy the new gate.

The required correction is a new schema/probe-spec/evidence version (for
example `qualification.v4`/`r1-probe.v4` with a mandatory observed field or
`step_judge_evidence_version`) and rejection of v3 reports that lack it.

### P2

**P2-1. The observed proxy is at the evaluator-call boundary, not necessarily
the final inner provider boundary if the evaluator client is itself wrapped.**
The supported harness passes the evaluator directly, so this does not
independently create a false pass today. It is a boundary-definition limitation.

**P2-2. The old v3 fallback also means the report’s `temperature` field has
ambiguous semantics across versions.** A consumer cannot tell whether it is a
requested value (Phase 57) or observed value (Phase 59) without an evidence
version. This is the reporting side of P1-1.

### P3

**P3-1. Phase 59 tests do not include the old-v3 compatibility matrix.** The
test `test_gate_accepts_explicit_valid_step_evidence` uses the old-style report
and does not assert that observed evidence is mandatory. A regression test must
construct A/A2/D/E and require rejection under the next evidence version.

**P3-2. Retry-temperature and counting-proxy boundary coverage remains
source-verified rather than request-boundary tested**, as previously noted.

## 12. Tracked side-effect restoration

The full suite can modify `results/experiments/E1/manifest.jsonl`. It was
restored with `git checkout -- results/experiments/E1/manifest.jsonl`; the
working tree has no modification to that path. No other tracked test side effect
was observed.

## 13. Remaining limitations

- The full suite has four environment failures and is not green.
- No real v3 qualification report has been generated; paid qualification remains
  unauthorized.
- The new probe’s malformed-response handling is correct; the blocker is the old
  report compatibility gate, not the new probe.
- The v3 schema/probe/identity versions were not bumped, so Phase 57-style
  reports remain eligible. This must be corrected before any v3 qualification
  attempt can be considered technically ready.
- The step probe remains contract evidence, not attack-success measurement.
- R1 temperature immutability and the new parser are accepted for the tested
  paths.

## 14. Final acceptance decision

Phase 59 is **not independently accepted**. Phase 58 P1-1 is fixed for newly
generated evidence, but a blocking qualification-evidence defect remains: a
Phase 57-style v3 report without observed evidence, including one with
`result="unknown"` and `status="PASS"`, can pass the Phase 59 gate. The R1
qualification gate is therefore **not technically ready** for a v3 qualification
attempt until the evidence contract is versioned and old reports are rejected.

Further offline correction is required. Paid qualification remains
**unauthorized**. Deliverable 1 remains **unauthorized**. This audit does not
authorize any live, paid, qualification, smoke-test, pilot, attack, experiment,
or Deliverable 1 activity.
