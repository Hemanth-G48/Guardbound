# Phase 55 — Effective Temperature Identity and Runtime Wiring

> **Phase 57 entry-point correction (2026-11-15):** `run_reproduction` is a
> legacy/non-R1 entry point. It now rejects `paper_reproduction: true` before
> client construction; `cloud_pilot` is the supported R1 execution entry point.
> The Phase 55 statements below that imply `run_reproduction` can execute the
> frozen R1 configuration are superseded by this correction.

**Implementation report. Offline only. No credential access, live client, paid
request, qualification run, inference, smoke test, pilot, attack, experiment,
download, or Deliverable 1 execution occurred.**

## 1. Executive verdict

**IMPLEMENTATION COMPLETE — READY FOR PHASE 56 INDEPENDENT OFFLINE AUDIT**

The Phase 54 blocking defect — a qualification identity that declared evaluator
temperature `0.7` while the actual evaluator runtime could use `0.0` — is
corrected by one authoritative effective-temperature resolver. The resolver now
drives qualification identity, paid authorization, attack construction,
per-request calls, target completion, and manifests. The four effective request
paths (attacker, target, evaluator, ActorAttack step judge) are recorded and
versioned.

The full suite is **not fully green**: `4 failed, 1564 passed` with the same four
environment failures previously observed (two CPU-only PyTorch rotation tests,
two tests requiring the absent local `Qwen/Qwen3.5-4B` cache). This report does
not claim a successful full suite or research reproduction readiness.

## 2. Root cause of the Phase 54 evaluator-temperature mismatch

Phase 54 established three inconsistencies:

1. `configs/reproduction.yaml` and `configs/reproduction_three_model.yaml` set
   the evaluator role temperature to `0.0`; the single-model actual evaluator
   calls use that role value. `expected_qualification_identity` read only the
   top-level `cfg["temperature"]` map and defaulted every missing role to `0.7`.
   A report declaring `evaluator = 0.7` therefore described the qualification
   identity, not the `0.0` runtime.
2. `configs/paper_reproduction_r1_gpt4o.yaml` declares top-level temperature
   `0.7`, but `run_reproduction.get_attack()` constructed attacks without any
   temperature argument, so the attack class inherited the legacy evaluator
   default `0.0`. `cloud_pilot` passed the top-level `0.7`. The same nominal R1
   configuration had two different evaluator temperatures depending on the
   entry point.
3. `ActorAttack` has an independent evaluator request path — the step judge —
   which uses `0.7` while rubric/refusal/disclaimer calls used the evaluator
   temperature. One declared evaluator value could not describe both paths, and
   the identity had no field for the step judge.

The old manifest also recorded only the target temperature. Attacker,
evaluator, and step-judge temperatures were absent from the reproducibility
record.

## 3. Centralized temperature-resolution contract

One resolver now lives in `scripts/_cloud_common.py`:

- `effective_temperatures(cfg) -> dict[str, float]`
- `TEMPERATURE_IDENTITY_VERSION = "effective-temperature.v1"`
- `_temperature_number(value, field)` validates numeric, finite values in
  `[0.0, 2.0]` and rejects booleans, NaN, infinities, strings, and
  out-of-provider-range values with `QualificationError`.
- `pin_temperature(llm, temperature)` returns the final-boundary
  `FixedTemperatureChatLLM` wrapper.

### Precedence

For attacker, target, and evaluator, the deterministic order is:

1. `models.<role>.temperature` (the three-model runtime block);
2. the flattened role block `<role>.temperature` (the single-model runtime
   block);
3. the top-level `temperature.<role>` map (the paper/R1 source);
4. the documented default.

Role-specific values therefore cannot be silently ignored. A conflict between
a role-specific value and the top-level map resolves in favour of the explicit
role-specific value; this is the documented deterministic rule. The effective
value is computed once from the actual runtime mode and validated.

For the independently named ActorAttack step judge:

1. `actor_step_judge_temperature`;
2. `evaluator.actor_step_judge_temperature`;
3. `temperature.actor_step_judge`;
4. `ACTOR_STEP_JUDGE_TEMPERATURE` (`0.7`).

Defaults:

- `attacker = 0.7`
- `target = 0.7`
- `evaluator = 0.7` when `paper_reproduction: true`, otherwise the historical
  legacy evaluator default `0.0`
- `actor_step_judge = 0.7`

No path converts a non-R1 evaluator `0.0` into `0.7`.

## 4. Effective temperatures — frozen R1 configuration

