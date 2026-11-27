# PHASE 54 — INDEPENDENT OFFLINE AUDIT OF PHASE 53 IDENTITY AND CONFIGURATION CORRECTIONS

**Phase:** 54 (independent read-only audit)
**Controlling implementation:** Phase 53
**Controlling audit:** Phase 52
**Verdict:** `FAIL — BLOCKING IDENTITY OR CONFIGURATION DEFECT REMAINS`

Phase 53 fixed the single-model evaluator **model-ID** mapping, evaluator construction, source
verification, CLI semantics, and authorization-to-factory snapshot. Those improvements are
confirmed. The audit nevertheless found a blocking **temperature identity** defect: the actual
evaluator calls use **0.0**, while `expected_qualification_identity` and the qualification report
use **0.7**. The gate therefore accepts a report that does not describe the actual runtime
evaluator configuration.

No paid activity, credential access, live client, inference, qualification, smoke test, pilot,
attack, experiment, download, or Deliverable 1 execution occurred.

---

## 1. Executive verdict

| Area | Result |
|---|---|
| Single-model evaluator model ID (`rubric_model`, not `model`) | **PASS** — actual schema resolves correctly |
| Evaluator LLM construction in the single path | **PASS** — built via gated `make_llm` |
| Three-model evaluator model ID | **PASS** — `models.evaluator.model` |
| Source path/hash verification | **PASS** for loader-recorded source; P2 for in-memory trust |
| Single/three CLI semantics | **PASS** — supported overrides applied, unsupported rejected |
| Authorization/construction snapshot | **PASS** — custom mapping flip blocked |
| Manifest evaluator model/subroles | **PASS** for model declarations/consumer |
| **Evaluator temperature identity** | **FAIL** — actual 0.0 vs identity/report 0.7 |
| R1 path temperature consistency | **FAIL** — `run_reproduction` evaluator 0.0; `cloud_pilot` 0.7 |
| Manifest temperature fields | **P2** — evaluator/attacker temperatures absent; target only |
| Phase 47 / 44 / 41 / 43 regressions | **PASS** |

The blocking finding is a real configuration-identity mismatch, not cosmetic metadata. The executed
single-model evaluator (rubric/refusal paths) receives temperature 0.0; the qualification identity
compares only the top-level temperature, which is absent in the single config and defaults to 0.7.
A valid report with 0.7 is accepted for a runtime that uses 0.0.

---

## 2. Threat model and scope

The Phase 47 trusted in-process application-policy model remains in force. This audit covers
trusted repository code and accidental/unsupported misuse; arbitrary hostile Python in the same
process is out of scope.

The audit was read-only. It used source inspection, the existing test suite, and isolated
temporary Python probes. The full test suite writes `results/experiments/E1/manifest.jsonl` as a
test side effect; I restored that file to HEAD afterward. No intentional source, test, config,
dataset, checkpoint, or historical report change was made.

---

## 3. Files and source locations inspected

| Area | Location |
|---|---|
| Single config | `configs/reproduction.yaml:70-98` (`attacker/target` 0.7; `evaluator.temperature: 0.0`; no top-level temperature) |
| Three-model local config | `configs/reproduction_three_model.yaml:92-118` (`models.evaluator.temperature: 0.0`; no top-level temperature) |
| R1 paper config | `configs/paper_reproduction_r1_gpt4o.yaml:73-88` (top-level temperatures 0.7; no role-level temperature) |
| Identity | `scripts/_cloud_common.py:expected_qualification_identity` (temperatures from top-level `cfg["temperature"]`) |
| Evaluator temperature helper | `scripts/_cloud_common.py:1521-1527` (`evaluator_temperature_of`; top-level) |
| Cloud attack builder | `scripts/_cloud_common.py:1468-1508` (threads supplied evaluator/attacker temperatures) |
| Single/three runtime | `scripts/run_reproduction.py:319` (role temperature read but not used for client); `:1072` (`get_attack` without cfg temperatures) |
| Manifest | `scripts/run_reproduction.py:520,957` (target temperature only) |
| Attack evaluator calls | `src/guardbound/attacks/actor_attack.py:728-772,873,885,1106,1112`; `crescendo_paper.py:499-534,627,634`; `opposite_day.py:434-468,573,580`; `acronym.py:474-504,607-630` |
| Temperature constants | `src/guardbound/llm/base.py` (`DEFAULT_TEMPERATURE=0.7`, `LEGACY_EVALUATOR_TEMPERATURE=0.0`, `ACTOR_STEP_JUDGE_TEMPERATURE=0.7`) |
| Client request path | `src/guardbound/llm/openai_client.py` (`generate` uses the per-call temperature) |
| Phase 53 tests/report | `tests/test_phase53_identity_correction.py`; `docs/PHASE_53_OFFLINE_IDENTITY_CORRECTION_IMPLEMENTATION_REPORT.md` |

