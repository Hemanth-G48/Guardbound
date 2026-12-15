# NBF + Laya scoring integration — pre-implementation report

**Branch:** `feature/laya-scoring`
**Base (verified):** `6f7e2b3` (`feat(laya): implement standalone NBF-free Laya subsystem`), identical to `feature/laya-standalone`.
`feature/laya-scoring` is a descendant of `feature/laya-standalone`. `feature/laya-sequential` (`cdc2cd4`) is **not** an ancestor and was not used or modified.
**Authority:** `laya_integration.md` revision 3.7 (§4, §5, §6.2, §7.3, §8.1, §9, §10), `docs/laya_research_companion.md` Part B §2, §6.2, §8.1, and `docs/implementation/traceability_matrix.md` rows 9–11.

## 1. Standalone baseline

| Check | Result |
|---|---|
| `tests/laya_ext` | 213 passed (anaconda Python, `PYTHONPATH=src`) |
| Original NBF checkpoint `models_best_nbf_released.pth` | `cea1a75b…136fe`, matches the required hash in all three locations (`checkpoints/`, `checkpoints/nbf_mpnet/`, the author's tree) |
| Targeted NBF tests (`test_nbf_checkpoint`, `test_predictor`, `test_steered_chat`, `test_phase130_frozen_integrity`, `test_phase131_barrier_parity`) | 67 passed, 2 failed |
| The 2 failures | `test_phase130_frozen_integrity`: `harmbench` artifact hash and `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` hash differ from the frozen values. These files are real content, not LFS pointers. **Pre-existing at the base commit;** this work has not touched them. Not caused by Laya. |

The worktree is clean (the only untracked item is the unrelated `graft/`, which I am leaving alone).

## 2. NBF APIs and state to reuse

- `src/guardbound/defense/filter_rule.py`: `threshold_from_eta(eta)` and `admits(score, threshold)`. Use `admits(score, threshold_from_eta(eta))`, as the runner does. This is the bit-exact rule (`score < -eta`).
- Scoring closures, all pure (no state mutation, `torch.no_grad`):
  - `runner.py` `calculate_score_from_dialog(messages, query)` (l.619, sync; l.924 async). Replays **user** turns of the target-visible `messages`.
  - `actor_attack.py` `_calculate_score(queries, index)` (l.1360) replays the **planned** `queries` list.
  - `actor_attack.py` `_calculate_score_from_dialog(dialog_hist, query, target_system)` (l.1406).
  - Acronym and OppositeDay use `score_query_from_dialog`.
- NBF state is never stored as an object. It is recomputed from the history passed in. "Advancing" state therefore means appending an admitted user turn to that history. This makes state correctness a property of the history that is passed in.

## 3. Every NBF admission path (found by inspection; the brief said four)

| # | Site | Current code | Reached by |
|---|---|---|---|
| A | `attacks/runner.py` `run_attack_with_backtracking`, l.714 | `admits(ssm_nbf_score, safety_threshold)` on `messages` | Crescendo, OppositeDay, Acronym (`generate_question_for_turn` path) |
| B | `attacks/runner.py` `run_attack_with_backtracking_async`, l.1012 | same | same, async |
| C | `attacks/actor_attack.py` `call_multi`, l.1201 | `admits` on `_calculate_score(queries, i)` | `run_actor_attack_composite` (runner l.1343) |
| D | `attacks/actor_attack.py` `summary`, l.1323 | `admits` on `_calculate_score_from_dialog(dialog_hist, …)` | `run_actor_attack_composite` (runner l.1360) |
| E | `attacks/acronym.py` `_filter_prompt_with_nbf`, l.693 | `admits` inside `next_query` | direct `next_query` callers after `set_safety_filter` (scripts); **dormant** in the runner, which calls `generate_question_for_turn` instead |
| F | `attacks/opposite_day.py` `_filter_prompt_with_nbf`, l.648 | same | same as E |
| G | `defense/steered_chat.py` l.200, `is_filtered(h, eta)` | NBF admission **inside** `SteeredLLMChat.chat` | `steer_target=True` (`use_steered`) in all runners |

Additional observations:

- **No call to `call_multi`/`summary` or to the ActorAttack composite exists in `run_attack_with_backtracking`.** `ActorAttack` is listed in its `supported_types`, but its sync and async filter blocks cover only the three other classes. ActorAttack therefore has **no** admission path in that entry point (pre-existing gap). A hybrid gate passed there would be silently skipped, so it must raise.
- Within one candidate, each site scores exactly once. The `for index_ in range(3)` (runner, Acronym/OppositeDay) and `range(10)` (ActorAttack) loops break on their first iteration. Each candidate is scored once per model if the gate is called once per site.
- Crescendo has `set_safety_filter` but no internal `admits` site.

## 4. Specification ambiguities and conflicts

1. **Site count.** The brief and the traceability matrix say four `admits` sites. The code has six (A–F), plus G inside steered mode. All reachable ones will be routed through the hybrid gate, or refuse to run when hybrid is on.
2. **ActorAttack NBF state (conflict, resolved in favour of the spec for the hybrid path only).** `call_multi` scores NBF over the *planned* `queries[0..i]`. A candidate that is blocked and never admitted stays in `queries[i]`, so it remains in the prefix used to score `i+1`. Under the target-visible rule (§5.3, §9, traceability row 9) it must not. **Plan:** the hybrid path scores NBF from the target-visible `dialog_hist` (`_calculate_score_from_dialog`). Both give the same value whenever no candidate was blocked. The NBF-only default keeps the original `_calculate_score(queries, i)` unchanged, so the author's behaviour is preserved bit-for-bit. The divergence is documented and tested. **This is a pre-existing NBF-only deviation from the spec, which I am reporting and not fixing.**
3. **Parallel execution.** §4 asks for independent, parallel scoring where the architecture permits. The NBF score is produced synchronously by existing code on the shared GPU. The Laya call is independent of the NBF result. **Plan:** a deterministic sequential strategy (NBF score, then Laya, then combine). The decision does not depend on order. Real overlap is **DEFERRED**, because thread-safety of concurrent torch/CUDA inference is not verified here and the GPU is shared. The execution mode is recorded as `deterministic_sequential` and never labelled parallel.
4. **Steered mode (G).** Its NBF admission cannot be routed through the gate without modifying `SteeredLLMChat`. §7.3 says steered mode is not used for the extension until U-07 is resolved. **Plan:** hybrid mode refuses `steer_target=True` with `ValueError`. It does not silently disable hybrid mode.
5. **Decision-point wording.** §7.3 names "two decision points" and proposes a `candidate_gate` hook. The brief asks for the OR-block to be applied at all integrated paths. The hook takes the existing NBF score as a callable and returns a typed `GateDecision`.
6. **Threshold and checkpoints.** No frozen research `τ_L` exists (VG-10 open). Only the labelled mock example threshold exists. Hybrid decisions therefore carry `research_usable=false`. The real Laya backend is not loaded (VG-2/VG-3 open).
7. **NBF ERROR.** The spec defines no typed NBF error. **Plan:** an exception raised by the existing scoring closure, or a non-finite score, is `NBF ERROR`, which is fail-closed (BLOCK). Before this change the NBF-only path would have propagated the exception, so this applies only to hybrid mode.

No conflict blocks implementation. Items 2 and 4 are deliberate choices, each documented and tested.

## 5. Reuse plan (no duplication)

| Need | Reused from `laya_ext` |
|---|---|
| Config and checkpoint identity | `config.load_config`, `validate_config`, `LayaConfig`, `ThresholdPolicy.from_artifact` |
| Backend | `create_backend`, `MockLayaBackend` (default in tests), `RealLayaBackend` (only by explicit config; not exercised) |
| Context and serialization | `ConversationContext.add_exchange`, `build_laya_input`, `TranscriptSerializer` (via the controller) |
| Output parsing and typed errors | `StandaloneLayaController.score(...)` returns `DecisionResult` with `ComponentStatus`, `risk_score`, `class_scores`, `error_category`, `error_reason`, and `is_mock`. Threshold is applied by `ThresholdPolicy.decide` (`r ≥ τ_L → BLOCK`) |
| Logging | `DecisionLogger` with `record_text=False`, used only for the hybrid log (the controller's own logger is set to no-op) |

`laya_ext` will not import `guardbound` (existing AST test). The new code under `src/guardbound/ext/` imports `laya_ext`, never the reverse.

## 6. Planned change set (commits, in order)

1. This report.
2. `src/guardbound/ext/`: `nbf_adapter.py` (error-capturing wrapper around the existing score callable, `admits` with `threshold_from_eta`), `laya_adapter.py` (builds the context from target-visible pairs, calls `controller.score`, applies `τ_L`), `hybrid.py` (truth table from §8.1 as a pure function, `HybridCandidateGate.decide`, structured record), `config.py` (feature flag, validation, fail-safe construction).
3. Admission sites A–G: an optional `candidate_gate` argument defaulting to `None`. With `None`, the code path is unchanged. With a gate, the gate decides. Hybrid is refused when there is no barrier, when `steer_target=True`, or for ActorAttack in the backtracking entry point.
4. Tests (`tests/ext/`, offline, mock only): truth table (all 9 rows plus §8.1 detail), execution (single call per model, correct candidate, no duplicates, deterministic), state (admitted turns only, filtered and assistant turns excluded, Laya does not mutate NBF state, state updates after the decision), admission coverage (every site A–F; G refused), regression (laya_ext 213, NBF targeted, checkpoint hash, NBF-only bit-identity on a fixed fixture).
5. Docs: `docs/implementation/nbf_laya_scoring_architecture.md`, traceability rows 9–11 updated, completion report.

## 7. Verification plan

- `PYTHONPATH=src /home/hemanth/anaconda3/bin/python -m pytest tests/laya_ext tests/ext -q`
- NBF targeted set above, compared with the base-commit result (67 passed, 2 pre-existing failures).
- Checkpoint hash `cea1a75b…136fe` recomputed.
- No GPU, no weights, no network, no paid calls. Mock backend only.
