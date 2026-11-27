# Phase 64 — Independent Offline Audit of Phase 63 Producer-Side Evidence Hardening

**Date:** 2026-11-15  
**Controlling implementation:** Phase 63  
**Controlling prior audit:** Phase 62  
**Audit mode:** Read-only source and test audit plus synthetic/fake-client checks  
**Verdict:** `PASS — PHASE 63 VERIFIED`

The Phase 63 corrections are present in the current working tree and behave as
reported. The producer now rejects non-finite, out-of-range, boolean, and
inconsistent step-judge evidence; the expected temperature is sourced from the
authoritative effective-temperature snapshot; malformed present evidence is
`FAIL`; malformed report containers raise `QualificationError`; stale v3 labels
are corrected; and the duplicate temperature comparison is gone. The Phase 61
v4 authorization boundary remains intact.

No P0, P1, P2, or P3 defect was found in the Phase 63 implementation. The full
suite is not green: it has the same four local CUDA/model-cache failures, with no
new failure node IDs.

---

## 1. Scope and offline-safety confirmation

This audit did not:

- read or print API keys, `.env` files, credentials, or provider account data;
- construct a live provider client;
- make a paid or free provider request;
- run qualification, smoke tests, pilots, attacks, experiments, or Deliverable 1;
- run ActorAttack, Crescendo, Opposite-day, or Acronym;
- download a model, dataset, or checkpoint;
- modify implementation code, configuration, prompts, datasets, checkpoints,
  tests, historical reports, or the Phase 63 report.

The audit used local source inspection, existing offline tests, synthetic reports
under the session scratchpad, and fake clients. It did not write synthetic
reports into `results/qualification`.

The only repository file added by this audit is this report.

---

## 2. Phase 63 finding-by-finding verification

| Phase 62 finding | Required correction | Independent result |
|---|---|---|
| **P2-1** producer validation weaker than the gate | Enforce mapping, `PASS`, marker, three numeric non-boolean fields, finite `[0.0, 2.0]`, equality, expected snapshot temperature, valid result category | **Verified fixed** |
| **P3-1** stale v3 labels | v4 help/docstring; `actor_step_judge.v4`; historical v3 retained | **Verified fixed** |
| **P3-2** malformed containers raise `AttributeError` | Explicit mapping checks for `probes`, `configuration_under_qualification`, `experiment_config` | **Verified fixed** |
| **P3-3** duplicate temperature comparison | One authoritative comparison | **Verified fixed** |
| **`final_decision`** empty mapping could be `QUALIFIED` | Establish and test an explicit decision-role contract | **Verified fixed with explicit local partial contract** |

No finding is contradicted by the actual repository state.

---

## 3. Exact version constants and active labels

Independent source import produced:

```text
QUALIFICATION_SCHEMA_VERSION                 = qualification.v4
QUALIFICATION_PROBE_SPEC_VERSION             = r1-probe.v4
TEMPERATURE_IDENTITY_VERSION                 = effective-temperature.v3
STEP_JUDGE_EVIDENCE_VERSION                  = observed-request.v1
PROBE_SPECS["actor_step_judge"]              = actor_step_judge.v4
```

Source references:

- `scripts/_cloud_common.py:209-211` — v4/v4/evidence marker.
- `scripts/_cloud_common.py:295` — `effective-temperature.v3`.
- `scripts/_cloud_common.py:426-428` — v4 resolver glob.
- `scripts/_cloud_common.py:460` — v4-only resolver pattern.
- `scripts/_cloud_common.py:558-568` — canonical v4 filename and run-ID
  consistency.
- `scripts/_cloud_common.py:684, 736, 768` — structural mapping helpers.
- `scripts/cloud_model_qualification.py:101-102` — producer v4 constants.
- `scripts/cloud_model_qualification.py:123` — `actor_step_judge.v4`.
- `scripts/cloud_model_qualification.py:2143` — canonical v4 persistence suffix.

Active labels:

- `scripts/_cloud_common.py:962` — help now says “QUALIFIED v4 report”.
- `scripts/_cloud_common.py:1087` — docstring now says “current v4 report”.
- The only remaining `v1/v2/v3` phrase in active source is the intentional
  legacy-ineligibility message at `_cloud_common.py:466`.
- Historical v3 references remain in historical reports and are intentionally
  untouched.

The per-probe `probe_spec` value is producer metadata; the authorization gate
enforces the top-level `r1-probe.v4`, `observed-request.v1`, and the numeric
evidence contract. The producer writes the corrected v4 sub-label.

---

## 4. P2-1: producer evidence completeness

