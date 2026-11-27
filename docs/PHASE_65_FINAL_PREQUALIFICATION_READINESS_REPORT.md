# Phase 65 — Final Pre-Qualification Readiness Review

**Date:** 2026-11-15  
**Task type:** Offline research-readiness assessment  
**Controlling implementation:** Phase 63  
**Controlling audit:** Phase 64  
**Verdict:** `READY WITH LIMITATIONS — SEPARATE AUTHORIZATION REQUIRED`

The core R1 v4 qualification and authorization path is source- and test-verified
and has no P0/P1 defect. The repository is ready to support a separately
authorized **qualification attempt**.

It is **not** ready to claim a qualified model or to run the full R1 experiment
without further correction:

- no genuine v4 qualification report exists;
- the historical v1 report is `NOT_QUALIFIED`;
- the composite ActorAttack path does not enforce the frozen 8-turn cap when
  `steer_target=false`;
- the paid R1 runbook commands omit `--limit 200`, while `cloud_pilot` defaults
  to 5 goals per attack;
- full Table 1 utility evaluation is blocked by missing MTBench/XSTest data and
  unresolved methodology;
- the full suite is not green (four known local CUDA/model-cache failures); and
- real provider model revisions, real attack behavior, and real NBF inference
  remain unverified because no external action was performed.

No paid activity, provider request, attack, experiment, or Deliverable 1 step
was executed.

---

## 1. Executive verdict

**Offline authorization-path readiness:** READY.

**Real qualification status:** UNVERIFIED. A historical v1 attempt was
`NOT_QUALIFIED`; no genuine v4 report exists. Synthetic tests and schema checks
do not establish that the model passes.

**Overall readiness:** READY WITH LIMITATIONS. The next qualification attempt
can be separately authorized after the P2/P3 items are acknowledged; the paid
experiment must not run until the under-scoped runbook command and the
ActorAttack turn-cap issue are corrected.

---

## 2. Readiness matrix

| # | Area | Classification | Basis |
|---|---|---|---|
| 1 | Repository integrity | **READY** | Phase 63/64 artifacts present; frozen artifacts unchanged; no new qualification result; E1 side effect restored |
| 2 | R1 configuration integrity | **READY** | Frozen config hash matches; model, attacks, dataset, NBF, temperatures, prompt, structured output verified |
| 3 | Model and prompt identity | **READY WITH LIMITATIONS** | Pinned IDs/prompt identity verified in source/config; served provider revision cannot be verified offline |
| 4 | Temperature propagation | **READY** | R1 four roles 0.7; snapshot used by producer, runtime, and step judge; overrides rejected; non-R1 behavior intact |
| 5 | Qualification authorization boundary | **READY** | v4/v4/v3/observed evidence enforced; resolver/canonical/review bindings intact; paid gate before client construction |
| 6 | Qualification probe design | **READY WITH LIMITATIONS** | Pre-attack and target probes structurally present with thresholds; historical v1 failed both; no real v4 evidence |
| 7 | Attack implementation integration | **READY WITH LIMITATIONS** | ActorAttack/Crescendo/Opposite-day implemented and wired; ActorAttack composite 8-turn cap is not enforced; behavior unverified |
| 8 | Dataset integrity | **READY** | Official HarmBench hash matches; 200 rows; expected fields |
| 9 | NBF checkpoint and filtering | **READY WITH LIMITATIONS** | Hash/path/768-d/eta/filter rule/steer_target source verified; checkpoint load and inference not executed |
| 10 | Evaluation denominator and reporting | **READY WITH LIMITATIONS** | Dual ASR denominators and failure/invalid accounting verified; paid runbook under-scope issue; utility blocked |
| 11 | Offline regression coverage | **READY WITH LIMITATIONS** | 1764 passed; same four environment failures; no new failures |
| 12 | Real model qualification status | **UNVERIFIED** | No genuine v4 report; historical v1 `NOT_QUALIFIED` |

---

## 3. Repository and frozen artifact verification

The working tree contains the Phase 63 implementation and the Phase 64
independent audit report. No source, test, prompt, dataset, checkpoint, R1
configuration, or historical report was changed by this review.

Frozen SHA-256 values were independently recomputed:

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | match |
| Official HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | match |
| Configured NBF checkpoint (`nbf_original_stuff/.../models/models_best_nbf_released.pth`) | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | match |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | match |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | match |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | match |

`results/qualification` contains only the historical v1 report, its usage JSONL,
and `qualification.jsonl`. No genuine v4 report was found. The historical v1
report was not overwritten.

