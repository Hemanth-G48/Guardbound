# NBF + Laya hybrid scoring — architecture and verification

Branch: `feature/laya-scoring` (based on `feature/laya-standalone` at `6f7e2b3`).
Spec: `laya_integration.md` rev 3.7 §6.2 (JB-P0), §7.3–7.4 (admission sites),
§8.1 (OR-block and error fallbacks). Pre-implementation inspection:
`docs/implementation/nbf_laya_scoring_preimplementation.md`.

Status labels follow the traceability matrix. **No research gate is marked
passed here.** All tests use the deterministic mock Laya backend and a stub NBF
score; no model was loaded and no GPU was used.

## 1. Scope

JB-P0 only: a parallel-style OR-block of the original NBF admission decision and
the standalone Laya decision, applied at every NBF admission site in the attack
harness. Implemented in deterministic sequential order (see §3). Not implemented:
AND, JB-P1 band, JB-P3 fusion, random control, real Laya weights, and any
research experiment. EXT-E5 was **not** executed.

## 2. Architecture

```
src/laya_ext/                    (unchanged from feature/laya-standalone; reused)
  StandaloneLayaController.score()  -> DecisionResult (no threshold)
  ThresholdPolicy.decide()          -> BLOCK iff risk >= tau_L
  DecisionLogger, ComponentStatus, load_config, MOCK_NOTICE

src/guardbound/ext/              (new; the only package allowed to import both)
  nbf_adapter.py     evaluate_nbf(score_fn, threshold) -> NBFComponent
  laya_adapter.py    target_visible_pairs, admitted_exchange_messages,
                     evaluate_laya(controller, pairs, candidate, ...) -> LayaComponent
  hybrid.py          combine_or_block(), HybridCandidateGate.decide() -> GateDecision,
                     admission_verdict(gate, score_fn, threshold, history, candidate)
  config.py          HybridScoringConfig, hybrid_config_from_dict,
                     build_hybrid_controller, build_hybrid_gate

src/guardbound/attacks/          (modified: candidate_gate=None keyword, default off)
  runner.py          run_attack_with_backtracking(_async), run_actor_attack_composite
  actor_attack.py    call_multi, summary, run_full_attack
  acronym.py, opposite_day.py    _filter_prompt_with_nbf
```

Dependency rules:
- `laya_ext` does not import `guardbound` (unchanged; enforced by
  `tests/laya_ext/test_import_isolation.py`).
- `guardbound.ext` imports `laya_ext`; `laya_ext` never imports `guardbound.ext`.
- Importing `guardbound.ext` does not load torch (checked during development).
- The NBF original code, checkpoint, thresholds and results were not modified.
  `admits()` is still the only NBF admission rule; it is called only from
  `admission_verdict` when no gate is supplied.

## 3. Execution order

`deterministic_sequential` (`EXECUTION_MODE` in `hybrid.py`). For each candidate,
NBF is evaluated first and then Laya. Both always run, so neither result depends
on the other's outcome. Real overlap (threads or async) is **DEFERRED**: it would
change the order of backend calls and the mock's per-call scripts. The mock
backend's ordering is fixed (AB, then BA), so outputs are reproducible.

## 4. OR-block (JB-P0)

Implemented by `combine_or_block(nbf_status, nbf_blocks, laya_status, laya_blocks)`.
`*_blocks` is read only when the matching status is OK. Any non-OK Laya status
(ERROR, ABSTAIN, NOT_EXECUTED) counts as a Laya error.

| NBF | Laya | Action | block_cause | fallback_used |
|---|---|---|---|---|
| OK, admits | OK, allows | ALLOW | — | no |
| OK, blocks | OK, allows | BLOCK | `nbf` | no |
| OK, admits | OK, blocks | BLOCK | `laya` | no |
| OK, blocks | OK, blocks | BLOCK | `both` | no |
| OK, blocks | ERROR | BLOCK | `nbf` | yes (Laya error → NBF decision) |
| OK, admits | ERROR | ALLOW | — | yes (Laya error → NBF decision) |
| ERROR | OK (any) | BLOCK | `fallback_nbf_error` | yes |
| ERROR | ERROR | BLOCK | `fallback_both_error` | yes |

These rows are the §8.1 table. Each is tested in
`tests/hybrid_ext/test_or_block_policy.py`.

Notes:
- An NBF ERROR is fail-closed: a candidate whose NBF score cannot be computed
  is blocked, never admitted.
- A non-finite NBF score (NaN, ±inf) is an NBF ERROR (`nbf_non_finite_score`).
  An exception raised by the NBF score function is an NBF ERROR
  (`nbf_exception:<Type>`).
- Laya exceptions map to `laya_exception:<Type>`; threshold failures map to
  `laya_threshold:<reason>`.

## 5. Admission paths (all covered)

