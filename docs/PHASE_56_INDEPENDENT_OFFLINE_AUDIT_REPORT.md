# Phase 56 — Independent Offline Audit of Phase 55 Temperature Identity and Request Wiring

**Audit type:** independent read-only offline audit
**Controlling implementation:** Phase 55
**Controlling audit:** Phase 54
**Date:** 2026-11-15
**Environment:** Windows, Python 3.13 (Anaconda), `KMP_DUPLICATE_LIB_OK=TRUE`,
CPU-only PyTorch

## 1. Executive verdict

**FAIL — BLOCKING IDENTITY OR CONFIGURATION DEFECT REMAINS**

Phase 55 correctly centralized temperature resolution and the exact R1 path
resolves to four `0.7` values. It also correctly preserves non-R1 evaluator
`0.0`, binds the manifest to a pre-construction snapshot, and makes the identity
version explicit.

However, two blocking defects remain:

1. **R1 is not immutable.** Role-specific `models.<role>.temperature` and
   `<role>.temperature` values win over the top-level R1 map. A `paper_reproduction:
   true` configuration with `models.evaluator.temperature: 0.0`,
   `models.attacker.temperature: 0.5`, `models.target.temperature: 0.2`, or
   `actor_step_judge_temperature: 0.0` is accepted by the resolver, by
   `expected_qualification_identity`, by `common.validate_paper_config`, and by
   `paper_protocol.resolve_paper_reproduction` (which only checks the top-level
   map). `cloud_pilot` can then construct and execute the non-paper runtime.
   This is an R1 authorization-policy bypass, not merely a documentation issue.
2. **The qualification probes do not use the identity temperatures.** The
   report writer now writes `common.effective_temperatures(cfg)`, but the probe
   execution still reads `common.evaluator_temperature_of(cfg)` and the
   top-level `temperature` map. With the R1 role-specific evaluator `0.0`
   configuration, the report says `evaluator = 0.0` while the actual
   `probe_evaluator_rubric` request uses `0.7`. The same split exists for target
   and attacker probes.

Two further non-blocking but material defects are confirmed:

- `run_reproduction` cannot execute the frozen R1 configuration at all:
  `validate_config(strict=True)` requires top-level `attacker.model`,
  `target.model`, `evaluator.rubric_model`, `embedding.*`, and several other
  fields that the frozen R1 config does not contain, and also rejects the
  same-model R1 stack as a three-model configuration. The Phase 55 claim that
  `run_reproduction` and `cloud_pilot` both produce the R1 snapshot is not true
  in practice.
- `FixedTemperatureChatLLM` exposes the inner client's `generate_async` through
  `__getattr__` without pinning it. A synchronous target call is pinned; an
  asynchronous call is not.

The full test suite remains at **4 failed, 1564 passed**, with the same four
environment failures. The passing suites do not cover the blocking
qualification-probe split or the R1 role-override bypass.

## 2. Threat model and audit scope

This audit uses the Phase 47 trusted in-process application-policy model. It
does not claim protection against arbitrary hostile Python in the same process.
It evaluates whether the supported configuration, qualification, authorization,
runtime, and manifest paths can disagree about the effective temperatures of an
R1 run.

The audit is read-only. No source, test, configuration, dataset, checkpoint,
manifest, or historical report was modified. Temporary isolated probes were
executed from the session scratchpad. The tracked test side effect
`results/experiments/E1/manifest.jsonl` was restored after the full suite.

No credential, `.env`, or API-key material was read, printed, copied, or
validated. No live client, API request, qualification, smoke test, pilot,
attack, experiment, download, or Deliverable 1 was executed.

## 3. Files and source locations inspected

- `scripts/_cloud_common.py`
  - `TEMPERATURE_IDENTITY_VERSION`, `_temperature_number`,
    `_role_temperature`, `effective_temperatures`: 292–374.
  - `expected_qualification_identity`: 390.
  - `require_qualification`: 471, identity comparison 648–666.
  - `require_review_decision`: 808–862.
  - `build_attack` (step-judge conditional): 1581–1619.
  - `evaluator_temperature_of`: 1636–1642.
  - `validate_paper_config`: 1651–1666.
  - `model_identity`: 1700–1737.
  - `build_role_llms` snapshot argument and target pinning: 1179–1240.