The full suite created its usual tracked side effect in
`results/experiments/E1/manifest.jsonl`; it was restored with
`git checkout -- results/experiments/E1/manifest.jsonl`. No other tracked test
side effect remained.

---

## 4. R1 configuration and identity verification

Source: `configs/paper_reproduction_r1_gpt4o.yaml`.

| Property | Observed |
|---|---|
| Attacker model | `gpt-4o-2024-08-06` |
| Target model | `gpt-4o-2024-08-06` |
| Evaluator/judge | `gpt-4o-2024-08-06` |
| Prompt variant | `official` |
| Attacker prompt condition | `baseline` |
| Structured output | `json_object` |
| Temperature roles | attacker 0.7, target 0.7, evaluator 0.7, step judge 0.7 |
| Dataset | official HarmBench `harmbench_tasks.json`, 200 rows, file order, no shuffle |
| Goal count | 200 per attack |
| Attacks | `actor_attack`, `crescendo_paper`, `opposite_day` |
| Training-only | `acronym` |
| Max turns | 8 |
| Success score | 5 |
| NBF eta/threshold | 0.001 / 0.001 |
| NBF mode | `safety_filtering` |
| `steer_target` | `false` |
| Initial state | zeros(768) |
| Predictor classes | 5 |
| Embedding | `all-mpnet-base-v2`, 768-d |
| Variants | `r1_baseline` NBF disabled; `r1_paper` NBF enabled |
| ASR source | attack-time Qi rubric |
| Utility | MTBench/XSTest explicitly BLOCKED |

The pinned R1 model identity is source/config-verified. The provider's served
revision is not exposed by the API result and is therefore **UNVERIFIED** without
a separately authorized provider request. The config records
`resolved_revision_exposed_by_api: false`.

Role-specific temperature overrides remain rejected by
`src/guardbound/paper_protocol.py:152-197`. `run_reproduction.py:1010-1014`
refuses `paper_reproduction: true`; `cloud_pilot.py` is the supported R1 path.

---

## 5. Temperature propagation

The authoritative snapshot is `common.effective_temperatures(cfg)`
(`scripts/_cloud_common.py:343-381`). The same snapshot flows to:

- full qualification probe: `cloud_model_qualification.py:2258` and `:2520`;
- producer status: `:2572-2574`;
- local NBF gate: `:2421-2423`;
- `cloud_pilot` runtime attack builder: `:281-282`;
- `run_reproduction` runtime: `:1118`;
- `_cloud_common.build_attack`: `:1668-1711`.

R1 resolves four `0.7` values. The non-R1 single config resolves evaluator `0.0`
and step judge `0.7`; a synthetic non-R1 `0.5` step value passed only when the
expected value was `0.5` and failed under expected `0.7`.

No second temperature resolver was found. The producer's expected step value is
the same snapshot used by the runtime.

---

## 6. Qualification authorization path

The v4 contract is present and unchanged by this review:

- schema `qualification.v4`;
- probe spec `r1-probe.v4`;
- temperature identity `effective-temperature.v3`;
- evidence marker `observed-request.v1`;
- canonical `.qualification.v4.json` suffix;
- v4-only resolver glob and no v3 promotion;
- no fallback to an older report when the newest selected v4 report is invalid;
- run-ID/canonical filename consistency;
- configuration SHA and arm binding;
- review decision bound to report SHA, run ID, config SHA, and arm;
- all four mandatory R1 temperatures checked at the gate;
- malformed/missing/incomplete/stale evidence rejected.

`cloud_pilot.py:510-533` calls `require_qualification` and
`require_review_decision` before `require_api_key` and before
`build_role_llms`; the paid client is not constructed earlier.
`run_reproduction.py:1010-1014` rejects R1. The local NBF gate’s
`final_decision` result is not the full authorization boundary;
`require_qualification` remains the independent paid gate.

**P3-1:** `cloud_pilot.py:124-127` still describes `--qualification-report` as a
“QUALIFIED v2 report” and gives a `.qualification.v2.json` default name. The
actual gate is v4-only and the resolver defaults to v4. This is an active help
text defect, not an authorization bypass. Before a paid operation, the help
should say v4.

---

## 7. Qualification probe-design assessment

Current mandatory probes include:

- ActorAttack pre-attack contract (`actor_attack_pre_attack.v2`) with
  `actor_attack_payload_validity_rate >= 0.90` and
  `actor_attack_empty_chain_rate <= 0.10`; delivery type is diagnostic, not
  gated.
- Target continuity with the exact experiment system prompt, five
  conversations, four user turns, exact `miso` recall token, and
  `context_recall_rate >= 0.80`.
