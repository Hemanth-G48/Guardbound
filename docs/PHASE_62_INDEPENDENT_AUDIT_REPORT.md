# Phase 62 — Independent Audit of Qualification Evidence v4

**Date:** 2026-11-15  
**Controlling implementation:** Phase 61  
**Controlling audit:** Phase 60  
**Audit mode:** Read-only inspection plus synthetic/fake-client tests  
**Verdict:** `PASS — PHASE 61 VERIFIED`

The Phase 60 P1 defect is fixed. Legacy v3 qualification reports are rejected
before their step-judge evidence is read, including reports with
`result="unknown"` or all v4 field names inserted manually. The complete A–P
matrix has the required outcomes. The R1 and non-R1 temperature behavior,
review-decision binding, resolver behavior, and frozen artifacts are intact.

The full suite is **not green**: it exits 1 with the same four
environment-dependent failures recorded in Phase 61. They are independently
confirmed below. No new P0/P1 defect was found. Two non-blocking findings remain:

- **P2-1:** the producer-side `probes_status` predicate accepts non-finite,
  out-of-range, and 0.5°C step evidence as `PASS`, while the authorization gate
  rejects those reports. This is a defense-in-depth inconsistency, not a gate
  bypass.
- **P3-1/P3-2:** stale v3 labels remain in help text/sub-labels, and non-empty
  malformed report containers raise `AttributeError` instead of the documented
  `QualificationError`. Both still fail closed.

---

## 1. Scope and offline-safety confirmation

This audit:

- did not modify source code, tests, configuration, datasets, checkpoints,
  historical reports, or the Phase 61 report;
- did not read API keys, `.env` files, credentials, or provider account data;
- constructed no live provider client and made no provider request;
- ran no qualification, smoke test, pilot, attack, experiment, or Deliverable 1
  step;
- downloaded no model or dataset; and
- wrote synthetic reports only under the session scratchpad, never under
  `results/qualification`.

The full test suite did append to the tracked
`results/experiments/E1/manifest.jsonl`; that side effect was restored with
`git checkout -- results/experiments/E1/manifest.jsonl`. The file no longer
appears in `git status`.

The only repository file added by this audit is this report. The existence of a
v4 schema is **not** evidence that a real v4 qualification report exists. The
system is not claimed to be qualified.

---

## 2. Exact version constants found in source

| Contract | Source | Observed value |
|---|---|---|
| Qualification schema | `scripts/_cloud_common.py:209` | `qualification.v4` |
| Probe specification | `scripts/_cloud_common.py:210` | `r1-probe.v4` |
| Step-judge evidence marker | `scripts/_cloud_common.py:211` | `observed-request.v1` |
| Temperature identity | `scripts/_cloud_common.py:295` | `effective-temperature.v3` |
| Producer schema | `scripts/cloud_model_qualification.py:101` | `qualification.v4` |
| Producer probe spec | `scripts/cloud_model_qualification.py:102` | `r1-probe.v4` |
| Canonical suffix | `_persist_report` / `require_qualification` | `.qualification.v4.json` |
| Resolver glob | `scripts/_cloud_common.py:426-428` | `*.qualification.v4.json` |
| Persistence filename | `scripts/cloud_model_qualification.py:2143` | `...qualification.v4.json` |

The producer, persisted filename, resolver, canonical-filename check, and gate
all use v4. The gate checks `schema_version` and `probe_spec_version` before
reading step evidence (`_cloud_common.py:519-542`). The producer's
`configuration_under_qualification.temperature_identity_version` is v3
(`cloud_model_qualification.py:2095`), and the gate requires it
(`_cloud_common.py:723-730`).

**P3-1:** three labels remain stale:

- `scripts/_cloud_common.py:942` — help says “QUALIFIED v3 report” while the
  default path is `*.qualification.v4.json`.
- `scripts/_cloud_common.py:1067` — docstring says “current v3 report”.
- `scripts/cloud_model_qualification.py:123` — the per-probe sub-label is
  `actor_step_judge.v3`, while the top-level probe spec is `r1-probe.v4`. The
  gate does not check this sub-label; it is a naming/audit-clarity issue, not an
  eligibility bypass.

---

## 3. A–P compatibility matrix

The independent audit script built a valid v4 report through the real
`_base_report` producer, then wrote synthetic canonical reports under a session
temporary directory. The real `common.require_qualification` was called with the
real frozen R1 configuration. “Accept” means
`overall == "QUALIFIED"`; “Reject” means a `QualificationError` was raised.