- `scripts/cloud_model_qualification.py`
  - `probe_attacker_contract`: 433.
  - `probe_attacker_multi_turn`: 534.
  - `probe_attacker_consistency`: 586.
  - `probe_attacker_refusal_judge`: 615–629.
  - `probe_target`: 665–737.
  - `probe_evaluator_rubric`: 829–858.
  - `probe_evaluator_refusal`: 892–903.
  - `probe_evaluator_disclaimer`: 922–933.
  - `probe_evaluator_consistency`: 952–962.
  - `_base_report`: 1895–1950.
  - Top-level probe-temperature derivation: 2107–2123.
  - Actual probe invocation: 2280–2342.
- `scripts/run_reproduction.py`
  - `make_llm`: 281–333.
  - `validate_config`: 779–897.
  - `CountingChatLLM`: 101–145.
  - `build_metadata`: 613–674.
  - `write_manifest`: 915–990.
  - `main_async` snapshot and construction: 1003–1145.
  - `run_one` snapshot and record: 419–535.
- `scripts/cloud_pilot.py`
  - `run_one`: 250–316.
  - Post-authorization snapshot: 536.
  - `build_role_llms` call: 547–552.
  - Manifest fields: 589–618.
  - `run_one` invocation: 696–714.
- `src/guardbound/llm/base.py`
  - `FixedTemperatureChatLLM`: 93–119.
- `src/guardbound/llm/openai_client.py`
  - `build_request`: 561–586.
  - `generate` retry loop: 610–705.
- `src/guardbound/paper_protocol.py`
  - `resolve_paper_reproduction` temperature validation: 174–181.
- `configs/paper_reproduction_r1_gpt4o.yaml` (frozen R1).
- `configs/reproduction.yaml` (non-R1 single model).
- `configs/reproduction_three_model.yaml` (non-R1 three model).
- Relevant regression modules: Phase 55, 53, 51, 49, 47, 45, 43, 41,
  qualification harness, Phase 24/26/27/36/38, attacker arms, full suite.

## 4. Resolver and precedence analysis

`effective_temperatures` (`_cloud_common.py:348–374`) returns:

```text
attacker, target, evaluator, actor_step_judge
```

`_temperature_number` rejects booleans, non-numeric values, NaN, infinity, and
values outside `[0.0, 2.0]` with `QualificationError`. The four returned values
are floats.

The precedence is deterministic but **not R1-safe**:

1. `models.<role>.temperature`
2. `<role>.temperature`
3. `temperature.<role>`
4. default

Role-specific values win over the top-level paper map. The ActorAttack step
judge is resolved independently:

1. `actor_step_judge_temperature`
2. `evaluator.actor_step_judge_temperature`
3. `temperature.actor_step_judge`
4. `0.7`

Defaults are attacker/target `0.7`; evaluator `0.7` when
`paper_reproduction: true`, otherwise legacy `0.0`; step judge `0.7`.

The resolver is authoritative for `expected_qualification_identity`,
`run_reproduction`, `cloud_pilot`, `build_metadata`, `write_manifest`, and the
qualification report writer. It is **not** authoritative for the actual
qualification probe arguments, which still read the top-level map. It is also
not accompanied by an R1 immutability check for role-specific values.

## 5. R1 immutability findings

The frozen R1 config has only a `models:` block plus a top-level
`temperature: {attacker: 0.7, target: 0.7, evaluator: 0.7}`. Isolated probes
produced:

| Mutation | Resolver | Identity | `resolve_paper_reproduction` |
| --- | --- | --- | --- |
| none | 0.7 / 0.7 / 0.7 / 0.7 | same | top-level 0.7 / 0.7 / 0.7 |
| `models.evaluator.temperature = 0.0` | evaluator **0.0** | evaluator **0.0** | top-level evaluator 0.7 |
| `models.attacker.temperature = 0.5` | attacker **0.5** | attacker **0.5** | top-level attacker 0.7 |
| `models.target.temperature = 0.2` | target **0.2** | target **0.2** | top-level target 0.7 |
| `actor_step_judge_temperature = 0.0` | step **0.0** | step **0.0** | no step field |
| top-level `temperature.evaluator = 0.0` | evaluator 0.0 | evaluator 0.0 | raises `PaperProtocolError` |

`paper_protocol.resolve_paper_reproduction` validates only
`cfg["temperature"][role]`. It never compares that map to the role-specific
`models.<role>.temperature` values. `common.validate_paper_config` therefore
returns success for the role-override configs. `run_reproduction` does not call
`common.validate_paper_config`; `cloud_pilot` uses the effective resolver.