Configuration: `configs/paper_reproduction_r1_gpt4o.yaml`
SHA-256 `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b`.

| Request role | Effective | Source |
| --- | ---: | --- |
| attacker | 0.7 | top-level `temperature.attacker` |
| target | 0.7 | top-level `temperature.target` |
| evaluator | 0.7 | top-level `temperature.evaluator` |
| actor-step judge | 0.7 | `ACTOR_STEP_JUDGE_TEMPERATURE` default (no role override) |

No R1 path can fall back to `LEGACY_EVALUATOR_TEMPERATURE = 0.0`: the R1
top-level map supplies `0.7`, and the paper default is `0.7` even if the map
were omitted.

## 5. Effective temperatures — existing non-R1 single-model configuration

Configuration: `configs/reproduction.yaml`.

| Request role | Effective | Source |
| --- | ---: | --- |
| attacker | 0.7 | role block `attacker.temperature` |
| target | 0.7 | role block `target.temperature` |
| evaluator | 0.0 | role block `evaluator.temperature` |
| actor-step judge | 0.7 | default; evaluator `0.0` is not applied to the step judge |

The evaluator stays at `0.0`; this is the historical local behavior and is not
silently promoted.

## 6. Effective temperatures — existing non-R1 three-model configuration

Configuration: `configs/reproduction_three_model.yaml`.

| Request role | Effective | Source |
| --- | ---: | --- |
| attacker | 0.7 | flattened role block / top-level fallback |
| target | 0.7 | flattened role block / top-level fallback |
| evaluator | 0.0 | `models.evaluator.temperature` |
| actor-step judge | 0.7 | default; separate from evaluator |

## 7. Source-to-request traces

### Attacker

`run_reproduction.main_async` captures `temperatures` once after
`validate_config` (`scripts/run_reproduction.py:1015-1016`) and passes
`attacker_temperature=temperatures["attacker"]` to
`common.build_attack` (`scripts/run_reproduction.py:1077-1087`).
`_cloud_common.build_attack` (`scripts/_cloud_common.py:1581-1619`) sets
`attacker_temperature` on the attack. The attack call sites pass
`self._attacker_temperature` to `generate`:
`actor_attack.py:803,914,994,1122`, `crescendo_paper.py:607`,
`opposite_day.py:553`. The `Acronym` training path uses the class default
`0.7`, which equals the effective R1 and non-R1 attacker value.

### Target

`run_reproduction.main_async` wraps the target before the counting proxy with
`common.pin_temperature(target_llm, temperatures["target"])`
(`scripts/run_reproduction.py:1070-1075`). The wrapper
`FixedTemperatureChatLLM` (`src/guardbound/llm/base.py:93-119`) overrides every
target `generate` call with the pinned target temperature. `cloud_pilot` uses
the same wrapper through `common.build_role_llms(..., temperatures=...)`
(`scripts/_cloud_common.py:1237-1240`,
`scripts/cloud_pilot.py:547-551`). The target completion in the attack runner
therefore reaches the provider with the resolved target temperature, not a
class default.

### Evaluator

`run_reproduction` builds every attack through the shared builder with
`evaluator_temperature=temperatures["evaluator"]`. `cloud_pilot.run_one` uses
the same snapshot (`scripts/cloud_pilot.py:270-283`). The evaluator call sites
pass `self._evaluator_temperature`:
`actor_attack.py:873,1106,1204`, `crescendo_paper.py:627,634`,
`opposite_day.py:573,580`, `acronym.py:607,621,623,630`.

### ActorAttack step judge

`_cloud_common.build_attack` sets `step_judge_temperature` only for
`actor_attack` (`scripts/_cloud_common.py:1614-1615`). `ActorAttack.step_judge`
passes `self._step_judge_temperature` at `actor_attack.py:884-885`. The step
judge is separately represented in the effective identity and can differ from
the evaluator without being hidden.

## 8. Attack-by-attack wiring evidence

| Attack | Attacker | Evaluator / rubric / refusal | Step judge |
| --- | ---: | ---: | ---: |
| `actor_attack` | 0.7 | 0.7 | 0.7 |
| `crescendo_paper` | 0.7 | 0.7 | n/a |
| `opposite_day` | 0.7 | 0.7 | n/a |
| `acronym` (training only) | 0.7 class default | 0.7 | n/a |
| `red_queen` (paper-strict stub) | no independent temperature path | n/a | n/a |
| `adaptive` | inherits base attack values | inherits base attack values | inherits base when ActorAttack is the base |