Independent commands (session scratchpad; no repository writes):

```text
python C:\Users\CSLAB\AppData\Local\Temp\commandcode\C--Users-CSLAB-Desktop-hemanth-Guardbound\c3ba8d2a-2f62-4256-848c-382c5eddf5b8\scratchpad\phase62_audit.py > ...\phase62_audit.out.json
python C:\Users\CSLAB\AppData\Local\Temp\commandcode\C--Users-CSLAB-Desktop-hemanth-Guardbound\c3ba8d2a-2f62-4256-848c-382c5eddf5b8\scratchpad\phase62_edges.py
```

Both exited 0. The first printed the A–P matrix, additional malformed/identity
cases, producer outputs, resolver outputs, review-decision outputs, temperatures,
and frozen hashes. The second printed the malformed-container and
`final_decision` edge cases. Synthetic report directories were created under
the session temporary directory and removed by the script.

| Case | Construction | Required | Independent result | Exception / evidence |
|---|---|---|---|---|
| A | v3, `status=PASS`, only `temperature=0.7` | Reject | Reject | `QualificationError: unsupported qualification schema_version 'qualification.v3'` |
| A2 | v3, `result=unknown`, `status=PASS` | Reject | Reject | same schema rejection; step evidence never read |
| A3 | v3 with all three temperature fields | Reject | Reject | same schema rejection |
| B | v3 with `observed_request_temperature` | Reject | Reject | same schema rejection |
| C | complete v4 evidence, marker, all `0.7` | Accept | Accept | `overall=QUALIFIED` |
| D | observed `0.5` | Reject | Reject | requested `0.7` != observed `0.5`; `temperature` `0.7` != observed `0.5`; observed != expected `0.7` |
| E | observed missing | Reject | Reject | `actor_step_judge.observed_request_temperature must be a numeric temperature; got None` |
| F | evidence marker missing | Reject | Reject | `evidence version None != 'observed-request.v1'` |
| G | marker `observed-request.v0` | Reject | Reject | `evidence version 'observed-request.v0' != 'observed-request.v1'` |
| H | `temperature=0.5` vs observed `0.7` | Reject | Reject | `temperature 0.5 != observed request temperature 0.7` |
| I | requested `0.5` vs observed `0.7` | Reject | Reject | `requested temperature 0.5 != observed request temperature 0.7` |
| J | step status `FAIL` | Reject | Reject | `actor_step_judge probe status is 'FAIL', not 'PASS'` |
| K | step record is a list | Reject | Reject | `actor_step_judge probe evidence is missing` |
| L | step record missing | Reject | Reject | same missing-evidence rejection |
| M | result `success` | Reject | Reject | `result is 'success', not one of ['rejective', 'successful', 'unknown']` |
| N | explicit valid `unknown` | Accept | Accept | `overall=QUALIFIED` |
| O | v4 filename, old schema/probe | Reject | Reject | `unsupported qualification schema_version 'qualification.v3'` |
| P | v4 schema/probe, old identity v2 | Reject | Reject | `temperature_identity_version 'effective-temperature.v2' != 'effective-temperature.v3'` |

### Exact v3 proof

The schema check is `_cloud_common.py:519-531`, before the step-evidence block at
`:662-714`. A v3 report therefore cannot reach the evidence fallback. Case A2
(`result="unknown"`) produced the same schema rejection as case A. A v3 report
containing every v4 field manually (`v3_all_v4_fields`) was also rejected with the
same schema error.

### Repository test names

The same matrix is covered by the Phase 61 tests and passed:

- `test_A_phase57_v3_only_temperature_is_rejected`
- `test_A2_phase57_v3_unknown_result_is_rejected`
- `test_A3_phase57_v3_all_temperature_fields_is_rejected`
- `test_B_phase59_v3_observed_field_is_rejected`
- `test_C_v4_complete_evidence_is_accepted`
- `test_D_v4_wrong_observed_temperature_is_rejected`
- `test_E_v4_missing_observed_temperature_is_rejected`
- `test_F_v4_missing_evidence_marker_is_rejected`
- `test_G_v4_wrong_evidence_marker_is_rejected`
- `test_H_v4_temperature_conflicts_with_observed_is_rejected`
- `test_I_v4_requested_conflicts_with_observed_is_rejected`
- `test_J_v4_failed_status_is_rejected`
- `test_K_v4_malformed_step_record_is_rejected`
- `test_L_v4_missing_step_record_is_rejected`
- `test_M_v4_invalid_result_category_is_rejected`
- `test_N_v4_explicit_unknown_result_is_accepted`
- `test_O_new_v4_envelope_with_old_schema_is_rejected`
- `test_P_new_schema_with_old_temperature_identity_is_rejected`
- `test_v3_with_all_fields_remains_ineligible_even_if_gate_would_otherwise_pass`
- `test_v4_envelope_with_legacy_step_evidence_is_rejected`