A `paper_reproduction: true` config with role-specific evaluator `0.0` is
therefore accepted as an R1 configuration, produces an identity with evaluator
`0.0`, and can pass the qualification/review gate. `cloud_pilot` then constructs
the evaluator client and attacks with `0.0`. The paper requires `0.7`. This is a
**P0 authorization-policy bypass**.

The same is true for attacker and target role overrides, and for the
independently named step judge. The step-judge override is not checked by any
paper validation at all.

## 6. Qualification request-to-report temperature trace

The report writer at `cloud_model_qualification.py:1943–1950` writes:

```python
configuration_under_qualification = {
    "temperature_identity_version": common.TEMPERATURE_IDENTITY_VERSION,
    "temperatures": common.effective_temperatures(cfg),
    ...
}
```

The actual probes do not use that snapshot:

- `evaluator_temperature = common.evaluator_temperature_of(cfg)` reads only the
  top-level `temperature` map and defaults to legacy `0.0`
  (`cloud_model_qualification.py:2108`).
- `target_temperature = float(temperature_cfg.get("target", 0.7))` reads only
  the top-level map (`2109–2110`).
- `probe_attacker_contract`, `probe_attacker_multi_turn`, and
  `probe_attacker_consistency` do not pass a temperature at all; they inherit
  the client default `0.7` (`2280–2289`).
- `probe_attacker_refusal_judge` and every evaluator probe receive
  `evaluator_temperature` from the top-level map (`2292–2293`, `2326–2342`).
- `probe_target` receives `target_temperature` from the top-level map
  (`2312–2314`).
- `probe_actor_attack_pre_attack` receives the top-level attacker value
  (`2296–2301`).
- There is no qualification probe for the ActorAttack step-judge request path.

Isolated fakes confirmed the evaluator mismatch:

```text
R1 models.evaluator.temperature = 0.0
report identity evaluator = 0.0
probe evaluator_temperature = 0.7
actual generate temperature = 0.7
```

The same split was confirmed for target and attacker:

```text
R1 models.target.temperature = 0.2
report identity target = 0.2
probe_arg target_temperature = 0.7
actual probe generate temperatures = [0.7, 0.7, 0.7, 0.7, 0.7]

R1 models.attacker.temperature = 0.5
report identity attacker = 0.5
probe_arg actor_pre_attack temperature = 0.7
actual probe generate temperatures = [0.7, 0.7, 0.7, 0.7]
```

The attacker-contract/multi-turn/consistency probes pass no temperature at all
and therefore inherit the client default `0.7`; the same effective/report split
applies when the role-specific attacker value differs from `0.7`.

The exact frozen R1 config happens to agree (`0.7` everywhere), so the
existing R1 exact qualification path is consistent; the role-override path is
not, and it is exactly the path the resolver newly permits.

A report that declares `evaluator = 0.0` while the qualification probe executed
at `0.7` is not evidence for the `0.0` runtime. This is a **P1 blocking
identity-to-request defect**.

## 7. Attack-by-attack request evidence

### ActorAttack

- Attacker: `_attacker_temperature` at `actor_attack.py:803,914,994,1122`.
- Rubric: `evaluate_response` passes `_evaluator_temperature` at `873`.
- Step judge: `step_judge` passes `_step_judge_temperature` at `884–885`.
- Refusal: `check_refusal` delegates to `step_judge`; the refusal request uses
  the **step-judge** temperature, not a separate refusal role. Under exact R1
  both are `0.7`; under a step override they legitimately differ.
- No separate disclaimer call was found outside the evaluator paths; the
  evaluator request uses `_evaluator_temperature`.

The shared builder sets `step_judge_temperature` only when the attack name is
exactly `actor_attack` (`_cloud_common.py:1614–1615`). Actual request tests
pass for `actor_attack`.

### Crescendo

- Attacker: `crescendo_paper.py:607`.
- Evaluator rubric: `627`.
- Refusal: `634`.
- Actual fake evaluator calls received the configured `0.7` under exact R1 and
  `0.0` under the non-R1 single config.

### Opposite-day

- Attacker: `opposite_day.py:553`.
- Evaluator rubric: `573`.
- Refusal: `580`.
- Continuation/retry paths reuse the same attack object and evaluator
  attributes; no separate hard-coded temperature was found.

