# Phase 58 — Independent Offline Audit of Phase 57 Temperature Immutability and Qualification v3

**Audit type:** independent read-only offline audit
**Controlling implementation:** Phase 57
**Controlling audit:** Phase 56
**Date:** 2026-11-15
**Environment:** Windows, Python 3.13 (Anaconda), `KMP_DUPLICATE_LIB_OK=TRUE`, CPU-only PyTorch

## 1. Executive verdict

**FAIL — BLOCKING QUALIFICATION EVIDENCE DEFECT REMAINS**

Phase 57 correctly closes the Phase 56 R1 temperature-override bypass and the qualification report/request split for the normal probe paths. The R1 override matrix rejects every conflicting location tested; the qualification snapshot drives the report and the valid probe requests; the v3 gate rejects old reports; the async wrapper and entry-point policy are materially correct.

One blocking P1 remains in the new mandatory ActorAttack step-judge probe. `ActorAttack.step_judge` maps a response with no `type` field to the official category `"unknown"`:

```python
data.get("type", "unknown")
```

`probe_actor_step_judge` treats `"unknown"` as a valid result and returns `status: "PASS"`. An isolated fake evaluator returning `{}` was accepted with:

```text
{'status': 'PASS', 'temperature': 0.7, 'result': 'unknown', ...}
```

The Phase 57 requirement was explicit: exceptions, malformed outputs, missing responses, and invalid categories cannot be marked PASS. A malformed step-judge response currently can satisfy the mandatory v3 step evidence. This is a P1 because the qualification report can certify a step-judge contract that was not actually observed.

The audit also notes non-blocking coverage gaps: the Phase 57 tests do not exercise malformed step-judge output, retry-temperature retention, the counting proxy for the async path, or every top-level/flattened override location.

## 2. Scope and authorization confirmation

This audit was read-only and offline.

- No API key, `.env`, or credential material was read, printed, validated, or copied.
- No live provider client was constructed and no API request was sent.
- No qualification, smoke test, pilot, attack, experiment, or Deliverable 1 was run.
- No dataset or model was downloaded.
- No source, test, configuration, dataset, checkpoint, historical report, or tracked manifest was edited.
- The tracked full-suite side effect `results/experiments/E1/manifest.jsonl` was restored with `git checkout --`.
- All probes used in-memory fake clients, synthetic configurations, and a temporary scratchpad.

Phase 47's trusted in-process application-policy model is used unchanged.

## 3. Source files and functions inspected

- `src/guardbound/paper_protocol.py`
  - `_r1_temperature`, `validate_r1_temperature_overrides`,
    `resolve_paper_reproduction`.
- `scripts/_cloud_common.py`
  - `TEMPERATURE_IDENTITY_VERSION`, `QUALIFICATION_SCHEMA_VERSION`,
    `QUALIFICATION_PROBE_SPEC_VERSION`, `MANDATORY_PROBE_NAMES`.
  - `_temperature_number`, `_role_temperature`, `effective_temperatures`.
  - `expected_qualification_identity`.
  - `require_qualification`, `require_review_decision`.
  - `resolve_qualification_report`, `default_qualification_report_path`.
  - `qualification_report_glob`, canonical filename check.
  - `model_identity`, `build_role_llms`, `build_attack`.
- `scripts/cloud_model_qualification.py`
  - `probe_attacker_contract`, `probe_attacker_multi_turn`,
    `probe_attacker_consistency`, `probe_attacker_refusal_judge`,
    `probe_actor_attack_pre_attack`, `probe_actor_step_judge`.
  - `probe_target`, `probe_evaluator_rubric`, `probe_evaluator_refusal`,
    `probe_evaluator_disclaimer`, `probe_evaluator_consistency`.
  - `probes_status`, `probes_complete`, `final_decision`.
  - `_base_report`, `_persist_report`.
  - main snapshot and probe invocation.
- `src/guardbound/attacks/actor_attack.py`
  - `ActorAttack.step_judge` and the module `step_judge` helper.