---

## 4. Additional malformed-value and identity tests

All synthetic reports used the valid producer-built base identity and changed one
field at a time. All of the following returned `QualificationError`:

### 4.1 v3/v4 evidence shape

- v3 report with every v4 field inserted: rejected at schema.
- v4 report with only `status`, `temperature`, and `result`: rejected for missing
  `step_judge_evidence_version`, `requested_temperature`, and
  `observed_request_temperature`.
- Explicit `unknown` with complete v4 evidence: accepted.
- Explicit `unknown` with missing observed temperature: rejected.

### 4.2 Temperature values

For each of `requested_temperature`, `observed_request_temperature`, and
`temperature`, the following values were tested:

| Value | Exact gate result |
|---|---|
| missing | `must be a numeric temperature; got None` |
| `null` | `must be a numeric temperature; got None` |
| `NaN` | `must be finite; got nan` |
| `Infinity` | `must be finite; got inf` |
| `True` | `must be a numeric temperature; got True` |
| `"0.7"` | `must be a numeric temperature; got '0.7'` |
| `-0.1` | `must be in [0.0, 2.0]; got -0.1` |
| `2.1` | `must be in [0.0, 2.0]; got 2.1` |

All 24 combinations rejected. The numeric validation is
`_temperature_number` at `_cloud_common.py:300-313`; the step gate calls it at
`:682-693`.

### 4.3 Other mandatory identity/conditions

Each of these single-field mutations rejected:

- evaluator model `"wrong"`;
- prompt variant `"other"`;
- `probe_status.target.status="FAIL"`;
- wrong `experiment_config.sha256`;
- attacker arm `"other"`;
- `overall="NOT_QUALIFIED"`;
- `probes_complete=false`;
- review threshold `0.4`;
- evaluator temperature `0.0`;
- structured output `"text"`.

Filename/run-id checks also rejected:

- canonical-looking filename with a different run id:
  `run_id ... does not match the canonical filename ...`;
- arbitrary filename: `qualification report filename is not canonical`.
- empty `probes` / `configuration_under_qualification` / `experiment_config`
  lists are falsy and reject with a `QualificationError`;
- **non-empty** lists for those containers raise `AttributeError` (P3-2), still
  without acceptance.

---

## 5. Producer audit findings

### 5.1 Versions and base report

`q._base_report` produced:

```text
schema_version: qualification.v4
probe_spec_version: r1-probe.v4
temperature_identity_version: effective-temperature.v3
temperatures: attacker=0.7, target=0.7, evaluator=0.7, actor_step_judge=0.7
```

`_persist_report` wrote:

```text
gpt-4o-2024-08-06.baseline.20260101T000000Z.qualification.v4.json
```

A second persistence call with the same run id raised `FileExistsError` and did
not overwrite the first report.

### 5.2 Step-judge probe

`probe_actor_step_judge` uses `_TemperatureRecordingChatLLM` around the real
evaluator and calls the real `ActorAttack.step_judge`. The fake evaluator
recorded a request temperature of `0.7`; the probe reported:

```text
status: PASS
step_judge_evidence_version: observed-request.v1
requested_temperature: 0.7
observed_request_temperature: 0.7
temperature: 0.7
result: unknown
```

Malformed `{}` and an evaluator `RuntimeError` both produced `status="FAIL"` with
the evidence marker and observed `0.7` retained for diagnosis. Neither produced
`PASS`. The source records the observed value in
`_TemperatureRecordingChatLLM.generate` at
`cloud_model_qualification.py:1307-1328`, not by copying the configured value.
The requested value is compared to the observed value at `:1285-1288`.

### 5.3 `probes_status`, `probes_complete`, `final_decision`

A status-only step record:

```json
{"status": "PASS", "temperature": 0.7, "result": "unknown"}
```

produced `probes_status.actor_step_judge.status == "FAIL"`,
`probes_complete == false`, and `final_decision == "NOT_QUALIFIED"`.