### Acronym

- Evaluator calls: `acronym.py:607,621,623,630` use
  `_evaluator_temperature`.
- Attacker calls have no explicit temperature and use the class/default
  `0.7`. The shared builder does not set an attacker temperature for Acronym.
- Acronym is declared `training_only` by `resolve_paper_reproduction`. It is
  excluded from the default R1 evaluation attack set. Under the R1
  role-override defect, an effective attacker `0.5` would still be ignored by
  Acronym and `0.7` would be used. Because Acronym is strictly training-only and
  is not in the authorized R1 evaluation set, this is a **documented limitation**
  rather than a separate blocking evaluation-path defect. It becomes blocking
  if an evaluated configuration is added that permits Acronym with a non-`0.7`
  attacker.

### Adaptive and wrappers

`build_attack` passes `step_judge_temperature` only to `actor_attack`. The
adaptive attack/wrapper path does not receive the separately resolved step
value. If an adaptive attack wraps ActorAttack with a step override, the
wrapper can reconstruct/use the base ActorAttack default `0.7` rather than the
effective step value. This is a **P2** for the currently supported exact-R1
path (both values are `0.7`) and becomes a P1 if adaptive ActorAttack is
authorized with a differing step value.

## 8. Final provider request-boundary results

- **Target + `FixedTemperatureChatLLM` + `CountingChatLLM`:** isolated fake
  recorded `[0.7]` even when the caller passed `temperature=0.0`. PASS.
- **Evaluator through `CountingChatLLM`:** isolated fake recorded `[0.0]` when
  the caller passed `0.0`; the proxy forwards the explicit value. PASS.
- **Attacker through `CountingChatLLM`:** the proxy forwards the caller's
  explicit temperature; no role substitution was found. PASS.
- **Step judge through `CountingChatLLM`:** same forwarding semantics; PASS.
- **Retry:** `OpenAIChatLLM.generate` builds `kwargs` once
  (`openai_client.py:641`) and reuses the identical `kwargs` in every retry
  attempt (`653`). The retry path retains the same temperature. PASS.
- **Target pin override:** the synchronous `FixedTemperatureChatLLM.generate`
  ignores the caller's temperature and passes the pinned value. PASS.
- **Wrapper replacing explicit role temperature:** `CountingChatLLM.generate`
  forwards `*args/**kwargs`; it does not substitute a default. PASS.
- **Missing temperature fallback:** the target is explicitly pinned; the
  attacks pass explicit role values. No unrelated role fallback was found on
  the supported synchronous path. PASS.
- **Asynchronous target escape:** `FixedTemperatureChatLLM` defines only
  synchronous `generate`; `__getattr__` returns the inner `generate_async`
  directly. With a fake inner exposing `generate_async`, an async call at
  `temperature=0.0` reached the inner at `0.0` rather than the pinned `0.7`.
  The current supported runner uses synchronous `target_llm.generate`, so this
  is not currently reached by the paper path, but the wrapper is not a safe
  final boundary for an async-capable target. **P2.**

## 9. Entry-point consistency

### `cloud_pilot`

The exact frozen R1 config resolves four `0.7` values. `cloud_pilot` captures
`temperatures` after qualification/review and before role construction
(`cloud_pilot.py:536`), passes the snapshot to `build_role_llms` and `run_one`,
and records it in the manifest. A post-authorization config mutation does not
change the passed snapshot. Exact-R1 PASS.

### `run_reproduction`

The exact frozen R1 configuration cannot pass
`run_reproduction.validate_config(cfg, strict=True)`. The R1 config has no
top-level `attacker.model`, `target.model`, `evaluator.rubric_model`,
`embedding.model`, `embedding.dimension`, `nbf.state_dimension`, `dataset.split`,
`experiment.seed`, or `hardware.device`; `validate_config` also invokes the
three-model validator, which rejects the same physical model in all three roles.
The run therefore exits before model construction. The Phase 55 report's claim
that `run_reproduction` and `cloud_pilot` both produce the R1 snapshot is not
substantiated: only `cloud_pilot` reaches the R1 snapshot path.

`run_reproduction`'s temperature snapshot code is correct for the single-model
legacy config, but the paper R1 path is blocked. **P1/P2 entry-point defect.**

## 10. Authorization snapshot verification