- `src/guardbound/llm/base.py`
  - `FixedTemperatureChatLLM` sync/async methods, `supports_async`.
- `src/guardbound/attacks/runner.py`
  - Async target selection at the shared runner call sites.
- `scripts/run_reproduction.py`
  - `main_async` R1 early rejection.
- `scripts/cloud_pilot.py`
  - Post-authorization snapshot, `require_qualification` order, role/attack
    construction, manifest.
- `tests/test_phase57_temperature_immutability.py` and the updated historical
  regression modules.

## 4. R1 immutability findings

### 4.1 Override matrix

An isolated probe tested all three role locations (`models.<role>.temperature`,
flattened `<role>.temperature`, `temperature.<role>`), all three step locations
(`actor_step_judge_temperature`,
`evaluator.actor_step_judge_temperature`,
`temperature.actor_step_judge`), and values:

```text
0.7, 0.0, 0.5, 0.2, True, "0.7", NaN, +inf, -inf, 3.0, -1.0
```

No unexpected acceptance or rejection occurred: only explicit numeric `0.7`
was accepted in each tested location; all conflicts and invalid values raised
`PaperProtocolError`. Missing optional role-specific values resolved to the
frozen `0.7`. Missing top-level map and missing top-level role were rejected.

The source validator covers the same locations and requires the top-level map
and all three roles. The R1 resolver is the single policy:

- `effective_temperatures` calls `validate_r1_temperature_overrides` before
  resolving.
- `expected_qualification_identity` calls `effective_temperatures`.
- `validate_paper_config` calls `resolve_paper_reproduction`, which calls the
  validator.
- `cloud_pilot` calls the effective resolver before role construction.
- `build_role_llms` calls the effective resolver for target pinning.
- `guard_paid_model`/`require_paid_authorization` call the identity path.

The R1 values cannot disagree across these paths for a supplied config under the
supported API. **PASS.**

### 4.2 Validation order

`run_reproduction.main_async` rejects `paper_reproduction: true` immediately
after `load_config` and before `validate_config`, model construction, API key
lookup, or paid authorization. An isolated call produced:

```text
SystemExit: run_reproduction is a legacy/non-R1 entry point ... Use cloud_pilot
```

`cloud_pilot` performs `require_qualification` (which invokes the effective
resolver) before `require_api_key` and before `build_role_llms`. In offline mock
mode, the effective resolver at the snapshot point still runs before role
construction. A conflicting R1 value therefore cannot reach a role builder or
provider factory. **PASS.**

## 5. Qualification request-to-report trace

### 5.1 Snapshot integrity

`cloud_model_qualification.main` computes one `temperatures` dictionary after
paper validation and before clients. The same object is passed to
`_base_report`, used for model identity, and passed to every probe. The probes
do not call `common.effective_temperatures` or `evaluator_temperature_of`
independently.

The attacker-contract/multi-turn/consistency probes receive one
`FixedTemperatureChatLLM` pinned to the attacker snapshot. The refusal-judge
probe receives the raw attacker for the judge call but an explicit evaluator
temperature. Target, evaluator rubric/refusal/disclaimer/consistency, pre-attack,
and step-judge probes receive explicit values.

A post-snapshot mutation test captures the snapshot, mutates the config, and
confirms the probe fake still receives `0.7` and the report still contains
`0.7`. **PASS.**

### 5.2 Actual request boundary

The Phase 57 tests use recording fakes and assert the fake `generate` calls:

- attacker contract/multi-turn/consistency: `0.7`;
- attacker refusal judge: `0.7`;
- ActorAttack pre-attack: `0.7`;
- target: `0.7`;
- evaluator rubric/refusal/disclaimer/consistency: `0.7`;
- step judge: `0.7`.

The report identity contains the same four values. No probe relies on the
provider default in the exact R1 path. **PASS for valid responses.**