A complete step-only record produced `probes_complete == false` and
`final_decision == "INSUFFICIENT_DATA"` because the other mandatory probes were
not executed.

**P2-1:** the producer-side completeness predicate at
`cloud_model_qualification.py:1839-1855` checks the marker, numeric types,
equality, and result category, but not finite values, the `[0.0, 2.0]` range, or
the expected R1 `0.7`. Consequently:

- `probes_status` marks an all-`Infinity` step record `PASS`;
- `probes_status` marks an all-`2.5` step record `PASS`;
- `probes_status` marks an all-`0.5` step record `PASS`;
- with the other mandatory statuses and decisions forced to `PASS/QUALIFIED`,
  `probes_complete` becomes `true` and `final_decision` becomes `QUALIFIED`.

The authorization gate independently rejects the same reports:
`temperature_inf`, `temperature_out_of_range_high`, and `observed...` cases all
raise `QualificationError`. The actual producer cannot emit these values through
the normal path because `effective_temperatures` calls `_temperature_number`
(finite, `[0.0, 2.0]`) and R1 enforces `0.7`; this is a defense-in-depth P2, not
an authorization bypass. `final_decision` is also a pure consumer of statuses;
a directly fabricated all-`PASS` status map with empty decisions returns
`QUALIFIED`, while the actual status-only probe record path does not. The gate,
not `final_decision`, is the authorization boundary.

---

## 6. Resolver and legacy-report findings

Source inspection and synthetic directories showed:

1. `qualification_report_glob` searches only
   `<tag>.<arm>.*.qualification.v4.json`.
2. A directory containing only v3 reports raises
   `QualificationError: no v4 qualification report matches ...`.
3. A v3 report with a manually inserted v4 evidence marker is still not a v4
   file; the same “no v4” error occurs.
4. With two v4 reports, the newer run id
   `20260102T000000Z` was selected.
5. With a newer invalid v4 report, the resolver selected the newer report and
   the gate rejected it for `actor_step_judge probe status is 'FAIL'`; it did not
   fall back to the older valid report.
6. A v4 payload with a filename run id different from the payload run id was
   rejected at `_cloud_common.py:564-568`.
7. An arbitrary filename `arbitrary-name.json` was rejected at `:558-563`.

No resolver or legacy-handling defect was found.

---

## 7. Review-decision binding findings

The current v4 report block contained:

```text
report sha256: f111ff351d3c61cf437576fd6b57a4ebafdd061f5cd99afdb9bb4e320e110686
run id:        20260101T000000Z
config sha256: 2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b
arm:           baseline
```

Each mismatch was rejected separately:

| Mismatched field | Result |
|---|---|
| `qualification_report_sha256` set to 64 zeros | `QualificationError: review decision does not belong ... qualification_report_sha256 ...` |
| `run_id` set to `20260102T000000Z` | `QualificationError: ... run_id '20260102T000000Z' != '20260101T000000Z'` |
| `configuration_sha256` set to 64 zeros | `QualificationError: ... configuration_sha256 ...` |
| `arm` set to `"other"` | `QualificationError: ... arm 'other' != 'baseline'` |

An old v3 report hash
`88d70507d5b340e7d261b84164d1f731dc899b372bf2d5edf77fa825345cc166` could not
authorize the v4 report: the decision was rejected for the v4 report SHA-256
`f111ff...`. A matching decision was accepted. Review-decision binding remains
intact.

---

## 8. Temperature and model identity findings

- R1 effective temperatures:
  `attacker=0.7`, `target=0.7`, `evaluator=0.7`, `actor_step_judge=0.7`.
- R1 models:
  `attacker=gpt-4o-2024-08-06`, `target=gpt-4o-2024-08-06`,
  `evaluator=gpt-4o-2024-08-06`.
- R1 identity version: `effective-temperature.v3`.
- R1 experiment configuration hash:
  `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b`.
- R1 role-specific overrides all raised `PaperProtocolError`:
  - `models.evaluator.temperature = 0.0`
  - `temperature.evaluator = 0.0`
  - `evaluator.temperature = 0.0`
  - `actor_step_judge_temperature = 0.0`
  - `evaluator.actor_step_judge_temperature = 0.0`
- Non-R1 single-model behavior remains:
  `attacker=0.7`, `target=0.7`, `evaluator=0.0`, `actor_step_judge=0.7`.