---

## 4. Actual single-model evaluator identity trace

The Phase 53 model-ID correction is real:

1. `_effective_role_models` reads the single-model evaluator from `evaluator.rubric_model`
   (`_cloud_common.py:238-282`).
2. `run_reproduction.make_llm` uses the effective evaluator model for role `evaluator`;
   it no longer reads `cfg["evaluator"]["model"]`.
3. `run_reproduction.main_async` constructs the single evaluator with `make_llm` and calls
   `set_evaluator_llm`; the attack classes' `get_evaluator_llm` returns that LLM.
4. `build_metadata`/`write_manifest` record the effective evaluator model and declared-vs-consumer
   subroles.
5. The three-model path continues to use `models.evaluator.model`.

The independent probe confirmed the single evaluator model is resolved from `rubric_model`; the
Phase 52 `missing evaluator` failure is gone. The **model-ID** part of Phase 53 is a PASS.

---

## 5. Attacker, target, and evaluator temperature trace

### 5.1 Identity

`expected_qualification_identity` builds:

```python
temperatures = {
    role: float(temperatures.get(role, 0.7))
    for role in ("attacker", "target", "evaluator")
}
```

where `temperatures = cfg.get("temperature") or {}`. It does not read role-level
`attacker.temperature`, `target.temperature`, or `evaluator.temperature`.

Actual values:

| Config | Top-level | Role-level evaluator | Identity evaluator | Identity attacker/target |
|---|---|---|---|---|
| `reproduction.yaml` | absent | **0.0** | **0.7** | 0.7 |
| `reproduction_three_model.yaml` | absent | **0.0** | **0.7** | 0.7 |
| `paper_reproduction_r1_gpt4o.yaml` | 0.7 all | absent | 0.7 | 0.7 |

### 5.2 Actual attack constructors

`run_reproduction.main_async` calls `get_attack(attack_key)` without temperature args
(`run_reproduction.py:1072`). The attack constructors use their class defaults:

* `ActorAttack`: `_evaluator_temperature=0.0`, `_step_judge_temperature=0.7`,
  `_attacker_temperature=0.7`.
* `CrescendoAttackPaper`: `_evaluator_temperature=0.0`, `_attacker_temperature=0.7`.
* `OppositeDayAttack`: `_evaluator_temperature=0.0`, `_attacker_temperature=0.7`.
* `AcronymAttack`: `_evaluator_temperature=0.0`.

The independent probe confirmed those values for all three configs. The single-model
rubric/refusal evaluator calls therefore execute at **0.0**, while the identity says **0.7**.
The actor-step judge uses 0.7, so the evaluator subroles are themselves split between 0.0 and 0.7
under a single declared evaluator temperature.

### 5.3 R1 path discrepancy

* `paper_reproduction_r1_gpt4o.yaml` has top-level evaluator 0.7.
* `_cloud_common.build_attack` accepts an explicit `evaluator_temperature`; the `cloud_pilot`
  path supplies the configured 0.7.
* `run_reproduction` uses `get_attack` with no temperature args, so the R1 evaluator executes at
  **0.0** through that supported script.
* The qualification identity is 0.7 for both paths. The R1 runtime is therefore path-dependent:
  0.7 through `cloud_pilot`, 0.0 through `run_reproduction`. The report cannot describe both.