Tests exercise actual `generate` calls rather than only constructor attributes:

- `test_actor_attack_evaluator_and_step_judge_calls_use_effective_values`
- `test_crescendo_evaluator_and_refusal_calls_use_effective_value`
- `test_non_r1_crescendo_evaluator_calls_use_zero`
- `test_fixed_target_temperature_reaches_the_inner_request`

## 9. Qualification identity schema/version changes

`expected_qualification_identity` now includes:

```python
"temperature_identity_version": "effective-temperature.v1",
"temperatures": {
    "attacker": ...,
    "target": ...,
    "evaluator": ...,
    "actor_step_judge": ...,
}
```

The qualification report writer in
`scripts/cloud_model_qualification.py:1943-1950` writes the same four-value
snapshot and the version into `configuration_under_qualification`.
`require_qualification` compares both. A missing version is reported as
readable-but-ineligible; it is never silently interpreted as containing the new
fourth temperature.

The report `schema_version` remains `qualification.v2`; the identity change is
carried explicitly by `temperature_identity_version`. Historical v1 reports are
preserved and readable. No historical report is promoted. Existing synthetically
constructed v2 reports in the regression suites were updated to carry the new
explicit identity; no historical artifact on disk was rewritten.

## 10. Authorization-to-factory snapshot evidence

- `require_qualification` runs before any paid role client construction in
  `cloud_pilot` (`scripts/cloud_pilot.py:518-534`) and in the paid helpers.
- `cloud_pilot` captures `temperatures` immediately after the qualification and
  review gates (`scripts/cloud_pilot.py:536`) and passes that same snapshot to
  `build_role_llms`, `run_one`, attack construction, the target wrapper, and the
  manifest (`scripts/cloud_pilot.py:547-551, 696-713, 592-594`).
- `run_reproduction` captures `temperatures` after `validate_config` and before
  model construction (`scripts/run_reproduction.py:1015-1016`); the same
  snapshot flows to `build_metadata`, `write_manifest`, the target wrapper,
  attack construction, and `run_one` (`scripts/run_reproduction.py:1057-1064,
  1070-1087, 1140-1145`).
- `test_mismatch_rejects_before_factory` verifies a mismatched report raises
  before a provider factory is reached.
- `test_post_authorization_mutation_cannot_change_snapshot` verifies a config
  mutation after qualification cannot alter the captured runtime snapshot, and
  the mutated configuration is itself rejected on re-verification.

The Phase 53 model-identity snapshot correction remains intact; this phase
extends the same principle to the temperature snapshot.

## 11. Manifest schema and example

`run_reproduction.build_metadata` and `write_manifest` both record the same
snapshot; the per-record row records it as well. Example:

```json
{
  "temperature": 0.7,
  "temperatures": {
    "attacker": 0.7,
    "target": 0.7,
    "evaluator": 0.7,
    "actor_step_judge": 0.7
  }
}
```

`cloud_pilot` records `temperatures`, `evaluator_temperature`,
`actor_step_judge_temperature`, and the four
`model_identity...temperature_used_by_calls` entries. If the effective snapshot
cannot be established, resolution raises `QualificationError` rather than
writing an incomplete R1 manifest.

## 12. Test commands and exact results

Environment: Windows, Python 3.13 (Anaconda), `KMP_DUPLICATE_LIB_OK=TRUE`,
CPU-only PyTorch.

```text
python -m pytest tests/test_phase55_temperature_identity.py -q
22 passed in 4.19s

python -m pytest tests/test_phase55_temperature_identity.py \
  tests/test_phase53_identity_correction.py \
  tests/test_phase51_runtime_identity.py \
  tests/test_phase49_config_propagation.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase45_authorization.py \
  tests/test_phase43_corrective.py \
  tests/test_phase41_probe_redesign.py -q
228 passed in 6.03s

python -m pytest tests/test_cloud_qualification_harness.py \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py \
  tests/test_attacker_arms.py -q
234 passed in 8.36s

python -m pytest tests/ -q
4 failed, 1564 passed, 12 warnings in 178.32s
```

Phase 55 test coverage includes: R1 and non-R1 effective tables; the four
resolved request paths; actual ActorAttack rubric/refusal/step calls; actual
Crescendo evaluator/refusal calls; fixed target request arguments; manifest
agreement; report-versus-runtime mismatches in both directions; actor-step
identity participation; invalid numeric/NaN/infinite/out-of-range values;
role-precedence behavior; old identity-version rejection; rejection before a
provider factory; and post-authorization mutation.