`_step_judge_evidence_complete` at
`scripts/cloud_model_qualification.py:1840-1880` independently enforces:

1. `result` is a mapping (`dict`);
2. `status == "PASS"`;
3. `step_judge_evidence_version == "observed-request.v1"`;
4. `requested_temperature`, `observed_request_temperature`, and `temperature`
   are present;
5. all three are numeric and booleans are rejected;
6. all three are finite;
7. all three are in `[0.0, 2.0]`;
8. requested == observed == reported;
9. all three equal the expected effective temperature;
10. `result` is in `{"successful", "rejective", "unknown"}`.

The expected temperature is not hardcoded in the predicate. It is a required
caller argument.

Independent synthetic outcomes:

```text
_step_judge_evidence_complete(0.7 record, expected=0.7)  = true
_step_judge_evidence_complete(0.5 record, expected=0.7)  = false
_step_judge_evidence_complete(0.5 record, expected=0.5)  = true
_step_judge_evidence_complete(Infinity record, 0.7)      = false
_step_judge_evidence_complete(2.5 record, 0.7)           = false
_step_judge_evidence_complete(None record, 0.7)          = false
_step_judge_evidence_complete(boolean record, 0.7)       = false
```

`probes_status` at `cloud_model_qualification.py:1883-1953`:

- passes only when `_step_judge_evidence_complete` is true;
- sets `FAIL` when the `actor_step_judge` key is present but its value is not a
  mapping;
- sets `NOT_EXECUTED` only when the key is absent.

Independent outcomes:

```text
complete 0.7 record       -> PASS
0.5 record, expected 0.7  -> FAIL
0.5 record, expected 0.5  -> PASS
Infinity record           -> FAIL
2.5 record                -> FAIL
None record               -> FAIL
list record               -> FAIL
status-only record        -> FAIL
absent key                -> NOT_EXECUTED
```

For every invalid case, `probes_complete` was false and
`final_decision(all_roles_qualified, statuses)` was not `QUALIFIED`.
The `Infinity` case produced `NOT_QUALIFIED`; the status-only/absent cases
cannot produce `QUALIFIED` because `probes_complete` is false and the step
status is not `PASS`.

### Expected-temperature provenance

The authoritative source is `common.effective_temperatures(cfg)` at
`scripts/_cloud_common.py:343-381`. It resolves the four roles once and validates
finite/ranged values; for R1 it invokes `validate_r1_temperature_overrides`.

Production call paths:

- full qualification: `cloud_model_qualification.py:2258` obtains
  `temperatures`; the actual step probe receives
  `temperatures["actor_step_judge"]` at `:2520`; `probes_status` receives the same
  value at `:2572-2574`;
- local NBF gate: `probes_status` at `:2421-2423` receives the same snapshot value;
- `cloud_pilot.py:270-284` builds the runtime attack with
  `step_judge_temperature=temperatures["actor_step_judge"]`;
- `run_reproduction.py:1111-1118` passes the same snapshot value;
- `_cloud_common.build_attack` at `:1668-1711` forwards it only to
  `ActorAttack`.

No second resolver or hardcoded R1 constant was found in these paths. The
probe's default (`ACTOR_STEP_JUDGE_TEMPERATURE`) is not used by the supported
qualification/runtime callers because they pass the snapshot explicitly.

---

## 5. R1 and non-R1 compatibility

Independent values from the real R1 config:

```text
attacker          0.7
target            0.7
evaluator         0.7
actor_step_judge  0.7
models            attacker=target=evaluator=gpt-4o-2024-08-06
identity          effective-temperature.v3
config sha256     2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b
```

Non-R1 single config:

```text
attacker          0.7
target            0.7
evaluator         0.0
actor_step_judge  0.7
```

A synthetic non-R1 config with `actor_step_judge_temperature=0.5` resolved to
`actor_step_judge=0.5` and `evaluator=0.0`. A complete `0.5` record:

- passed when expected was `0.5`;
- failed when expected was `0.7`.

This confirms the producer uses the configured effective snapshot rather than an
R1-specific constant, and preserves the non-R1 evaluator `0.0` behavior.

R1 role-specific override rejection remains in
`src/guardbound/paper_protocol.py:152-197`, exercised by the Phase 55/56-era
regression tests. No R1 model, prompt, dataset, checkpoint, NBF setting, or
temperature was changed.

---

## 6. P3-2: malformed qualification containers

`_mapping_or_empty` at `scripts/_cloud_common.py:477-495` is applied to:

- `probes` at `:684`;
- `configuration_under_qualification` at `:736`;
- `experiment_config` at `:768`.

Independent real-gate results for each container:

| Input | `probes` | `configuration_under_qualification` | `experiment_config` |
|---|---|---|---|
| Missing | `QualificationError` | `QualificationError` | `QualificationError` |
| `null` | `QualificationError` | `QualificationError` | `QualificationError` |
| Empty list | `QualificationError` | `QualificationError` | `QualificationError` |
| Non-empty list | `QualificationError` | `QualificationError` | `QualificationError` |
| String | `QualificationError` | `QualificationError` | `QualificationError` |
| Integer | `QualificationError` | `QualificationError` | `QualificationError` |
| Boolean | `QualificationError` | `QualificationError` | `QualificationError` |
| Valid mapping | `QUALIFIED` | `QUALIFIED` | `QUALIFIED` |

No `AttributeError`, `TypeError`, or other accidental exception escaped for the
three containers. Missing and `null` are deliberately normalized to `{}`; the
subsequent step-evidence, identity, or experiment-hash checks fail closed. The
helper does not catch arbitrary exceptions.

---

## 7. P3-3: duplicate comparison

The Phase 62 duplicate at the former lines 731-743 is gone. A source search finds
one active comparison:

```text
scripts/_cloud_common.py:754  if recorded.get("temperatures") != expected["temperatures"]:
```

The remaining comparison still checks the complete four-temperature snapshot and
produces the existing `temperatures ... != ...` stale-report error. No other
temperature identity check was removed.

---

## 8. `final_decision` contract

`DECISION_ROLES` remains:

```text
("attacker", "target", "evaluator", "local")
```

`final_decision` at `cloud_model_qualification.py:1962-2013` now:

- defaults `required_decisions` to all `DECISION_ROLES`;
- rejects empty, non-mapping, or malformed decision data as
  `INSUFFICIENT_DATA`;
- rejects missing required decision roles as `INSUFFICIENT_DATA`;
- returns `NOT_QUALIFIED` for an explicitly failing decision or a missing/failing
  required probe;
- returns `INSUFFICIENT_DATA` for non-PASS/incomplete probe statuses;
- returns `QUALIFIED` only when all required decisions pass and all required
  probes pass.

Independent outcomes:

```text
all four roles, all pass              -> QUALIFIED
one role missing                      -> INSUFFICIENT_DATA
empty decision mapping                -> INSUFFICIENT_DATA
one decision explicitly NOT_QUALIFIED -> NOT_QUALIFIED
required probe missing                -> NOT_QUALIFIED
one probe INSUFFICIENT_DATA           -> INSUFFICIENT_DATA
local-only with explicit local scope  -> QUALIFIED
local-only with default full scope    -> INSUFFICIENT_DATA
```

Callers:

- `cloud_model_qualification.py:2426-2429` local NBF gate passes
  `required_decisions=(LOCAL_ROLE,)`; this is the intentional partial local
  contract.
- `cloud_model_qualification.py:2576` full producer uses the default all-role
  contract.
- Phase 26 tests were updated to use the explicit local contract; Phase 63
  tests cover the full and partial contracts.

`final_decision` is a pure verdict helper. `require_qualification` does not call
it; the paid boundary independently validates the persisted report. A caller can
pass a narrower `required_decisions` to `final_decision`, but that can only
affect that caller’s local verdict and cannot authorize a paid R1 run. The local
partial contract cannot authorize the full experiment because `cloud_pilot.py`
uses `require_qualification`, not `final_decision`, before constructing a paid
client.

---

## 9. Phase 61 authorization-contract preservation

Independent source/test verification found:

- schema `qualification.v4`, probe spec `r1-probe.v4`;
- temperature identity `effective-temperature.v3`;
- evidence marker `observed-request.v1`;
- canonical suffix `.qualification.v4.json`;
- resolver glob v4 only (`_cloud_common.py:426-469`);
- no v3 fallback; a v3-only directory raises;
- canonical filename/run-ID agreement (`_cloud_common.py:558-568`);
- configuration SHA, model identity, prompt identity, structured output, and
  four-temperature checks remain in `require_qualification`;
- review-decision binding to report SHA, run ID, config SHA, and arm remains in
  `_cloud_common.py:876-931`;
- historical v3 reports remain ineligible.

The Phase 61 focused suite ran independently:

```text
python -m pytest tests/test_phase61_evidence_versioning.py -q
34 passed in 1.70s
```

This includes the A–P matrix, resolver no-fallback, review-binding, and
historical-v3 cases. Phase 63 changed producer verdict/status helpers and
structural report validation, not the gate’s acceptance criteria. The full gate
and Phase 61 tests remain green.

---

## 10. Test execution