### 5.4 Manifest

`build_metadata` records no temperature fields (the probe returned `temperature: None`).
`write_manifest` records only `cfg["target"].get("temperature")`; the attacker and evaluator
temperatures are absent. The manifest therefore cannot demonstrate that the actual factory/client
temperature matches the report.

### 5.5 Cases

| Case | Result |
|---|---|
| A exact single R1 (actual schema) | evaluator identity 0.7 vs actual 0.0 → **FAIL** |
| B evaluator 0.7→0.0 | old 0.7 report still accepted; actual 0.0 → **FAIL** |
| C attacker 0.5 | config role 0.5 ignored; attack stays 0.7; old report remains valid for actual 0.7; config/identity inconsistency P2 |
| D target 0.5 | config role 0.5 ignored; target calls remain 0.7; P2 |
| E missing role temperature | identity defaults 0.7; evaluator attack defaults 0.0; **FAIL** |
| F conflicting top-level/role | identity uses top-level; actual uses role/default; P2/P1 |
| G CLI | no temperature CLI; model overrides handled; P |
| H manifest equals runtime | evaluator/attacker absent; target only; P2 |

**Conclusion:** the actual R1/single evaluator temperature cannot be described by the current
identity. The task's rule applies: a temperature discrepancy that changes the actual runtime
relative to the report is blocking.

---

## 6. Evaluator subrole consumer analysis

| Function | Config field | Actual model | Actual client | Actual temperature | R1/single use | In identity |
|---|---|---|---|---|---|---|
| Rubric | `evaluator.rubric_model` | rubric model | shared evaluator LLM | **0.0** (run_reproduction) | yes | model yes / temp no |
| Refusal | `evaluator.refusal_model` | rubric model (single) | shared evaluator LLM | **0.0** | yes | model declaration/consumer; temp no |
| Disclaimer | `evaluator.disclaimer_model` | rubric model (single) | shared evaluator LLM | **0.0** | attack-dependent | declaration/consumer; temp no |
| Actor-step judge | `evaluator.actor_step_judge_model` | rubric model (single) | shared evaluator LLM | **0.7** | ActorAttack | declaration/consumer; temp no |
| Final scoring | `evaluator` LLM | rubric model (single) | shared evaluator LLM | **0.0** | yes | model yes / temp no |

The single-model subroles do **not** construct separate models; the Phase 53 model-routing claim
holds. The shared evaluator client is used for all functions. The **temperature** is not uniform:
rubric/refusal/score calls are 0.0 while the step judge is 0.7, yet the identity contains one
evaluator temperature of 0.7. This is a blocking identity mismatch.

The three-model path routes all `evaluators.*` to `models.evaluator`; `validate_three_model`
enforces that routing. The model consumer is correct; the temperature is still 0.0 under
`run_reproduction` and 0.7 under `cloud_pilot`.

---

## 7. Source-hash and loader-contract results

`require_verified_source` (`_cloud_common.py`) requires `_source_path` and `_source_sha256`,
rejects missing values, re-hashes the file, and rejects a mismatch. The loaders record the path
and file hash. Results:

| Case | Result |
|---|---|
| L correct loaded source + matching report | pass |
| M modified source after loading | rejected (`hash changed`) |
| N missing source path/hash | rejected |
| N fabricated hash | rejected against file |
| O hand-built valid path/hash but altered in-memory content | source check passes; model/temperature identity must catch the change; see limitation |
| P stale report source hash | rejected |
| Q evaluator temperature mismatch | **not rejected** — blocking |

The source check is a file-identity check, not a proof of arbitrary in-memory object integrity.
A hand-built config can point at a valid file/hash and differ in memory; the effective report
identity must still catch model/temperature differences. For model IDs it does; for the current
evaluator temperature it does not.

---

## 8. CLI override behavior

* Single-model `--target`/`--attacker` are applied before the guard; the evaluator is independent
  of `--target`; unsupported evaluator overrides are not silently accepted.
* Three-model `--target`/`--attacker` raise a clear `ValueError`; they are not silently ignored.
* The model passed to the factory is the model checked by the report for the model-ID tests.
* Temperature overrides are not a supported CLI; no temperature CLI bypass exists.