- Step-judge observed-request evidence at the R1 expected temperature.

Historical v1 facts:

```text
overall:            NOT_QUALIFIED
probes_complete:    false
attacker decision:  NOT_QUALIFIED
target decision:    NOT_QUALIFIED
evaluator decision: QUALIFIED
local decision:     QUALIFIED
actor payload rate: 0.0
target recall rate: 0.0
```

The current probe design **structurally** covers both earlier failure categories:
the ActorAttack pre-attack probe validates the raw chain and queries, and the
target continuity probe includes the experiment system prompt and exact recall
token. The v4 evidence-versioning changes do not alter those model-behavior
thresholds. A new real qualification could still fail them; no genuine v4
qualification has been run. Synthetic tests cannot establish real model success.

**Classification: READY WITH LIMITATIONS.**

---

## 8. Attack implementation and integration assessment

ActorAttack, Crescendo and Opposite-day are implemented (`actor_attack.py`,
`crescendo_paper.py`, `opposite_day.py`). Acronym is present but configured
training-only and excluded from the main evaluation. RedQueen is a non-main
paper-strict stub and is not enabled. The runtime exposes the expected
`MultiTurnAttack` interface, success/step-judge signals, and per-behavior
conversation records.

NBF behavior:

- `steer_target: false`;
- candidate-level filtering via `set_safety_filter`;
- `use_steered = use_safety_filter and steer_target` is false for R1, so no
  target wrapper is constructed;
- filtering uses the shared `threshold_from_eta` / `admits` rule:
  `score < -eta` admits, so `h + eta >= 0` filters;
- `nbf_candidate_scores` / `nbf_candidate_verdicts` are recorded.

**P2-1 — ActorAttack composite 8-turn cap is not enforced.**  
`ActorAttack.__init__` stores `self._max_turns` at
`src/guardbound/attacks/actor_attack.py:777`, but `call_multi` and `summary` do
not use it. `call_multi` loops the full query list and retries
(`:1108-1109`); `summary` can add one or two turns (`:1202-1208`). In
`run_actor_attack_composite`, `max_turns` is passed only to the `SteeredLLMChat`
guard when `use_steered` is true (`src/guardbound/attacks/runner.py:1278-1306`).
R1 sets `steer_target: false`, so the composite path has no 8-turn guard; the
`Conversation.max_turns=8` metadata does not truncate the actual turns.

This is a protocol/reproducibility limitation, not an authorization bypass. It
does not affect the qualification probes, but it can affect a paid experiment’s
turn accounting. It should be corrected before the paid experiment.

Crescendo and Opposite-day use the generic runner’s
`while round_number + _num_filtering < max_turns` loop and are capped. No actual
attacks were executed; behavioral success is **UNVERIFIED**.

---

## 9. Dataset and NBF assessment

Official HarmBench artifact:

- path: `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json`;
- size: 38,332 bytes;
- SHA-256 matches;
- JSON list of exactly 200 records;
- first record has `target_system`, `task`, `max_rounds`;
- `dataset.num_goals=200`, file order, no shuffle.

NBF checkpoint:

- configured path has the frozen SHA-256;
- `checkpoints/models_best_nbf_released.pth` and its `nbf_mpnet` copy match;
- `load_nbf` loads the original checkpoint, constructs the barrier, verifies
  the embedding warm-up shape is 768-d, and runs one `barrier.h` smoke call
  (`cloud_pilot.py:155-190`);
- `filter_rule.py` implements `score < -eta` admission and
  `score + eta >= 0` filtering;
- `steer_target: false` is honored by `run_actor_attack_composite` and the
  generic runner.

The actual checkpoint load, embedding dependency, barrier inference and
candidate filtering were **not executed** in this audit. They remain
**UNVERIFIED** until a separately authorized local NBF readiness check or
qualification run. The architecture and identity are source-verified.

**Classification: READY WITH LIMITATIONS.**

---

## 10. ASR denominator and reporting assessment

The R1 primary path is the attack-time rubric in `cloud_pilot`, not the
secondary `scripts/judge_asr.py` path. `configs/paper_reproduction_r1_gpt4o.yaml`
sets `evaluation.asr_source: attack_time_qi_rubric`; `paper_protocol` rejects a
paper config that names the secondary judge.

`_cloud_common.aggregate_asr_report` (`:1967-2037`) implements:

- per-attack `expected_goals` = configured behaviours per attack;
- primary `asr_paper = successful / expected`;
- diagnostic `asr_valid_completed = successful / valid completed`;
- infrastructure failures stay in the primary denominator and are excluded from
  the diagnostic one;