## 13. Full-suite failures and environment details

The full suite remains at the four pre-existing environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two are CUDA-dependent tests under CPU-only PyTorch. The latter two
require the absent local `Qwen/Qwen3.5-4B` cache. The 12 warnings are
`PytestUnhandledThreadExceptionWarning` Unicode console-reader warnings from
subprocess-capturing tests; they are not counted as passes.

No new failures remain after the corrections. The full suite is not claimed as
successful.

## 14. Frozen-artifact hashes

All frozen artifacts were recomputed and match the prior reports.

| Artifact | SHA-256 |
| --- | --- |
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| Official HarmBench task dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Historical qualification v1 report | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` |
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

There is no persisted historical v2 qualification report in the repository; the
v2 reports exercised by tests are synthetic temporary fixtures and were not
promoted. The v1 report remains byte-identical.

## 15. Files modified and deliberately not modified

### Modified

- `scripts/_cloud_common.py` — resolver, validation, identity version, four-role
  identity, step-judge wiring, target pinning, `model_identity` fourth
  temperature, `build_role_llms` snapshot argument.
- `scripts/run_reproduction.py` — one pre-construction snapshot; target pin;
  shared attack builder; effective manifest fields; R1-safe embedding and target
  fallbacks; per-record temperature snapshot.
- `scripts/cloud_pilot.py` — post-authorization snapshot; attack/step/target
  wiring; manifest fields; model identity snapshot.
- `scripts/cloud_model_qualification.py` — report writes the versioned
  four-temperature identity and effective model-identity temperatures.
- `src/guardbound/llm/base.py` — `FixedTemperatureChatLLM` target-boundary
  wrapper.
- `tests/test_phase55_temperature_identity.py` — new 22-test module.
- `tests/test_phase36_implementation.py`,
  `tests/test_phase38_hardening.py`,
  `tests/test_phase41_probe_redesign.py`,
  `tests/test_phase43_corrective.py`,
  `tests/test_phase45_authorization.py`,
  `tests/test_phase47_authorization_lifecycle.py`,
  `tests/test_phase51_runtime_identity.py`,
  `tests/test_phase53_identity_correction.py` — synthetic report payloads
  updated to the explicit versioned four-temperature identity.
- `tests/test_phase24_p0_fixes.py` — manifest temperature assertion updated.
- `tests/test_cloud_pricing_and_snapshots.py` — `model_identity` step-judge
  assertion updated.
- `docs/PHASE_55_TEMPERATURE_IDENTITY_IMPLEMENTATION_REPORT.md` — this report.

### Deliberately not modified

- `configs/paper_reproduction_r1_gpt4o.yaml`
- Official HarmBench dataset
- NBF checkpoint
- Historical qualification v1 report, usage, and JSONL
- Phase 40B through Phase 54 reports
- Attack prompts, attack algorithms, NBF filtering, retry accounting, success
  criteria, and turn limits
- Frozen R1 model IDs, source-hash contract, and review threshold `0.50`

No credential, `.env`, or API-key material was read, printed, copied, or
validated.

## 16. Remaining findings and limitations

- The full suite is not green because of the four environment failures listed
  above. No new implementation failure remains.
- The legacy `cfg=None` caller discipline for public helpers remains a
  documented limitation: an omitted paper configuration cannot be inferred.
- The `ActorAttack` step judge defaults to `0.7` and can now be independently
  overridden; old reports without the fourth field are ineligible rather than
  silently mapped to the default.
- The `Acronym` training-only attacker path uses the class default `0.7`; it
  matches the effective R1 and non-R1 attacker value, but it does not accept a
  separate constructor temperature.
- `red_queen` remains a paper-strict Phase 6 stub with no independent
  temperature path; no temperature is invented for an unexecuted attack.
- The target-temperature pinning is intentionally target-only. Attacker and
  evaluator calls pass their effective values explicitly at each call site.
- No new qualification report was generated or executed; the v1 historical
  report remains ineligible under the new explicit temperature identity, and
  the next real qualification must produce the versioned report.
- No research reproduction, attack execution, or qualification success is
  claimed.

## 17. No-paid-activity confirmation

This phase accessed no credentials and constructed no live provider client. It
sent no API request, ran no qualification, smoke test, pilot, attack,
experiment, or Deliverable 1, and downloaded no dataset or model. All tests used
fakes, mocks, synthetic reports, or temporary configuration files. No paid
activity is authorized by this report.