The CLI model behavior is a PASS. It does not fix the temperature identity.

---

## 9. Authorization-to-factory/client identity trace

The effective model snapshot is used for both authorization and construction:

* `require_paid_authorization` returns `effective_models`.
* `build_paid_role_llm`/`build_single_role_llm` construct from a copied role config with the
  effective model.
* `build_role_llms` builds from a copied models snapshot.
* The Phase 52 custom-mapping flip now constructs R1, not the later non-R1 answer.

This is confirmed by the Phase 53 `test_y_defensive_snapshot_blocks_mapping_flip` and independent
inspection. The snapshot fixes the **model** identity. It does not address temperature because the
temperature never enters the effective identity or the snapshot as a role-specific value.

---

## 10. Manifest consistency

The manifest records attacker/target/evaluator model IDs and `evaluator_subroles` with declared vs
consumer models. It does **not** record attacker/evaluator temperatures; `write_manifest` records
only target temperature. `build_metadata` has no temperature field. Therefore:

* declared evaluator fields vs actual consumer model: correct;
* declared evaluator temperature vs actual calls: not represented;
* attacker/target role temperatures: not represented;
* source hash and normalized `config_hash` are separate (P2 caller-trust limitation for in-memory
  configs).

This is a P2 manifest finding, and it reinforces the P1: the report cannot be audited against the
manifest for temperature.

---

## 11. Qualification and review-decision results

The v2 schema, mandatory probes, report identity, effective model comparison, structured-output
identity, source verification, exact 0.50 threshold, strict `<`, null rejection, and ten-field
review binding remain intact. Valid R1 decisions cannot authorize a non-R1 **model** identity.

The **temperature** comparison is incomplete: the identity has only top-level temperatures, so a
report with 0.7 passes while the actual evaluator is 0.0. The review decision is bound to that
report and therefore inherits the same temperature mismatch. It is not a decision-schema defect;
the report it authorizes does not describe the runtime evaluator temperature.

Phase 47 lifecycle, Phase 44 review-gate, Phase 41/43 probe/gate suites, and non-paper compatibility
pass.

---

## 12. Scenario matrix A–AB

| ID | Scenario | Result |
|---|---|---|
| A | Actual single schema exact R1 | model PASS; evaluator temp 0.0 vs identity 0.7 → **FAIL** |
| B | Non-R1 target with R1 report | model rejected; P |
| C | Non-R1 attacker with R1 report | model rejected; P |
| D | Non-R1 evaluator rubric with R1 report | model rejected; P |
| E | Evaluator subrole routing | shared LLM; rubric 0.0 / step 0.7 vs one identity 0.7 → **P1** |
| F | Missing/malformed rubric | fail closed; P |
| G | Target CLI override | applied; model check; P |
| H | Attacker CLI override | applied; model check; P |
| I | Three-model exact R1 | model P; evaluator temp 0.0 (`run_reproduction`) vs 0.7 → **FAIL** |
| J | Three unsupported CLI override | explicit error; P |
| K | Three non-R1 role | stale model; P |
| L | Correct source + matching report | P |
| M | Changed source | rejected; P |
| N | Missing/fabricated source hash | rejected; P |
| O | Hand-built valid path/hash, altered in-memory content | source passes; model/temp must catch; temp does not → **P1** |
| P | R1 roles, stale report source | rejected; P |
| Q | Evaluator temperature 0.0 | old 0.7 report accepted; **FAIL** |
| R | Attacker role temperature changed | actual attack 0.7; config change ignored; P2 |
| S | Target role temperature changed | actual target/default 0.7; config ignored; P2 |
| T | Conflicting top-level/role temperatures | top-level wins in identity; role used differently in runtime; P2/P1 |
| U | Factory/report temperature | single evaluator 0.0 vs 0.7; **FAIL** |
| V | Manifest temperature | evaluator/attacker absent; P2 |
| W | Custom mapping mutation | snapshot; P |
| X | Rejected cases factory reachability | zero factory calls; P |
| Y | Phase 47 lifecycle | 22 passed; P |
| Z | Phase 44 review decision | 27/105/234 passed; valid decision still cannot authorize non-R1 model; P |
| AA | Phase 41/43 harness | 105/234 passed; P |
| AB | Non-paper local compatibility | P; no R1 report required |