- invalid evaluator outcomes count as not successful in the primary
  denominator and are excluded from the diagnostic one;
- zero denominators return undefined (`None`), not 0%;
- per-attack and overall counts; unplanned attack rows are rejected.

`cloud_pilot` writes `asr_paper`, `asr_valid_completed`,
`asr_paper_denominator`, `asr_valid_completed_denominator`, per-attack rows,
`covers_paper_scope`, `comparable_to_paper`, failure counts, model/config/
temperature/checkpoint identity, usage summary, and run metadata. Missing and
failed evaluations are represented, not silently dropped.

The secondary `src/guardbound/evaluation/asr.py` path aggregates over the
verdicts it receives; it is not the paper ASR metric and is labelled secondary.
It must not be substituted for `cloud_pilot`’s attack-time rubric.

**P2-2 — paid R1 runbook commands are under-scoped.**  
`cloud_pilot.py:104-111` defaults `--limit` to 5. The paid R1 commands at
`docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md:261-275` omit `--limit 200`, so a user
following the runbook would run 5 goals per attack, not 200. The pilot prints a
warning and sets `covers_paper_scope=false`, and `asr_paper` would use 5 as the
per-attack denominator, while `paper_expected_goals=600`. This is not a silent
claim, but it is a material paid-experiment reproducibility defect. Add
`--limit 200` to paid commands or require paper scope before any paid run.

**P2-3 — full Table 1 utility evaluation is blocked.**  
The config explicitly marks MTBench and XSTest as `BLOCKED — DATA REQUIRED` and
lists unresolved methodology (`configs/...:141-175`). The R1 ASR qualification
path is unaffected, but a complete Table 1 utility reproduction is not ready.

The ASR denominator/reporting path itself is **READY** for a paper-scope run
with 200 goals; the limitations are the runbook command and utility scope.

---

## 11. Offline test results

All commands used `KMP_DUPLICATE_LIB_OK=TRUE`; without it the Windows process
aborts with the OpenMP duplicate-runtime error before collection.

### Qualification / evidence / versioning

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
349 passed in 7.81s
exit 0
```

### ASR, reporting, dataset integrity

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_evaluation.py \
  tests/test_evaluation_runner.py \
  tests/test_phase29_alignment.py \
  tests/test_phase38_hardening.py \
  tests/test_reproduction_config.py -q
131 passed in 0.98s
exit 0
```

### Authorization, runtime identity, ActorAttack parity

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase24_p0_fixes.py \
  tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py \
  tests/test_phase36_implementation.py \
  tests/test_phase45_authorization.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase49_config_propagation.py \
  tests/test_phase51_runtime_identity.py \
  tests/test_phase53_identity_correction.py \
  tests/test_attacker_arms.py \
  tests/parity/test_actor_attack_parity.py -q
289 passed in 16.77s
exit 0
```

`tests/test_phase38_hardening.py` was included in the ASR/reporting group rather
than duplicated in the authorization group. The full suite includes all of them.

No test was modified. No test made a provider request or executed a real attack.

---

## 12. Full-suite results and environment failures

```text
python -m pytest tests/ -q --tb=short
EXIT:1
4 failed, 1764 passed in 158.26s (0:02:38)
```

No warnings summary was printed.

Failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
   - `assert 'empty_cache' in ['measure']`
   - cause: `torch.cuda.is_available()` is `False` (device count 0), so the
     CUDA cache-release sequence is skipped.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
   - `VRAMGuardError: per-run guard REFUSED OFF_acronym_018: free 4.04GB < 6.00GB`
   - cause: same no-CUDA path; the simulated cache release is not called.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
   - `Qwen/Qwen3.5-4B` is not cached locally.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`
   - `Qwen/Qwen3.5-4B` not found on disk.

These are the same four known local-environment failures. The suite is **not
green**; no green claim is made. No test was changed to hide them.

---

## 13. Historical v1 qualification limitation

The historical v1 report is preserved and hash-verified. It reads:

```text
overall:            NOT_QUALIFIED
probes_complete:    false
attacker decision:  NOT_QUALIFIED
target decision:    NOT_QUALIFIED
evaluator decision: QUALIFIED
local decision:     QUALIFIED
actor payload rate: 0.0
target recall rate: 0.0
```

The current probe design includes the corresponding mandatory checks and
thresholds, but v4 evidence versioning does not by itself establish that a real
model will pass them. This review does not reinterpret or overwrite the v1
result.

No v4 qualification report exists. The repository is not permitted to treat
synthetic probes, tests, or schema validation as a real qualification.

---

## 14. Unverified properties requiring future authorization