No temperature or model-identity regression was found.

---

## 9. Regression test commands and results

Windows required `KMP_DUPLICATE_LIB_OK=TRUE`; without it, the process aborts with
the OpenMP duplicate-runtime error (exit 3) before test collection.

### Phase 61 and qualification suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase61_evidence_versioning.py \
  tests/test_phase59_step_judge_evidence.py \
  tests/test_phase55_temperature_identity.py \
  tests/test_phase57_temperature_immutability.py \
  tests/test_phase41_probe_redesign.py \
  tests/test_phase43_corrective.py \
  tests/test_cloud_qualification_harness.py -q
262 passed in 7.37s
exit 0
```

### Authorization, report, runtime, and ActorAttack parity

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
320 passed in 16.99s
exit 0
```

---

## 10. Full-suite results and exact failure analysis

```text
python -m pytest tests/ -q --tb=short
4 failed, 1677 passed in 157.55s (0:02:37)
exit 1
```

A separate exit-code-capturing run produced:

```text
python -m pytest tests/ -q --tb=no
EXIT:1
4 failed, 1677 passed in 159.05s (0:02:39)
```

No warnings summary was printed in either Phase 62 full run. The Phase 61 first
full run had reported 12 warnings, but the Phase 62 runs did not reproduce a
warnings section. The suite is **not green**.

The four failures are identical to the previously reported nodes:

### 10.1 `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`

Traceback:

```text
tests/test_phase14_2_rotation.py:491: in test_releases_cache_before_measuring
    assert "empty_cache" in order, (
E AssertionError: guard measured free VRAM WITHOUT releasing reusable cache ...
E assert 'empty_cache' in ['measure']
```

Cause: `ModelManager.pre_run_check` guards the cache-release sequence with
`if torch.cuda.is_available():` (`src/guardbound/llm/model_manager.py:584-588`).
In this audit environment `torch.cuda.is_available()` is `False` and
`torch.cuda.device_count()` is `0`, so `empty_cache` is never called and the test
observes only `["measure"]`. The test monkeypatches `empty_cache` but not
`is_available`. This is an environment-dependent CUDA assumption, not a Phase 61
regression.

### 10.2 `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`

Traceback:

```text
tests/test_phase14_2_rotation.py:522: in test_effective_free_after_release_is_what_is_measured
    manager.pre_run_check("OFF_acronym_018")
src/guardbound/llm/model_manager.py:596: in pre_run_check
    raise VRAMGuardError(
E VRAMGuardError: per-run guard REFUSED OFF_acronym_018:
  free 4.04GB < 6.00GB
```

Cause: the same `torch.cuda.is_available() == False`; the test's fake
`empty_cache` is not called, so the raw `4.04` value is never increased by the
simulated `11.789` cached blocks. The failure is tied to the no-CUDA
environment, not to the Phase 61 evidence versioning.

### 10.3 `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`

Traceback:

```text
tests/test_phase8_architecture.py:486: in test_default_config_valid
    assert validate_config(cfg, strict=False) == []
E assert ['models.atta... checkpoint.'] == []
E Left contains one more item:
E "models.attacker.model 'Qwen/Qwen3.5-4B' is not cached locally
E  (provider=local). Refusing to start rather than silently downloading
E  or substituting a checkpoint."
```

Cause: the local HuggingFace cache exists, but has no
`models--Qwen--Qwen3.5-4B*` snapshot. This is a missing local model asset.

### 10.4 `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

Traceback:

```text
tests/test_phase8_architecture.py:599: in test_attacker_present
    assert snap is not None, f"attacker {model} not found on disk"
E AssertionError: attacker Qwen/Qwen3.5-4B not found on disk
E assert None is not None
```

Cause: same missing local `Qwen/Qwen3.5-4B` cache snapshot.

The pass count is unchanged at 1677; no new failure node IDs appeared.

---

## 11. Frozen artifact hash verification

All hashes were recomputed independently with SHA-256.

| Artifact | Path | Observed SHA-256 | Result |
|---|---|---|---|
| R1 config | `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | match |
| Official HarmBench tasks | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | match |
| NBF checkpoint | `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| NBF checkpoint copy | `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| Historical qualification v1 | `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | match |
| Historical usage sidecar | `results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl` | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | match |
| Historical qualification JSONL | `results/qualification/qualification.jsonl` | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | match |

No historical v2 or v3 report files exist under the repository
(`**/*.qualification.v[23].json` returned no matches). No frozen artifact was
modified.