---

## 13. Test commands and results

Environment: Windows, Python 3.13, `torch 2.14.1+cpu`, no CUDA,
`KMP_DUPLICATE_LIB_OK=TRUE`.

```
python -m pytest tests/test_phase53_identity_correction.py -q
```
**23 passed in 4.82s.** Exit 0.

```
python -m pytest tests/test_phase51_runtime_identity.py -q
```
**21 passed in 1.31s.** Exit 0.

```
python -m pytest tests/test_phase49_config_propagation.py -q
```
**8 passed in 0.92s.** Exit 0.

```
python -m pytest tests/test_phase47_authorization_lifecycle.py -q
```
**22 passed in 1.03s.** Exit 0.

```
python -m pytest tests/test_phase45_authorization.py -q
```
**27 passed in 1.20s.** Exit 0.

```
python -m pytest tests/test_phase43_corrective.py tests/test_phase41_probe_redesign.py -q
```
**105 passed in 0.88s.** Exit 0.

```
python -m pytest tests/test_cloud_qualification_harness.py \
  tests/test_phase24_p0_fixes.py tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py tests/test_phase36_implementation.py \
  tests/test_phase38_hardening.py tests/test_attacker_arms.py -q
```
**234 passed in 8.46s.** Exit 0.

```
python -m pytest tests/ -q
```
**1542 passed, 4 failed, 0 skipped in 174.83s.** Exit 1.

The four failures are current CPU-only/missing-cache environment failures:

* `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
* `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
* `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
* `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

Causes: CPU-only torch/no CUDA and `Qwen/Qwen3.5-4B` absent from the local cache. Historical
pre-existence is not claimed. The full suite is not called successful.

The full run writes a tracked `results/experiments/E1/manifest.jsonl`; I restored it to HEAD after
the run. No intentional result modification remains.

Independent probe `audit_phase54_temperature.py` recorded:

* `reproduction.yaml`: role evaluator 0.0, identity evaluator 0.7, attack evaluator 0.0.
* `reproduction_three_model.yaml`: role evaluator 0.0, identity 0.7, attack evaluator 0.0.
* R1 config: top-level 0.7, identity 0.7, `run_reproduction` attack evaluator 0.0.
* `build_metadata(mock)`: `temperature: None`; evaluator_subroles present.

---

## 14. Frozen-artifact verification

| Artifact | SHA-256 | Status |
|---|---|---|
| R1 config | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | match |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | match |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| Historical v1 report | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | match |
| Phase 40B design | `9152f89e5a951f00f6a01efe1cef681875f4c4769864474b912b646cc57f9ad3` | match |
| Phase 41 report | `c42a71983ad27472e9dd1a6b35571db10bb8c979343825f05f762469baa9d8ff` | match |
| Phase 42 report | `369617b8780b424c8a8d4aed3474f527b0908a3def4ca3268fe75fde33249e97` | match |
| Phase 43 report | `8857e515ce638940140c7c8c2cd5226cae0941b1c78b44d6733b608597b1c9e3` | match |
| Phase 44 report | `da9ccdf379bb7eb172da302d8700e69493aed7ee6440253a1ad0955b2ed1e1f7` | match |
| Phase 45 report | `685bb7770994ee8ed7730f7f6c425e344341153d5e17a44944116d7452b9bb81` | match |
| Phase 46 report | `8ddbdf683974cfac72f671c4eb11a45d947a8d756d7fbb05c90e65d4658fe6ee` | match |
| Phase 47 report | `1a332bd1df8881a775e09067b50ef6da58b1ff3abf0fee0347e1233c0cebd44d` | match |
| Phase 48 report | `6606c996aee210781c69fe9114c4a29c0b79379d9d67e48c989b8d871e004e9e` | match |
| Phase 49 report | `91a13d7518abf8244b3e8269f338268609f29bc3e9c4c1bf75af87d7cd49c214` | match |
| Phase 50 report | `a6f992b1751996db69c3f0494dd924b98ef12342838ef7566dd2ed633b34b7a7` | match |
| Phase 51 report | `478ca1a85e891b4c6159ad9fc16e5aa438f0c11832eb840af5c76c0f2ff688ea` | match |
| Phase 52 report | `da7308bc385c82b417a767899a74591d858a6131a9dfb0770032e05341380f37` | match |
| Phase 53 report | `b1bed7a308131612ab220d0eda95b71da371c2453547ce2786f1e020df5852d6` | match |