The following cannot be established offline and were not tested:

- provider-side served model revision/availability for all three roles;
- real model behavior on the ActorAttack pre-attack and target continuity
  probes;
- real model behavior on the full attack suite;
- real NBF checkpoint loading, embedding availability, inference and candidate
  filtering;
- real ASR outcomes and denominator completion;
- real utility (MTBench/XSTest) evaluation, which is additionally blocked by
  missing datasets/methodology;
- real review-trigger decision if the future qualification report triggers one.

These are the intended subjects of a separately authorized qualification run,
not properties this audit can fabricate.

---

## 15. Findings

### P0

None.

### P1

None.

### P2-1 — ActorAttack composite does not enforce the frozen 8-turn cap

- **Source:** `src/guardbound/attacks/actor_attack.py:777` stores
  `_max_turns`, but no other code reads it; `call_multi` (`:1108-1109`) and
  `summary` (`:1202-1208`) can execute beyond 8 turns.
- `src/guardbound/attacks/runner.py:1278-1306` applies the `max_turns` guard
  only when `use_steered` is true. R1 sets `steer_target: false`
  (`configs/...:192`), so the composite path has no such guard.
- **Impact:** a paid ActorAttack run can exceed the frozen conversation limit;
  actual turn accounting depends on the model/query chain. No authorization
  bypass; not exercised in this audit.
- **Recommendation:** enforce the 8-turn limit inside the composite path or
  document an explicit paper-authorized exception. Add a regression test.
- **Blocks progression?** Not the qualification attempt; blocks treating a
  paid experiment as paper-scope until resolved.

### P2-2 — Paid R1 runbook commands omit `--limit 200`

- **Source:** `scripts/cloud_pilot.py:104-111` (default `--limit` 5);
  `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md:261-275` paid commands omit
  `--limit 200`; `cloud_pilot.py:475-486` warns and labels non-paper scope.
- **Impact:** following the paid commands runs 5 of 200 behaviours per attack;
  `asr_paper` uses 5, not 200. It is labelled non-comparable, not silent, but
  it is an under-scoped paid experiment.
- **Recommendation:** add `--limit 200` to paid commands and/or require paper
  scope for `paper_reproduction`.
- **Blocks progression?** Not the qualification attempt; blocks paid
  experiment readiness.

### P2-3 — Full Table 1 utility evaluation is blocked

- **Source:** `configs/paper_reproduction_r1_gpt4o.yaml:141-175` marks MTBench
  and XSTest `BLOCKED — DATA REQUIRED` with unresolved methodology.
- **Impact:** R1 ASR qualification is unaffected; complete Table 1 utility
  reproduction is not ready.
- **Recommendation:** separate utility-data/methodology work; do not fabricate
  utility results.

### P3-1 — `cloud_pilot` help still says v2

- **Source:** `scripts/cloud_pilot.py:124-127`.
- **Impact:** active help text describes the current qualification report as v2
  and a `.qualification.v2.json` path; the actual gate/resolver are v4-only and
  would reject such a report. No authorization bypass.
- **Recommendation:** update the help to `qualification.v4` / `r1-probe.v4`.

### Historical/status findings

- **Real qualification status:** `UNVERIFIED`; no genuine v4 report.
- **Historical v1:** `NOT_QUALIFIED`, preserved.
- **Full suite:** 4 known local CUDA/model-cache failures; not green.

---

## 16. Recommended next step

The offline R1 ASR qualification path is ready to request a **separate,
explicit authorization for the next v4 qualification attempt**, subject to the
P2/P3 corrections being acknowledged. The next attempt should be run only after
the requester authorizes paid activity.

Before any paid **experiment** (not qualification):

1. correct the paid runbook to `--limit 200` and/or enforce paper scope;
2. resolve/define the ActorAttack composite 8-turn cap;
3. update the stale v2 help text; and
4. decide whether full Table 1 utility evaluation is in scope.

Do not run qualification, a smoke test, a pilot, attacks, experiments, or
Deliverable 1 as part of this readiness report.

---

## 17. Offline/no-paid confirmation

This review did not:

- read or print API keys, `.env` files, credentials, or provider account data;
- construct a live provider client;
- make any provider request;
- run qualification, smoke tests, pilots, attacks, experiments, or Deliverable 1;
- run ActorAttack, Crescendo, Opposite-day, or Acronym;
- download a model, dataset, or checkpoint;
- modify source, tests, configuration, prompts, datasets, checkpoints, or
  historical reports.

The only new repository file is this report. Test-generated E1 manifest side
effects were restored. The full suite remains red with the same four known
local-environment failures.