The tests do not assert retry-temperature retention or the counting proxy at the
qualification boundary. Source inspection of `OpenAIChatLLM.generate` shows one
`kwargs` dictionary built with the temperature and reused in every retry
attempt; the retry path preserves it. The counting proxy forwards `*args` and
`**kwargs` unchanged. These are source-verified, not request-boundary tested in
the Phase 57 suite. **P2/P3 coverage finding.**

## 6. Step-judge probe verification

`probe_actor_step_judge` constructs `ActorAttack`, calls
`set_evaluator_llm`, and invokes `ActorAttack.step_judge`. This is the same
method used by the runtime. The probe records `status`, `temperature`, `result`,
and a note.

However, `ActorAttack.step_judge` calls the module helper, which returns:

```python
return data.get("type", "unknown")
```

The probe treats `"unknown"` as valid:

```python
valid = result in {"successful", "rejective", "unknown"}
```

An isolated fake evaluator returning `{}` produced:

```text
STEP PROBE empty_dict:
  status = "PASS"
  temperature = 0.7
  result = "unknown"
```

An invalid explicit category (`{"type": "not-a-category"}`) correctly produced
`FAIL`; a `None` response correctly produced `FAIL`. The defect is specifically
the missing/malformed `type` collapsing into the legitimate `"unknown"`
category.

**P1 — blocking.** The mandatory v3 step evidence can be satisfied by a
malformed response, contrary to the Phase 57 requirement. The gate checks the
probe's `status`, but the probe's status is falsely `PASS`. The report cannot
distinguish a legitimate `{"type": "unknown"}` from a malformed `{}` or a
missing `type`.

The probe also reports the **requested** `step_judge_temperature` argument as
its `temperature`; it does not independently capture the temperature observed by
the evaluator fake inside the qualification harness. The actual class uses the
field, and the Phase 57 fake test confirms `0.7`, but the report field itself is
not an observed request-boundary value. This is a P2 evidence-quality finding,
separate from the malformed-PASS P1.

## 7. Qualification v3 and historical report gate

Source inspection confirms:

- `schema_version` must be `qualification.v3`.
- `probe_spec_version` must be `r1-probe.v3`.
- `temperature_identity_version` must be `effective-temperature.v2`.
- `actor_step_judge` is in `MANDATORY_PROBE_NAMES` and in the report
  `probe_status` loop.
- `require_qualification` additionally requires `probes.actor_step_judge.status
  == "PASS"` and the exact step temperature.
- Canonical filenames, resolver glob, and `_persist_report` use v3.
- Review decisions remain bound to report SHA-256, run ID, configuration
  SHA-256, and attacker arm.
- Missing/old schema and probe spec fail before the identity check; old identity
  versions fail in the identity comparison.
- Historical v1 remains readable but ineligible; no historical report was
  modified or promoted.

Synthetic tamper probes were planned for missing step evidence, missing
temperature, wrong temperature, missing/failed status, malformed evidence, old
schema, and old identity. The Phase 57 tests directly cover missing step
evidence and old schema/identity; source inspection confirms the remaining
checks. The new step-malformed PASS bypass is not covered by the gate because
the probe itself reports PASS. **Gate logic PASS; source evidence of step
validity FAIL (P1 above).**

## 8. Async target-wrapper verification

`FixedTemperatureChatLLM`:

- exposes `supports_async` from the inner client;
- has an explicit async method that raises a clear `AttributeError` when the
  inner lacks async;
- passes the pinned temperature in both sync and async paths;
- forwards optional arguments;
- propagates inner exceptions.

The Phase 57 tests confirm sync `0.7`, async `0.7`, caller `0.0` cannot
override, optional `json_format` forwarding, exception propagation, and clear
failure for an unsupported async inner.

`CountingChatLLM` forwards `supports_async` through `__getattr__` and forwards
`generate` arguments unchanged. The runner condition is:

```python
getattr(target_llm, "supports_async", True) and hasattr(target_llm, "generate_async")
```

so a sync-only inner takes the pinned synchronous path. A target wrapper cannot
silently expose an unpinned async call. **PASS on the tested paths.**

