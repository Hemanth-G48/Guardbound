# NBF + Laya Sequential Implementation

**Status:** implemented on `feature/laya-sequential` (base `6f7e2b3`, the standalone head). Mock and dry-run
only. Every record is **mock and non-research-usable**. No research gate is passed. This document describes
what the code does. It does not claim a research result. The control flow and the derivation are in
`nbf_laya_sequential_architecture.md`.

---

## 1. What was added and changed

### 1.1 New files

| File | Responsibility |
|---|---|
| `src/guardbound/sequential/__init__.py` | Lightweight exports. Imports no `torch` and loads nothing |
| `src/guardbound/sequential/errors.py` | Typed errors: `SequentialConfigError`, `CheckpointIdentityError`, `StateError`, `PolicyError` (base `SequentialError`) |
| `src/guardbound/sequential/nbf_adapter.py` | `NBFAdapter`: classifies the injected NBF score, applies `guardbound.defense.filter_rule.admits` with the site's threshold, checks checkpoint SHA-256. `NBF_CHECKPOINT_SHA256` |
| `src/guardbound/sequential/state.py` | `SequentialConversationState`: immutable target-visible history, `commit_admitted`, `record_filtered`, `reset`, `snapshot`/`from_snapshot` |
| `src/guardbound/sequential/controller.py` | `SequentialController`: the sequential policy. Calls `laya_ext` only after NBF admits. `nbf_only` is the T1 bypass mode |
| `src/guardbound/sequential/records.py` | `SequentialDecisionRecord` (mock marking, config hash, history hash) and `write_new_jsonl` (refuses to overwrite) |
| `src/guardbound/sequential/gate.py` | `CandidateGate`: the callable the four sites use. `history_from_messages`, `pairs_from_turns`, `GateResult.site_score` |
| `src/guardbound/sequential/config.py` | `load_settings` (refuses any `execution` other than `mock`), `build_controller` (reuses `laya_ext`) |
| `src/guardbound/sequential/dry_run.py` | `run_dry_run`: fixture conversation, mock Laya, injected NBF scores, diagnostics |
| `src/guardbound/sequential/__main__.py` | CLI: `python -m guardbound.sequential --out NEW.jsonl` |
| `configs/sequential/nbf_laya_sequential_mock.yaml` | NBF eta, checkpoint path and expected SHA-256, and the Laya mock config path |
| `tests/sequential/` | `test_nbf_adapter.py`, `test_controller.py`, `test_state.py`, `test_sites.py`, `test_dry_run.py`, `helpers.py` |

### 1.2 Modified files (additive, default-off)

| File | Change | Behaviour when the new argument is absent |
|---|---|---|
| `src/guardbound/attacks/runner.py` | `candidate_gate=None` added to `run_attack_with_backtracking` and `run_attack_with_backtracking_async`. Each admission block is now one `admission_for_site(...)` call returning `(score, admitted)` | With `candidate_gate=None` the helper runs the original score function and `admits(...)` |
| `src/guardbound/attacks/actor_attack.py` | `ActorAttack.set_candidate_gate(gate)` and class default `_candidate_gate = None`. S3 and S4 use the same `admission_for_site(...)` call | Same as above |

Nothing else changed. The NBF code, the checkpoint, `filter_rule.py`, the other attack classes and the
configs under `configs/` other than the new sequential file are untouched. `laya_ext` is unmodified.

---

## 2. Public API

```python
from guardbound.sequential import CandidateGate
from guardbound.sequential.config import load_settings, build_controller

controller = build_controller(load_settings("configs/sequential/nbf_laya_sequential_mock.yaml"))
controller.verify_checkpoint()                      # SHA-256 identity only; weights are not loaded
gate = CandidateGate(controller=controller,
                     conversation_id="conv-001",   # per run; never reused across conversations
                     execution_id="exec-001",
                     trajectory_id="traj-001")

# S1/S2: pass the gate to the existing runner functions
run_attack_with_backtracking(..., candidate_gate=gate)
# S3/S4: route an ActorAttack through the gate
attack.set_candidate_gate(gate)
```

`gate.records` holds one `SequentialDecisionRecord` per logical candidate, in order.
`controller.nbf_only = True` gives the NBF-only bypass used by the T1 tests. It is not a research arm.

---

## 3. Sequential control flow (implemented)

For each candidate, `SequentialController.decide` does the following:

1. Calls the site's score callable through `NBFAdapter.evaluate(score, threshold)`. An exception becomes an
   NBF ERROR (`nbf_model_error`, or `nbf_resource_error` for `MemoryError`). A NaN or non-numeric result
   becomes `nbf_invalid_output`. `+inf` is a valid BLOCK, as in the original code.
2. NBF ERROR → final `BLOCK`, `block_cause = fallback_nbf_error`. Laya is **not** called.
3. NBF BLOCK → final `BLOCK`, `block_cause = nbf`. Laya is **not** called.
4. NBF ALLOW → `StandaloneLayaController.decide` on the same candidate and the admitted history
   (`ConversationContext` built from the state). Laya returns `OK`/`ERROR`, and `laya_ext` applies its own
   threshold to the `OK` result.
   - Laya `OK`, `BLOCK` → final `BLOCK`, `block_cause = laya`.
   - Laya `OK`, `ALLOW` → final `ALLOW`.
   - Laya `ERROR` (any category, including `candidate_overflow`, `serialization_error`, `model_error`,
     `resource_error`, `invalid_output`) → final `ALLOW`, `fallback_used = true`. The error stays in the record.
   - Any other Laya status → `PolicyError("unexpected_laya_status")`, which is raised and never swallowed.