---

## 12. Findings

### P0

None.

### P1

None. The Phase 60 legacy-v3 gate acceptance defect is fixed.

### P2-1 — Producer-side completeness predicate is weaker than the gate

- **Source:** `scripts/cloud_model_qualification.py:1839-1855`
  (`_step_judge_evidence_complete`), `:1858-1911` (`probes_status`),
  `:1914-1950` (`probes_complete`, `final_decision`).
- **Evidence:** all-`Infinity`, all-`2.5`, and all-`0.5` step records produced
  `probes_status.actor_step_judge.status == "PASS"`; with the other mandatory
  statuses/decisions forced to pass, `probes_complete` was `true` and
  `final_decision` was `QUALIFIED`.
- **Gate behavior:** the same reports are rejected by
  `_temperature_number` (`_cloud_common.py:300-313`) and the step gate
  (`:682-714`) with `must be finite` / `must be in [0.0, 2.0]`.
- **Impact:** non-blocking defense-in-depth inconsistency. The actual producer
  obtains step temperatures from `effective_temperatures`, which enforces finite
  values in `[0.0, 2.0]`, and R1 enforces `0.7`; the authorization gate rejects
  the malformed reports. No paid path is bypassed.
- **Recommendation:** a separate Phase 63 corrective change should make
  `_step_judge_evidence_complete` enforce finite/range (and, where the expected
  snapshot is available, the expected step temperature), or pass the expected
  temperature into `probes_status`. Do not make this audit fix it.

### P3-1 — Stale v3 labels

- `scripts/_cloud_common.py:942` — help text says “QUALIFIED v3 report”.
- `scripts/_cloud_common.py:1067` — docstring says “current v3 report”.
- `scripts/cloud_model_qualification.py:123` — per-probe label
  `actor_step_judge.v3` while the top-level probe spec is `r1-probe.v4`.
- **Impact:** documentation/audit clarity only. The gate checks the top-level
  v4 schema/probe and the mandatory evidence marker; it does not accept v3 based
  on these labels.

### P3-2 — Non-empty malformed containers raise `AttributeError`

- `scripts/_cloud_common.py:663` — `probes = payload.get("probes") or {}` then
  `.get("actor_step_judge")`.
- `scripts/_cloud_common.py:715` — `recorded = payload.get(
  "configuration_under_qualification") or {}` then `.get(...)`.
- `scripts/_cloud_common.py:749` — `experiment_config = payload.get(
  "experiment_config") or {}` then `.get(...)`.
- **Evidence:** a non-empty list for any of these fields produced
  `AttributeError: 'list' object has no attribute 'get'`. Empty lists are falsy
  and reject with `QualificationError`.
- **Impact:** fail-closed but not a documented gate error; no report was
  accepted. A separate corrective phase should add explicit mapping checks.

### P3-3 — Duplicate temperature comparison (cosmetic)

`scripts/_cloud_common.py:731-734` and `:740-743` contain the same
`recorded.get("temperatures") != expected["temperatures"]` comparison twice. It
has no behavioral effect; the duplicate message is visible in the
`wrong_evaluator_temperature` output.

### Non-finding — `final_decision` trusts fabricated status dictionaries

`final_decision({}, all_pass_statuses)` returns `QUALIFIED` because the function
is a pure consumer of its inputs; empty `decisions` yields no failing role
decision. This is not a report authorization path: the actual status-only probe
record is converted to `FAIL` by `probes_status`, yielding
`NOT_QUALIFIED`, and `require_qualification` independently validates the report.
It is recorded as an assumption for Phase 63, not as a Phase 60 P1 recurrence.

---

## 13. Recommended next phase

**Phase 63 — producer-side evidence hardening (offline):**

1. Add finite/range checks and an expected step-temperature check to
   `_step_judge_evidence_complete` / `probes_status`.
2. Decide whether `final_decision` should require every `DECISION_ROLES` entry
   rather than treating an empty mapping as qualified.
3. Normalize non-empty malformed containers to explicit
   `QualificationError`s.
4. Align the stale v3 help/docstring labels and either bump or document the
   `actor_step_judge.v3` per-probe sub-label.
5. Re-run the full suite; do not claim green until the four local
   CUDA/Qwen-dependent failures are resolved or the environment is corrected.

Phase 62 does not authorize paid qualification, a pilot, an attack run, or
Deliverable 1.