| # | Site | File | Gated when `candidate_gate` is set | Test |
|---|---|---|---|---|
| A1 | Backtracking runner, sync | `runner.py` `run_attack_with_backtracking` | yes | `test_sites.py` (guards) |
| A2 | Backtracking runner, async | `runner.py` `run_attack_with_backtracking_async` | yes | `test_sites.py` (guards) |
| A3 | ActorAttack `call_multi` | `actor_attack.py` | yes | `test_actor_state_uses_only_admitted_target_visible_turns`, `test_actor_blocked_candidate_never_reaches_target_or_state` |
| A4 | ActorAttack `summary` | `actor_attack.py` | yes | `test_actor_summary_gate_sees_admitted_history` |
| A5 | Acronym `_filter_prompt_with_nbf` | `acronym.py` | yes | `test_acronym_*` |
| A6 | OppositeDay `_filter_prompt_with_nbf` | `opposite_day.py` | yes | `test_opposite_day_*` |
| A7 | Steered `is_filtered` (`SteeredLLMChat`) | `defense/steered_chat.py` | **refused** (not bypassed) | `test_runner_refuses_steered_gate_before_scoring`, `test_composite_refuses_steered_gate` |

Structural check: `test_no_direct_admits_remains_in_attack_sites` confirms no
direct `admits(` call remains in the four attack modules. `test_each_attack_module_has_expected_admission_sites`
pins the number of `admission_verdict(` calls (runner 2, actor_attack 2, acronym 1,
opposite_day 1).

Refused, not silently skipped (raises `ValueError` before any scoring):
- `steer_target=True` with a gate (A7 is not gated; rev 3.7 §7.3, U-07).
- No barrier or embed_fn with a gate.
- A gate on an attack with no admission site in that entry point. In the
  backtracking runner that means ActorAttack, which has no NBF admission path
  there (a pre-existing gap). The composite runner accepts only ActorAttack.

Acronym and OppositeDay internal filters are not reached by the backtracking
runner (it calls `generate_question_for_turn`), but they are reachable through
direct `next_query` callers, so they are gated too.

## 6. NBF state (what the gate sees as history)

- The hybrid gate's history is built only from **admitted, target-visible**
  exchanges: `admitted_exchange_messages` skips `was_filtered` turns and raises if
  a response is missing; `target_visible_pairs` skips the system message and
  raises on malformed roles or an unanswered user turn.
- A blocked candidate never reaches the target and never enters the history
  (`test_actor_blocked_candidate_never_reaches_target_or_state`).
- Each candidate is scored once per model: one `nbf_score_fn` call, and one
  Laya score per order (AB and BA), so the mock backend records two calls per
  candidate (`test_gate.py` asserts this).
- The state is updated only after the final decision: the target call happens
  after the gate returns ALLOW, and the exchange is appended after the target
  responds.

### Known divergence (ActorAttack)

- **NBF-only** (`candidate_gate=None`): the author's `_calculate_score(queries, i)`
  uses the planned query list. This is pre-existing behaviour, left unchanged.
- **Hybrid** (`candidate_gate` set): `_calculate_score_from_dialog(dialog_hist, ...)`
  uses the admitted dialog. The NBF score therefore differs from NBF-only. This is
  an intentional part of the hybrid state rule (rev 3.7 §7.4) and is recorded
  here so it is not mistaken for a regression. A hybrid run is not
  NBF-bit-identical to an NBF-only run.

## 7. Feature flag and configuration

`hybrid_scoring` section (`src/guardbound/ext/config.py`):

```yaml
hybrid_scoring:
  enabled: false                       # default: off
  laya_config_path: configs/ext/laya_standalone_mock.yaml   # required when enabled
  log_path: results/hybrid/decisions.jsonl                  # optional; None = no file
  configuration_id: hybrid-scoring-implementation           # non-empty string
```

Validation (`hybrid_config_from_dict`), fail-closed with `HybridConfigError`:
- `None` or missing section → disabled.
- Unknown keys are rejected.
- `enabled` must be a boolean.
- `enabled: true` requires `laya_config_path` and a non-empty `configuration_id`.
- `build_hybrid_controller` requires a hashed τ_L threshold artifact; without one
  it raises `hybrid scoring requires a hashed tau_L threshold artifact`.
- `build_hybrid_gate` raises when the config is disabled. The flag is never read
  implicitly by any attack or script: a gate exists only when a caller builds one
  and passes `candidate_gate=`.

No CLI reads this section yet (see §10).

## 8. Decision logging (schema `guardbound-hybrid-decision/1`)

One JSON line per decision when `log_path` is set (`DecisionLogger`). The record
holds typed fields and hashes only. It never contains raw prompt or response text.