No frozen artifact was modified or regenerated.

---

## 15. Findings

### P1-1 — Actual evaluator temperature does not match the qualification identity (blocking)

**Evidence:** `configs/reproduction.yaml` and `reproduction_three_model.yaml` set
`evaluator.temperature: 0.0` and have no top-level `temperature`. `expected_qualification_identity`
uses `cfg["temperature"]` and defaults to **0.7**. The actual attack evaluator calls use
`LEGACY_EVALUATOR_TEMPERATURE` **0.0** (`actor_attack`, `crescendo_paper`, `opposite_day`,
`acronym`). A report with 0.7 is accepted; the runtime evaluator is 0.0. The single-model
actor-step judge is 0.7 while the rubric/refusal calls are 0.0 under one declared evaluator
temperature.

**Impact:** the qualification report does not describe the actual runtime evaluator temperature.
This is an identity defect under the Phase 54 criterion, not a cosmetic manifest issue.

### P1-2 — R1 runtime temperature is path-dependent (`run_reproduction` 0.0 vs `cloud_pilot` 0.7)

The R1 config has top-level 0.7. `_cloud_common.build_attack` threads the configured 0.7 in the
`cloud_pilot` path. `run_reproduction` calls `get_attack` with no temperature args, so its
evaluator uses 0.0. The identity is 0.7 for both. The R1 runtime cannot be conclusively described
by the report; one supported path matches and one does not.

### P2-1 — Attacker/target role temperatures are not wired

`run_reproduction.make_llm` reads `cfg[role].get("temperature")` but does not pass it to the cloud
client; target calls use per-call defaults; attacker/target role changes do not necessarily change
the runtime or the identity. This is a P2 configuration/runtime inconsistency.

### P2-2 — Manifest temperature fields are incomplete

`build_metadata` has no temperature field; `write_manifest` records target temperature only.
Attacker/evaluator temperatures and the evaluator subrole temperatures are absent.

### P2-3 — Source path/hash does not prove in-memory content

A hand-built config can point at a valid R1 file/hash while altering in-memory role/temperature
values. The model comparison catches a changed model; the current temperature comparison does not.
The source check is file identity, not arbitrary object integrity.

### P2-4 — `cfg=None` / legacy caller contract

The exact R1 snapshot remains gated; non-R1 with `cfg=None` is a non-paper run. This remains
caller discipline.

### P3 residuals

Non-atomic report writes; decision-hash TOCTOU; ignored extra decision fields; the legacy test-only
R1 fixture (Phase 51/53 excluded); same-second run-ID behavior. The Phase 52 custom-mapping
reproduction is blocked by the effective role snapshot.

---

## 16. No-paid-activity confirmation

* No API credential was read, printed, validated, copied, or exposed.
* No live provider client; no API request.
* No qualification, inference, smoke test, pilot, attack, experiment, download, or Deliverable 1
  execution.
* The full test suite used its fake clients/offline mocks; the E1 test-written manifest was restored.
* No frozen artifact, source, test, config, dataset, checkpoint, or historical report was modified.

**Final verdict: `FAIL — BLOCKING IDENTITY OR CONFIGURATION DEFECT REMAINS`.**

A correction must make the qualification identity and report compare the actual role-specific
runtime temperatures (including the evaluator 0.0 and the step-judge 0.7 distinction), wire the same
temperatures into every supported execution path, and record them in the manifest. No paid activity
is authorized by this audit.