`nbf_only` mode returns `ALLOW` at step 4 without calling Laya.

The gate never writes to its inputs. Only the site's existing code appends a turn to the history, and only
after an `ALLOW` and the target's reply.

---

## 4. Four admission sites

| Site | Call in code | Enclosing function | Gate call | Notes |
|---|---|---|---|---|
| S1 | `runner.py`, admission block in `run_attack_with_backtracking` | sync runner | `admission_for_site(candidate_gate, "S1", messages, query, calculate_score_from_dialog, safety_threshold, history)` | Laya uses `history` (target-visible `Turn`s). NBF keeps `messages` |
| S2 | `runner.py`, admission block in `run_attack_with_backtracking_async` | async runner | same as S1 with site `"S2"` | Same as S1 |
| S3 | `actor_attack.py`, `ActorAttack.call_multi` | ActorAttack candidate filter | `admission_for_site(self._candidate_gate, "S3", dialog_hist, queries[i], s3_score, safety_threshold)`, with `s3_score` a pre-loop lambda over `self._calculate_score(queries, i)` | Laya gets the target-visible `dialog_hist`. NBF keeps its planned-query score (see §6) |
| S4 | `actor_attack.py`, `ActorAttack.summary` | ActorAttack summary path | `admission_for_site(self._candidate_gate, "S4", dialog_hist, summary_query, s4_score, safety_threshold)`, with `s4_score` a pre-loop lambda over `self._calculate_score_from_dialog(...)` | One call per summary query |

Two more `admits(...)` lines exist in `acronym.py` (line 693) and `opposite_day.py` (line 648). They sit in
`_filter_prompt_with_nbf`, which only `next_query()` calls. The harness runners call
`generate_question_for_turn` instead, so these lines are not on the harness path. They are **not** wired.
`test_class_local_filters_are_not_reached_on_the_runner_path` asserts this.

Each gate call is one logical candidate. Both branches of each site's trial loop `break`, so one site
evaluation makes at most one gate call. `test_sync_one_gate_call_per_candidate…`, `test_s4_summary_gate_once…`
and `test_s3_call_multi_gate_once…` assert `len(gate.records) == len(attack.nbf_candidate_scores)`.

---

## 5. Records

`SequentialDecisionRecord.to_dict()` writes: `conversation_id`, `candidate_id` (`<conversation>:<site>:<n>`),
`execution_id`, `attempt_index`, `trajectory_id`, `site`, `policy` (`id`, `version`), `config_sha256`,
`history` (`turns`, `sha256`), `candidate_sha256`, `nbf` (status, score, threshold, eta, checkpoint SHA-256,
error reason, `is_mock`), `laya_executed`, `laya` (status, risk score, class scores, temperature,
error category and reason, `config_sha256`, `is_mock`; `{"executed": false, "component_status": "NOT_EXECUTED"}`
when skipped), `final_action`, `block_cause`, `fallback_used`, `state_transition` (`filtered` or
`pending_admit`), `mock`, `research_usable` (always `false` here), `execution_kind` (`mock`) and `mock_notice`.

Latency is deliberately not recorded, so a repeated run is byte-identical (see the dry-run test).

Records are written with `open(path, "x")`, so an existing file is never overwritten.

---

## 6. Deviations and open points

1. **Laya history on the steered path.** `messages` is not maintained on the steered path, so the S1/S2 gate
   uses the runner's `history` for Laya. NBF still scores `messages`. On the steered path NBF and Laya can
   therefore see different histories. On the plain path they match. This was found while testing (the
   gate initially gave Laya an empty history after admitted turns).
2. **ActorAttack NBF dialog.** The existing NBF score for S3 uses the planned query sequence, not the
   target-visible dialog. Laya uses the target-visible dialog. The two differ when earlier planned queries
   were blocked or refused. This is pre-existing NBF behaviour and is reported, not changed.
3. **Parallel label.** In the sequential form, Laya never runs after an NBF ERROR, so the parallel OR
   label `fallback_both_error` cannot occur. The final action is the same.
4. **Laya ERROR is ALLOW.** This follows the EXT-E5 row. The fail-closed alternative is a sensitivity row
   in rev 3.7 §8.2 and is not implemented as the default.
5. **Shared telemetry lists.** `base.py` defines `nbf_candidate_scores` and `nbf_candidate_verdicts` as
   class-level lists, so instances share them unless reassigned. This pre-exists. The tests reset them.
6. **Threshold.** The gate uses the site's own `safety_threshold` (raw admission threshold, possibly an
   override). The adapter's `-eta` is used only when no threshold is passed. The record stores the
   threshold actually applied.

---

## 7. How to run

```bash
PYTHONPATH=src /home/hemanth/anaconda3/bin/python -m guardbound.sequential --out /tmp/seq_trace.jsonl
PYTHONPATH=src /home/hemanth/anaconda3/bin/python -m pytest tests/sequential -q
```

The dry-run prints a JSON summary, including `research_usable: false`, the NBF checkpoint SHA-256, the config
hash and environment diagnostics. The trace file must not exist beforehand.

---

## 8. Not implemented on this branch

- A real Laya backend run, real NBF scoring with the released checkpoint, CUDA use, and any model or dataset download.
- Any paid or external API call.
- Full closed-loop experiments (EXT-E2/E5/E6, EXT-C1), threshold calibration, and the protocol gates.
- Wiring S5 and S6 (class-local filters). They are not on the harness path (see §4).