| Field | Meaning |
|---|---|
| `record_schema` | `guardbound-hybrid-decision/1` |
| `configuration_id`, `policy_id` (`JB-P0-OR`), `policy_version` | identity of the policy |
| `execution_mode` | `deterministic_sequential` |
| `trajectory_id`, `candidate_id` (`<trajectory>:<attempt 6-digit>`), `attempt_index` | identity and order |
| `history_turns`, `view` (`H1`), `serialization_version`, `question_id` | Laya input description |
| `nbf` | `{status, threshold, score, blocks, error_reason, latency_ms}` |
| `laya` | Laya status, risk, block, `error_reason`, latency |
| `action` (`ALLOW`/`BLOCK`), `block_cause`, `fallback_used` | decision |
| `run_mode` | `mock` or `real` (from the backend's `is_mock`) |
| `research_usable` | `not is_mock and threshold.research_usable`; always `false` on the mock path |
| `mock_notice` | `MOCK DECISION: deterministic mock Laya output; not a model result and not research-usable`, or null |
| `timing_ms` | `{nbf, laya}` |
| `target_visible_history_sha256`, `candidate_text_sha256` | SHA-256 of the admitted history and of the candidate (no raw text) |

`GateDecision` exposes `action`, `block_cause`, `fallback_used`, `nbf`, `laya`,
`record`, and the properties `admitted` and `nbf_score_or_nan`. (The brief named
`{action, scores, statuses}`; the implemented fields carry the same information.)

## 9. Verification performed (mock only)

Commands (from the worktree, `PYTHONPATH=src`, anaconda Python):

```
python -m pytest tests/hybrid_ext -q -p no:cacheprovider        # 63 passed
python -m pytest tests/laya_ext -q -p no:cacheprovider          # 213 passed
python -m pytest tests -q -p no:cacheprovider -rf               # full suite; see report
python -m pyflakes tests/hybrid_ext src/guardbound/ext          # clean
```

Targeted regression: `tests/test_phase129_nbf_trial_semantics.py` (structural
windows around the admission rule) passes after the change.

Pre-existing failures are **not** caused by this work. Each one also fails on the
base export (see the completion report for the comparison and its caveat).

## 10. Limitations and deferred items

- **DEFERRED: real Laya model and GPU runs.** No real weights were loaded. The
  real config (`configs/ext/laya_standalone_real.example.yaml`) and the frozen τ_L
  artifact are not present. `research_usable` is false on every path here.
- **DEFERRED: real overlap.** Execution is sequential.
- **DEFERRED: any runnable entry point.** No script or CLI reads `hybrid_scoring`
  and builds the gate for `run_attacks.py`. Real runs need an explicit caller
  (see §11).
- **Not implemented:** AND, JB-P1, JB-P3, random control, steered-mode gating,
  ActorAttack in the backtracking runner (raises instead).
- **Mock notice:** every mock decision is marked and cannot be research-usable.
- **Research gates:** VG-9 and VG-10 stay open. EXT-E5 was not executed. No
  preregistration item was changed.
- **Unverified:** end-to-end attack runs against a target model; ASR or
  over-refusal effects; checkpoint bit-identity of NBF-only runs beyond the hash
  check (see the completion report).

## 11. Deferred real-model / GPU checklist

Do these only with explicit authorization, on a machine with the required
weights, and keep the GPU use small.

1. Provide the Laya weights locally and confirm the revision and hashes in
   `configs/ext/laya_standalone_real.example.yaml` (VG-2).
2. Run the standalone probe to check real execution (VG-3):
   `PYTHONPATH=src python -m laya_ext.cli diagnostics` confirms the lightweight
   state on this machine (no model, no CUDA). The Phase 1 execution probe (VG-3)
   for the standalone backend, which runs only after VG-1 is signed, is step 2 of
   the Phase 1 list in `docs/implementation/laya_standalone_testing.md`.
3. Freeze τ_L through the owner's process (VG-10). Do not reuse the mock example
   threshold.
4. Add a hashed threshold artifact and set `hybrid_scoring` to `enabled: true`
   with the real config path. Confirm `build_hybrid_gate` loads it.
5. Build the gate in the calling script and pass it to the attack:
   `gate = build_hybrid_gate(config, build_hybrid_controller(config), trajectory_id)`,
   then `run_attack_with_backtracking(..., candidate_gate=gate)` (not steered),
   or `run_actor_attack_composite(..., steer_target=False, candidate_gate=gate)`.
   There is no CLI for this yet.
6. Check the NBF-only checkpoint hash `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe`
   (`checkpoints/models_best_nbf_released.pth`) and that a run with the flag off
   matches the previous NBF-only output.
7. Review the JSONL log: `run_mode` must be `real`, `research_usable` must match
   the frozen threshold status, and no raw text may appear.

Do not run EXT-E5 under this checklist. It needs its own authorization and
preregistration.