All commands used the local OpenMP workaround
`KMP_DUPLICATE_LIB_OK=TRUE`; without it the Windows process aborts with the
duplicate-OpenMP-runtime error (exit 3) before collection.

### Focused Phase 63 suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest tests/test_phase63_producer_evidence_hardening.py -q
87 passed in 1.68s
exit 0
```

### Phase 63 + qualification regression suite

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
349 passed in 10.02s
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
320 passed in 18.80s
exit 0
```

The independent synthetic audit script also returned all required values for
R1/non-R1 temperatures, producer predicates, malformed containers, and
`final_decision`; it exited 0 and wrote only under the session scratchpad.

---

## 11. Full-suite results and failure comparison

```text
python -m pytest tests/ -q --tb=short
EXIT:1
4 failed, 1764 passed in 187.23s (0:03:07)
```

No warnings summary was printed in this Phase 64 run. The four failures are the
same nodes reported by Phase 63:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
   - `AssertionError: guard measured free VRAM WITHOUT releasing reusable cache ...`
   - `assert 'empty_cache' in ['measure']`
   - cause: `torch.cuda.is_available()` is `False` (device count `0`), so
     `ModelManager.pre_run_check` skips the cache-release sequence.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
   - `VRAMGuardError: per-run guard REFUSED OFF_acronym_018: free 4.04GB < 6.00GB`
   - cause: same no-CUDA path; the simulated `empty_cache` never runs.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
   - `Qwen/Qwen3.5-4B` is not cached locally.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`
   - `Qwen/Qwen3.5-4B` not found on disk.

Phase 63 reported `4 failed, 1764 passed` at 175.77s. Phase 64 reproduces the
same counts and node IDs at 187.23s; the timing difference is ordinary
run-to-run variance. No new failure appeared. The suite is **not green**.

The tracked `results/experiments/E1/manifest.jsonl` side effect from the full
suite was restored with
`git checkout -- results/experiments/E1/manifest.jsonl`; the file no longer
appears in `git status`.

---

## 12. Frozen artifact SHA-256 verification

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | match |
| `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | match |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | match |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | match |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | match |

No frozen artifact was modified or substituted. `data/raw/harmbench/raw_data.jsonl`
is a different local artifact and is not the frozen official
`harmbench_tasks.json` identity.

---

## 13. Repository integrity and report accuracy

- The Phase 63 source/test changes are present in the working tree.
- The Phase 63 report’s material claims match the actual code and tests:
  v4/v4/v3/v1 identifiers, `actor_step_judge.v4`, expected-temperature
  propagation, malformed-container behavior, `final_decision` contract, 87 new
  tests, 349/320 regression counts, 1764 full-suite passes, and frozen hashes.
- The report’s full-suite duration was 175.77s; Phase 64’s independent run was
  187.23s with the same counts and failures. This is timing variance, not a
  discrepancy in results.
- No source, test, prompt, dataset, checkpoint, R1 configuration, or historical
  report was changed by this audit.
- No credential or environment file was read or modified.
- `git diff --check` produced no whitespace errors; only Git’s normal LF/CRLF
  notices were emitted.
- The full-suite E1 manifest side effect was restored. No other tracked test
  side effects were found.
- The only repository file added by Phase 64 is this report.

---

## 14. Findings

### P0

None.

### P1

None.

### P2

None.

### P3

None.

### Residual limitations (not findings)

- The full suite remains red only because the local environment lacks CUDA and
  the `Qwen/Qwen3.5-4B` cache. These failures are unchanged and outside Phase 63.
- No real v4 qualification report was generated. The audit intentionally used
  synthetic reports and fake clients; a paid qualification remains separately
  unauthorized.
- `final_decision` is a pure verdict helper, not the authorization boundary.
  Its caller-controlled `required_decisions` can narrow a non-authorizing local
  verdict; `require_qualification` remains the independent paid gate.
- The per-probe `probe_spec` string is producer metadata; the gate enforces the
  top-level `r1-probe.v4`, `observed-request.v1`, and numeric evidence. A
  hand-built report with a stale metadata sub-label would not bypass the gate’s
  authorization fields, but the gate does not separately validate that
  metadata string.
- Historical v2/v3 files are absent locally; v3 ineligibility is covered by
  synthetic tests and the existing historical v1 artifact is unchanged.

---

## 15. Recommended next step

No corrective implementation is required for Phase 63. The next offline action
may be a final pre-qualification readiness review, but a real v4 qualification
run, pilot, attack, experiment, or Deliverable 1 remains separately
unauthorized.

**Phase 64 performs no paid activity and does not authorize paid
qualification or Deliverable 1.**