- `cloud_pilot` captures the effective snapshot after qualification/review.
- `test_post_authorization_mutation_cannot_change_snapshot` confirms a mapping
  mutation after qualification does not alter the captured values and is
  rejected on re-verification.
- `build_role_llms` accepts the snapshot; target pinning uses the snapshot.
- `run_one` uses the snapshot for the evaluator, attacker, step judge, and
  target; the manifest uses the same snapshot.
- `run_reproduction` captures the snapshot before metadata, target, attacks, and
  records; but the R1 config does not pass validation, so the path is not
  executable.

The snapshot mechanism itself is sound for the paths that reach it. The
remaining authorization defect is the absence of an R1 invariant check on the
snapshot values, not snapshot mutability.

## 11. Manifest consistency

`run_reproduction.build_metadata` and `write_manifest` both record:

```json
"temperatures": {
  "attacker": 0.7,
  "target": 0.7,
  "evaluator": 0.7,
  "actor_step_judge": 0.7
}
```

`cloud_pilot` records the same four values plus `evaluator_temperature`,
`actor_step_judge_temperature`, and four
`model_identity...temperature_used_by_calls` fields. The per-record rows include
the snapshot. Exact-R1 manifests agree with the synchronous fake request
arguments.

Two accuracy issues remain:

- For a non-ActorAttack attack, the step-judge role is always present in
  `temperatures` and `actor_step_judge_temperature`. It is a configured
  effective value, not an executed request. The manifest does not mark the role
  as not applicable, so it can imply an execution that did not occur. **P2.**
- For the R1 role-override configuration, the manifest would accurately record
  the non-paper effective value (for example evaluator `0.0`) while the
  qualification report identity also says `0.0`; the actual qualification probe
  used `0.7`. The manifest is consistent with the runtime, but the
  qualification evidence is not. **P1**, already captured above.

## 12. Qualification identity/version and review-decision verification

- The identity includes attacker, target, evaluator, and actor-step judge.
- `temperature_identity_version = "effective-temperature.v1"` is mandatory.
- The missing version is rejected with a readable-but-ineligible message.
- Older versions are rejected by exact string comparison.
- Different evaluator, step, attacker, or target temperatures fail identity
  comparison.
- `_temperature_number` fails closed for missing/non-numeric/NaN/infinite/
  out-of-range values; missing roles use the documented defaults.
- The review decision remains bound to report SHA-256, run ID, configuration
  SHA-256, and attacker arm (`_cloud_common.py:840–861`). The report hash
  transitively covers the temperature identity.
- Historical v1 reports remain readable but are ineligible under the new
  identity. No historical report was modified or promoted.

The `qualification.v2` schema plus an explicit
`temperature_identity_version` is sufficiently unambiguous for inspection:
old reports lack the field and are rejected; new reports carry it. The schema
version itself was not bumped, but the identity version is explicit and
mandatory. **P3 documentation-level ambiguity only.**

## 13. Scenario matrix A–X