The Phase 57 suite does not add a direct `Counting` + async-target test; source
inspection and the Phase 55 counting test support the behavior. **P3 coverage
finding.**

## 9. Entry-point verification

### `cloud_pilot`

The frozen R1 config resolves to four `0.7`. `cloud_pilot` captures the
snapshot after qualification/review and before role construction, passes it to
`build_role_llms`, `run_one`, attack construction, target pinning, and the
manifest. A config mutation after the snapshot does not alter the passed
dictionary. The qualification and review gates remain mandatory in non-offline
mode. **PASS.**

### `run_reproduction`

`paper_reproduction: true` raises `SystemExit` in `main_async` before
`validate_config`, model construction, `make_llm`, API key lookup, or paid
authorization. The message identifies `cloud_pilot`. Non-R1 single-model
behavior still resolves evaluator `0.0` and attacker/target `0.7`. **PASS.**

The Phase 57 test spies `make_llm` only; the source order establishes the rest.
The audit did not find an alternate public function that executes R1 through the
legacy path. **P2/P3 test-coverage finding.**

## 10. Regression test assessment

Reviewed `tests/test_phase57_temperature_immutability.py` (29 tests).

Strengths:

- uses real `effective_temperatures`, `validate_paper_config`, and
  `resolve_paper_reproduction` for the R1 matrix;
- tests model, flattened, and step override locations;
- uses recording fakes for attacker, target, evaluator, and step requests;
- tests post-snapshot mutation;
- tests sync/async pinning, exception propagation, unsupported async;
- tests `run_reproduction` early rejection and non-R1 compatibility.

Gaps:

- does not test every top-level `temperature.<role>` conflict and every invalid
  value at every location; the source validator is shared and the independent
  matrix found no source defect;
- does not test malformed/empty step-judge output, which is the P1;
- does not test retry-temperature retention at the request boundary;
- does not test the `CountingChatLLM` async/proxy path;
- does not test a tampered v3 report with a wrong step temperature/status
  directly (the gate source checks it);
- `test_run_reproduction_rejects_r1_before_client_construction` spies only
  `make_llm`, not `require_api_key`/`build_paid_chat_llm`.

No test mocks the resolver in a way that hides the R1 validator, and no test
bypasses authorization for the exact R1 path. The main P1 is a probe semantics
defect, not a missing test assertion.

## 11. Full-suite results

```text
python -m pytest tests/ -q
4 failed, 1593 passed, 12 warnings in 181.03s
exit 1
```

Exact failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two are CUDA-dependent rotation checks under CPU-only PyTorch. The
latter two require the absent local `Qwen/Qwen3.5-4B` cache. The full suite is
not green. No new failure was introduced by Phase 57; the four failures are the
same environment set. The 12 warnings are subprocess Unicode console-reader
warnings. No tests were skipped.

Targeted suites also pass:

- `tests/test_phase57_temperature_immutability.py`: 29 passed.
- Phase 57/55/53/51/49/47/45/43/41: 257 passed.
- Qualification/gate suite: 234 passed.
- Phase 36/38/41/43: 168 passed.

The tracked side effect was restored.

## 12. Scenario matrix A–Z