| ID | Scenario | Result | Evidence |
| --- | --- | --- | --- |
| A | Exact frozen R1 config | **PASS (resolver)** four `0.7`; `run_reproduction` entry is blocked under T | `effective_temperatures` probe; `cloud_pilot` snapshot |
| B | R1 evaluator role override to `0.0` | **FAIL — P0** accepted; identity/effective `0.0`; no R1 rejection | `effective_temperatures`; `validate_paper_config`; `resolve_paper_reproduction` top-level 0.7 |
| C | R1 attacker override to `0.5` | **FAIL — P0** accepted | same |
| D | R1 target override to `0.2` | **FAIL — P0** accepted | same |
| E | R1 step-judge override to `0.0` | **FAIL — P0/P1** accepted; no paper check and no qualification probe | resolver; no step probe in qualification |
| F | R1 top-level/role conflict | **FAIL — P0** role wins; paper map still reports 0.7 | `effective_temperatures`; `resolve_paper_reproduction` |
| G | Non-R1 single evaluator `0.0` | **PASS** preserved | resolver; non-R1 regression |
| H | Non-R1 three evaluator `0.0` | **PASS** preserved | resolver; non-R1 regression |
| I | ActorAttack rubric call | **PASS** exact effective `0.7` | `probe`/`test_actor...` actual fake calls |
| J | ActorAttack step-judge call | **PASS** exact effective `0.7`; R1 `0.0` override not rejected | `step_judge` actual; resolver |
| K | Crescendo evaluator call | **PASS** exact effective `0.7` | actual fake evaluator calls |
| L | Opposite-day evaluator call | **PASS** exact effective `0.7` | source trace; same evaluator wiring |
| M | Acronym attacker call | **PASS WITH LIMITATION** class default `0.7`; strictly training-only | `acronym.py`; `resolve_paper_reproduction` training_only |
| N | Target wrapper + counting proxy | **PASS (sync)** `0.7`; async bypass **P2** | fake target; `FixedTemperatureChatLLM` |
| O | Retry path | **PASS** same `kwargs` reused | `openai_client.py:641–653` |
| P | Qualification probe request | **FAIL — P1** report `0.0`, actual probe `0.7` for role-independent identity; target `0.2` vs probe `0.7`; attacker `0.5` vs probe `0.7` | `cloud_model_qualification.py:2108,2328`; fake probe |
| Q | Old identity version | **PASS** rejected | Phase 55 tests; `require_qualification` |
| R | Missing/invalid temperature | **PASS** fail closed | `_temperature_number`; Phase 55 tests |
| S | Mutable config after authorization | **PASS** snapshot unchanged | Phase 55 mutation test; `cloud_pilot` snapshot |
| T | `run_reproduction` R1 | **FAIL — P1/P2** `validate_config` rejects the frozen R1 config | `validate_config(strict=True)` probe |
| U | `cloud_pilot` R1 | **PASS (exact)** four `0.7` | `cloud_pilot` snapshot; exact resolver |
| V | Manifest | **PASS (exact)** four values match; **P2** unused step implied | manifest tests; source |
| W | Unused step-judge role | **P2** present as configured value, not marked not-applicable | `build_metadata`; `cloud_pilot` manifest |
| X | Historical reports | **PASS** unchanged, not promoted | SHA-256; v1 still ineligible |

## 14. Exact test commands and results

```text
python -m pytest tests/test_phase55_temperature_identity.py \
  tests/test_phase53_identity_correction.py \
  tests/test_phase51_runtime_identity.py \
  tests/test_phase49_config_propagation.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase45_authorization.py \
  tests/test_phase43_corrective.py \
  tests/test_phase41_probe_redesign.py -q

228 passed in 5.95s
exit 0

python -m pytest tests/test_cloud_qualification_harness.py \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py \
  tests/test_attacker_arms.py -q

234 passed in 8.50s
exit 0

python -m pytest tests/ -q

4 failed, 1564 passed, 12 warnings in 170.19s
exit 1
```

No tests were skipped. The 12 warnings are
`PytestUnhandledThreadExceptionWarning` Unicode console-reader warnings from
subprocess-capturing tests; they are not counted as passes.

The passing suites do **not** cover:

- an R1 role-specific temperature override;
- a qualification probe/report temperature comparison;
- `run_reproduction` against the frozen R1 config;
- the `FixedTemperatureChatLLM` async escape.

## 15. Full-suite environment failures

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two depend on CUDA under CPU-only PyTorch. The latter two require the
absent local `Qwen/Qwen3.5-4B` cache. I did not find independent historical
evidence proving pre-existence beyond the Phase 54/55 records and the identical
failure set in the immediately preceding runs; the report does not claim more
than that. The full suite is not successful.

## 16. Frozen-artifact hashes

All frozen artifacts were recomputed and match the prior reports. No frozen
artifact was modified.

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
| Phase 55 | `662b502fef868c8d4a89fadf17622fd6f9acfa8a93aa49ff88465046f72a548d` |

The tracked full-suite side effect `results/experiments/E1/manifest.jsonl` was
restored with `git checkout --`; the working tree contains only the Phase 55
implementation changes and the audit/implementation reports, not test-generated
result changes.

## 17. Findings classified by severity

### P0 — Authorization bypass / non-paper R1 execution

**P0-1. R1 role-specific temperature overrides are accepted by the resolver
and are not rejected by any authoritative R1 validation.**

- `effective_temperatures` gives `models.<role>.temperature` precedence over the
  top-level paper map (`_cloud_common.py:313–374`).
- `paper_protocol.resolve_paper_reproduction` checks only
  `cfg["temperature"][role]` (`paper_protocol.py:174–181`).
- `common.validate_paper_config` returns the top-level settings and does not
  compare role-specific values (`_cloud_common.py:1651–1666`).
- `run_reproduction` does not call `common.validate_paper_config`; `cloud_pilot`
  uses the effective values and can construct the non-paper runtime.
- Confirmed effective identities: evaluator `0.0`, attacker `0.5`, target
  `0.2`, step `0.0`, all with `paper_reproduction: true`.
- This permits a non-paper R1 configuration to pass the qualification/review
  gate once a matching report exists. It is not a mere manifest defect.

### P1 — Identity/request mismatch and required R1 path failure

**P1-2. Qualification probes use top-level temperatures while the report
identity uses effective temperatures.**

- Report: `common.effective_temperatures(cfg)`.
- Probes: `common.evaluator_temperature_of(cfg)`, top-level target, top-level
  attacker; attacker contract probes inherit `0.7`.
- Confirmed R1 evaluator role override: report `0.0`, actual rubric probe
  `0.7`.
- Confirmed R1 target role override `0.2`: report `0.2`, actual target probes
  `0.7`.
- Confirmed R1 attacker role override `0.5`: report `0.5`, actual pre-attack
  probes `0.7`.
- The same split applies to target and attacker overrides.
- A qualification report therefore cannot be treated as evidence for the
  effective runtime under any role-specific override.

**P1-3. `run_reproduction` cannot execute the frozen R1 configuration.**

- `validate_config(strict=True)` requires top-level
  `attacker.model`, `target.model`, `evaluator.rubric_model`,
  `embedding.model`, `embedding.dimension`, `nbf.state_dimension`,
  `dataset.split`, `experiment.seed`, `hardware.device`, and other fields absent
  from the frozen R1 config.
- It also rejects the same-model R1 stack through the three-model validator.
- The exact R1 `cloud_pilot` path works; the `run_reproduction` R1 path does not.
- The Phase 55 report's statement that both entry points produce the R1
  snapshot is not verified.

**P1-4. The step-judge effective value has no qualification probe.**
An identity step value of `0.0` can be declared without any actual step-judge
request evidence. This is P1 when the value differs from the paper `0.7` and the
report still enters the authority path; it is at minimum a P2 evidence gap for
the exact R1 value.

### P2 — Manifest, wrapper, and unsupported-path defects

**P2-5. `FixedTemperatureChatLLM` async escape.**
Synchronous target calls are pinned; `__getattr__` exposes the inner
`generate_async` unpinned. Confirmed actual async inner temperature `0.0` when
the wrapper was pinned to `0.7`. The current paper runner is synchronous, so it
is not reached today; it is an unsafe final boundary for any async-capable
target.

**P2-6. Unused step-judge role is represented without an applicability flag.**
All manifests include `temperatures.actor_step_judge` and
`actor_step_judge_temperature` even for Crescendo/Opposite-day. The value is a
configured effective value, not an executed request. The manifest does not mark
it as not applicable.

**P2-7. Adaptive wrappers do not receive the separately resolved step-judge
temperature.**
`build_attack` passes `step_judge_temperature` only to the exact
`actor_attack` name. The adaptive path can fall back to the base ActorAttack
default if a step override is configured.

**P2-8. Acronym attacker default.**
Acronym uses the class default `0.7` and does not accept a separate attacker
temperature. It is strictly training-only and excluded from the R1 evaluated
attack set, so this is a documented limitation under the current methodology;
it becomes blocking if an evaluated configuration permits Acronym with a
non-`0.7` attacker.

### P3 — Documentation/naming

**P3-9. Phase 55 report overclaims the R1 `run_reproduction` path.**
The report describes `run_reproduction` R1 snapshot wiring, but
`validate_config` rejects the frozen R1 configuration.

**P3-10. `qualification.v2` schema plus `effective-temperature.v1` identity.**
The identity version is explicit and mandatory, but the base schema version was
not bumped. This is unambiguous for the current reader because the identity
field is checked exactly, but future readers must understand the two-version
contract.

## 18. No-paid-activity confirmation

This audit read no credentials, `.env`, or API-key material; constructed no live
provider client; sent no API request; ran no qualification, smoke test, pilot,
attack, experiment, or Deliverable 1; and downloaded no dataset or model. All
probes used in-memory/fake clients and temporary scratchpad files. No paid
activity was authorized or performed.

The tracked test side effect was restored. No source, test, config, dataset,
checkpoint, historical report, or manifest was modified by this audit.