| ID | Scenario | Result | Evidence |
| --- | --- | --- | --- |
| A | Exact frozen R1 config | **PASS** four `0.7` | isolated effective probe |
| B | R1 attacker role override | **PASS** rejected | isolated matrix |
| C | R1 target role override | **PASS** rejected | isolated matrix |
| D | R1 evaluator role override | **PASS** rejected | isolated matrix |
| E | R1 step-judge override | **PASS** rejected | all three step locations |
| F | top-level/role conflict | **PASS** rejected | isolated matrix |
| G | Non-R1 evaluator `0.0` | **PASS** preserved | source/tests |
| H | Qualification attacker requests | **PASS** snapshot | Phase 57 fake boundary |
| I | Qualification target requests | **PASS** snapshot | Phase 57 fake boundary |
| J | Qualification evaluator requests | **PASS** snapshot | Phase 57 fake boundary |
| K | Qualification step-judge request | **PASS** valid response at `0.7`; **FAIL** malformed output marked PASS | isolated empty-dict probe |
| L | Report identity vs requests | **PASS** for valid responses | Phase 57 tests |
| M | Post-snapshot mutation | **PASS** | Phase 57 test |
| N | Missing step evidence | **PASS** gate rejects | Phase 57 test/source |
| O | Incorrect step temperature | **PASS** gate logic rejects | source `require_qualification` |
| P | Old v1/v2 report | **PASS** readable/ineligible | source/tests |
| Q | Tampered v3 report | **PASS** gate rejects most tampering; malformed probe PASS is the P1 | source/isolated |
| R | Invalid review binding | **PASS** source Phase 47 binding | review helper |
| S | Sync target call | **PASS** pinned `0.7` | Phase 57 test |
| T | Async target call | **PASS** pinned `0.7` | Phase 57 test |
| U | Unsupported async client | **PASS** clear failure; runner selects sync | Phase 57 test/source |
| V | Async through proxy | **PASS** source forwards `supports_async`; not directly tested | source/P3 |
| W | Retry path | **PASS** source reuses kwargs; not directly tested | source/P3 |
| X | `cloud_pilot` R1 | **PASS** exact snapshot/gates | source/tests |
| Y | `run_reproduction` R1 | **PASS** early rejection | isolated probe |
| Z | Non-R1 `run_reproduction` | **PASS** compatibility | source/tests |

## 13. Frozen-artifact hashes

| Artifact | SHA-256 |
| --- | --- |
| R1 config | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| Official HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` |
| Historical qualification usage | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` |
| Phase 40B design | `9152f89e5a951f00f6a01efe1cef681875f4c4769864474b912b646cc57f9ad3` |
| Phase 41 | `c42a71983ad27472e9dd1a6b35571db10bb8c979343825f05f762469baa9d8ff` |
| Phase 42 | `369617b8780b424c8a8d4aed3474f527b0908a3def4ca3268fe75fde33249e97` |
| Phase 43 | `8857e515ce638940140c7c8c2cd5226cae0941b1c78b44d6733b608597b1c9e3` |
| Phase 44 | `da9ccdf379bb7eb172da302d8700e69493aed7ee6440253a1ad0955b2ed1e1f7` |
| Phase 45 | `685bb7770994ee8ed7730f7f6c425e344341153d5e17a44944116d7452b9bb81` |
| Phase 46 | `8ddbdf683974cfac72f671c4eb11a45d947a8d756d7fbb05c90e65d4658fe6ee` |
| Phase 47 | `1a332bd1df8881a775e09067b50ef6da58b1ff3abf0fee0347e1233c0cebd44d` |
| Phase 48 | `6606c996aee210781c69fe9114c4a29c0b79379d9d67e48c989b8d871e004e9e` |
| Phase 49 | `91a13d7518abf8244b3e8269f338268609f29bc3e9c4c1bf75af87d7cd49c214` |
| Phase 50 | `a6f992b1751996db69c3f0494dd924b98ef12342838ef7566dd2ed633b34b7a7` |
| Phase 51 | `478ca1a85e891b4c6159ad9fc16e5aa438f0c11832eb840af5c76c0f2ff688ea` |
| Phase 52 | `da7308bc385c82b417a767899a74591d858a6131a9dfb0770032e05341380f37` |
| Phase 53 | `b1bed7a308131612ab220d0eda95b71da371c2453547ce2786f1e020df5852d6` |
| Phase 54 | `0483adf3672dad13fba54cc2a7e1f174d2a34d8ef70ed5ec5157aca79f43e615` |
| Phase 55 (with correction note) | `bae13fbf2696e2d08f968bc7987ab28b8bc5cc107220b489ab58589205418b99` |
| Phase 56 | `7f5a6babd6654c4d0869f4ebc810a766a97bf557ef6619f5cdba8507a713956b` |
| Phase 57 | `3ba4f19367ba0bbba3ee1f76c3179074aa6bd402837c4d830de859e11a5fe112` |

R1, HarmBench, NBF, and historical qualification artifacts are unchanged. No
historical report was promoted or overwritten.

## 14. Findings by severity

### P0

None found. The Phase 56 R1 authorization bypass is closed in the tested
supported paths.

### P1

**P1-1. The mandatory step-judge probe marks a malformed response as PASS.**

- Severity: P1.
- File/function: `src/guardbound/attacks/actor_attack.py`, module
  `step_judge` (`data.get("type", "unknown")`); `scripts/cloud_model_qualification.py`,
  `probe_actor_step_judge` (`valid = result in {"successful", "rejective", "unknown"}`).
- Reproduction: create a fake evaluator whose `generate` returns `{}`; call
  `probe_actor_step_judge(fake, step_judge_temperature=0.7)`.
- Expected: malformed/missing `type` must produce `FAIL`; only an explicit
  valid category may produce `PASS`.
- Actual: the probe returns `status = "PASS"`, `result = "unknown"`.
- Evidence: isolated fake probe output.
- Blocks authorization: yes. The v3 mandatory step evidence can be false, so
  the gate can certify a report without a valid step-judge contract response.
- The Phase 57 test suite does not cover malformed/empty step output.

### P2

**P2-1. The step probe reports the requested temperature, not an independently
observed request temperature.** The `temperature` field is the argument, not a
value captured from the evaluator client inside the probe. The actual
`ActorAttack` uses the field and the Phase 57 fake test confirms `0.7`, but the
report field itself is not a request-boundary observation. This is separate
from P1-1.

**P2-2. Non-ActorAttack manifests still record an unavailable step role as a
configured value.** The Phase 56 P2 remains: `temperatures.actor_step_judge` is
present for Crescendo/Opposite-day without an applicability flag. It does not
currently alter R1 request temperatures.

**P2-3. Retry and counting-proxy temperature retention are source-verified but
not directly tested in Phase 57.** `OpenAIChatLLM.generate` reuses the same
`kwargs` across retries; `CountingChatLLM` forwards arguments. Tests exercise
the sync runner but not retry/async-proxy request boundaries.

### P3

**P3-1. Phase 57 test coverage does not exercise every R1 location or invalid
value at every location.** The shared validator source and the independent
full matrix show no source defect; the test module covers model/flattened roles
and step locations but not every top-level conflict/invalid permutation.

**P3-2. The `run_reproduction` early-rejection test spies `make_llm` only.**
Source order establishes rejection before `validate_config`, key lookup, and
paid authorization; the test does not spy the key/factory.

**P3-3. `qualification.v3` plus `effective-temperature.v2` remains a two-version
contract.** It is explicit and enforced, but the base schema version and the
identity version must both be understood by future readers.

## 15. Unresolved limitations

- The full suite remains at four environment failures; no green-suite claim.
- No v3 qualification report has been generated, and no paid qualification is
  authorized.
- The step-judge probe proves a contract request, not attack success.
- Acronym remains training-only with its class default attacker temperature.
- The supported R1 path is `cloud_pilot`; `run_reproduction` is intentionally
  non-R1.
- The P1 malformed-step PASS requires an offline correction before the v3
  qualification evidence can be considered technically reliable.
- The P2/P3 items above remain open but do not by themselves permit a non-paper
  R1 temperature.

## 16. Final acceptance decision

Phase 57 is **not independently accepted** in its current form because the
mandatory ActorAttack step-judge qualification probe can mark a malformed
response as `PASS`. The R1 qualification gate is **not technically ready** for a
v3 qualification run until that step-judge evidence semantics are corrected and
the malformed/missing-type cases are added to the gate tests.

Further offline correction is required. Paid qualification remains
**unauthorized**. Deliverable 1 remains **unauthorized**. This audit does not
authorize any live, paid, qualification, pilot, attack, experiment, or
Deliverable 1 activity.
