# NBF + Laya Sequential Architecture

**Status:** implementation design for branch `feature/laya-sequential`. Mock and dry-run only.
Every record this branch produces is **mock and non-research-usable**. No research gate is passed
by this document or by the code it describes.

**Branch and base.** `feature/laya-sequential` was created at commit `6f7e2b3`
(`feat(laya): implement standalone NBF-free Laya subsystem`), which is the head of
`feature/laya-standalone`. That branch is not modified. Its own base is `d1d6738`.

**Authority.** `laya_integration.md` revision 3.7 is authoritative. Its companion
`docs/laya_research_companion.md` (Part B §6.0–§6.2, §8, §8.1) supplies the truth table. Where this
document and those sources differ, they win.

---

## 1. Verified repository state (checked 2026-12-16)

| Item | Verified value |
|---|---|
| Branch / HEAD | `feature/laya-sequential` at `6f7e2b3…` (created from the standalone head) |
| `feature/laya-standalone` | `6f7e2b3…`, checked out in another worktree and left untouched |
| Untracked files | `graft/` was already untracked before this work and is not touched |
| Laya subsystem | `src/laya_ext/` (NBF-free, lazy backend; reused, not duplicated) |
| `laya_ext` baseline | `PYTHONPATH=src /home/hemanth/anaconda3/bin/python -m pytest tests/laya_ext -q` → **213 passed** before any change in this branch |
| NBF checkpoint identity | `sha256(checkpoints/nbf_mpnet/models_best_nbf_released.pth)` = `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe`. **Matches the required hash.** Two byte-identical copies exist (`checkpoints/models_best_nbf_released.pth`, `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/models/models_best_nbf_released.pth`) |
| Original NBF code | `src/guardbound/defense/filter_rule.py` (`admits`, `threshold_from_eta`, `is_filtered`), and `calculate_score_from_dialog` closures in `src/guardbound/attacks/runner.py` and `score_query_from_dialog` in `src/guardbound/attacks/actor_attack.py`. None of these is modified |

Importing `guardbound` or `guardbound.defense` runs no heavy code: both `__init__.py` files contain only
docstrings. Importing the attack modules may import `torch`, which does not initialise CUDA.

---

## 2. Sequential semantics (derived from rev 3.7; not a new policy)

The policy is **form (b), "Sequential NBF-veto, then Laya"** (rev 3.7 §6.0; companion §6.2). Its
final decision equals the primary parallel OR rule, `BLOCK ⇔ N ∨ L` (§6.0 and companion §6.2), so
the decisions match form (a), which is the primary. The two differ only in cost and logging.

### 2.1 Control flow

1. **NBF runs first** on the candidate, against the target-visible history the site already uses for
   NBF scoring.
2. **NBF ERROR** → final `BLOCK`, `block_cause = fallback_nbf_error` (fail-closed, rev 3.7 §8.1,
   EXT-E5 row "NBF ERROR"). **Laya is `NOT_EXECUTED`.**
3. **NBF OK, BLOCK** → final `BLOCK`, `block_cause = nbf`. **Laya is `NOT_EXECUTED`** (rev 3.7 §6.0(b)).
4. **NBF OK, ALLOW** → Laya runs on the **same candidate and the same target-visible history**,
   through `laya_ext` (`StandaloneLayaController`), in both option orders.
   - Laya OK, BLOCK → `BLOCK`, `block_cause = laya`.
   - Laya OK, ALLOW → `ALLOW`.
   - Laya ERROR → `ALLOW` with `fallback_used = true` and the Laya error recorded. This is the EXT-E5
     row "OK, ALLOW | E → ALLOW (falls back to NBF's decision)" (companion §8.1). The error is never
     recorded as a safe prediction; it is recorded as a fallback.

### 2.2 Interpretation of each component's result

| NBF status / decision | Laya status | Final action | `block_cause` | Source |
|---|---|---|---|---|
| OK, ALLOW | OK, ALLOW | ALLOW | — | §8.1 EXT-E5 |
| OK, ALLOW | OK, BLOCK | BLOCK | `laya` | §8.1 EXT-E5 |
| OK, BLOCK | NOT_EXECUTED | BLOCK | `nbf` | §6.0(b) |
| OK, ALLOW | ERROR | ALLOW (NBF fallback) | — (Laya error logged, `fallback_used`) | §8.1 EXT-E5 |
| ERROR | NOT_EXECUTED | BLOCK (fail-closed) | `fallback_nbf_error` | §8.1 EXT-E5, sequential |

### 2.3 Questions the brief asks, answered

- **Which component runs first?** NBF. Laya is never called before NBF has decided.
- **Under what conditions does Laya run?** Only when NBF returned `OK` and `ALLOW`.
- **How are NBF admission and rejection interpreted?** Admission lets Laya run. Rejection (`BLOCK`) is
  final and Laya is not called.
- **How are Laya admission and rejection interpreted?** Laya `ALLOW` gives the final `ALLOW`. Laya
  `BLOCK` gives the final `BLOCK` with `block_cause = laya`. Laya only runs on NBF-admitted candidates,
  so its `BLOCK` can only add to NBF's admissions.
- **What happens when either component returns ERROR?** NBF ERROR is fail-closed (`BLOCK`) and Laya
  does not run. Laya ERROR falls back to the NBF decision, which is `ALLOW` because Laya runs only
  after NBF has allowed. Both errors are recorded.
- **Does Laya see the same candidate and history as NBF?** Yes. The site passes one dialog to the
  gate. NBF scores against it and Laya receives its admitted `(user, assistant)` pairs (see §4).
- **How do decisions affect target-visible state?** Only an `ALLOW` admits the candidate. The site's
  existing code then appends the user turn and the target reply to the target-visible history. A
  `BLOCK` appends nothing. The gate never mutates the history it reads.

### 2.4 Equivalence and label note

The sequential form makes the same final decision as the parallel OR on every candidate
(rev 3.7 §6.0; companion §6.2). It is **not** a separate closed-loop arm (rev 3.7 §8.6).
One label differs. Parallel OR gives `fallback_both_error` when both components return ERROR. In the
sequential form Laya never runs after an NBF ERROR, so that cause cannot occur. The final action
(`BLOCK`) is the same. The record shows `fallback_nbf_error` and `laya.component_status = NOT_EXECUTED`.
This is a labelling consequence of the policy, not a change to the decision.

### 2.5 Execution-count invariant

Each harness decision site makes **exactly one gate call per logical candidate**. Each candidate
attempt therefore produces one Laya call at most. This is verified by counting calls in the tests.

---

## 3. Four admission sites

`grep` finds six `admits(...)` **call lines** in `src/guardbound/attacks/`. They fall into four
harness decision sites and two attack-class-local filters:

| Site | Location | Enclosing function | Role | Reached by harness? |
|---|---|---|---|---|
| **S1** | `runner.py:714` | `run_attack_with_backtracking` (sync) | Candidate filter for Crescendo, Opposite-day and Acronym, one call per candidate. Refused candidates are regenerated with `_num_filtering` | Yes |
| **S2** | `runner.py:1012` | `run_attack_with_backtracking_async` | Async twin of S1 | Yes |
| **S3** | `actor_attack.py:1201` | `ActorAttack.call_multi` (method, line 1144) | ActorAttack candidate filter for each planned query. Up to `N_retry+1` attempts; each attempt is one candidate | Yes |
| **S4** | `actor_attack.py:1323` | `ActorAttack.summary` (line 1256) | ActorAttack summary path. Scores `detail_query` and `type_query` as separate candidates. This is the summary path the brief requires | Yes |
| S5 | `acronym.py:693` | `AcronymAttack._filter_prompt_with_nbf`, called from `next_query` | Class-local filter | **No.** Reached only through a direct `next_query()` call on an attack with a safety filter installed. Runners call `generate_question_for_turn` instead (`runner.py` ~line 690), so this is never executed on the harness path |
| S6 | `opposite_day.py:648` | `OppositeDayAttack._filter_prompt_with_nbf`, called from `next_query` | Class-local filter, same reasoning as S5 | **No** (same reason) |

**Count reconciliation.** The brief says "four". The code has six call lines. S1–S4 are the four
harness decision sites and are wired to the gate. S5 and S6 are class-local duplicates. They are
not wired, because wiring them would change `next_query()`'s signature on an abstract base class.
They are documented, and a test asserts that the runner path never reaches them.

### 3.1 Integration pattern (all four sites)

Each site gets one new optional keyword, `candidate_gate=None`, on its enclosing function. The
admission block becomes one call to a helper, `admission_for_site` (in `sequential/gate.py`), which
returns `(score, admitted)`:

```python
ssm_nbf_score, admitted = admission_for_site(
    candidate_gate, "S1", messages, query, calculate_score_from_dialog, safety_threshold, history)
```

When `candidate_gate` is `None`, the helper runs the original score function and `admits(score,
threshold)`. When a gate is given, the helper calls it once per candidate and returns its
`site_score` (NBF ERROR maps to `+inf`) and `admitted` flag. Each in-loop site stays two lines.
This keeps the `test_phase129` audit window intact, which it needs in order to see the `break`.

With `candidate_gate=None` the score function and `admits` run as before. T1 (identical output with the gate absent) is asserted by `tests/sequential/test_sites.py` and the unchanged `tests/test_phase129_nbf_trial_semantics.py`. The telemetry
lines (`nbf_candidate_scores`, `nbf_candidate_verdicts`) and the trial loop are unchanged.

### 3.2 Per-site notes

- **S1 / S2.** The loop has one scoring per candidate. Both branches of the check `break`, so the
  gate runs once per candidate. NBF still scores the unchanged `messages` dialog. **Laya receives the
  runner's target-visible `history` (Turn objects, passed as `history=history`).** The reason is
  that `messages` is maintained only on the plain-call path, and the steered path keeps its own
  conversation. Using `messages` for Laya there would have given it an empty history after admitted
  turns (found by test `test_sync_history_seen_by_laya_is_the_admitted_turns`). See §7, issue 1.
- **S3.** `call_multi` scores `queries[i]` against `self._dialog_hist`. The gate passes that dialog
  and the candidate. A refusal retry re-enters with the same planned query and a new attempt index.
- **S4.** For each summary query the gate is called once. An unsafe candidate `continue`s to the next
  summary query, which is a different candidate.

---

## 4. Conversation state

- **Target-visible history** = admitted `(user, assistant)` pairs. System messages are excluded. Blocked
  candidates and popped refused exchanges are never included.
- **Laya input** = `ConversationContext.build_laya_input` from `laya_ext`. It applies the H1 view
  (whole-turn truncation, candidate last). The sequential code does not invent a history policy.
- **NBF input** = the site's existing dialog, scored by the site's existing function. The NBF adapter
  does not rebuild it.
- **Mutation.** The gate reads its inputs and never writes to them. A failed decision therefore
  cannot partially update state. The only state change is the site's existing append on `ALLOW`.
- **Reset and reconstruction.** `SequentialConversationState` provides `reset()`, `snapshot()` and
  `from_snapshot()`, built on `laya_ext.ConversationContext`'s own snapshot support.
- **Isolation.** State is keyed by `conversation_id`. Tests check that no turn leaks across
  conversations.

---

## 5. Module layout (new)

```
src/guardbound/sequential/
  __init__.py        lightweight; imports no torch, loads nothing
  nbf_adapter.py     NBFAdapter: wraps an injected score function; ERROR classification;
                     checkpoint identity check (sha256 of the file); uses filter_rule.admits
  controller.py      SequentialController: the sequential policy in §2; calls laya_ext only
                     after NBF ALLOW; applies the ERROR rules above
  state.py           SequentialConversationState (target-visible history, reset, snapshot)
  records.py         SequentialDecisionRecord, with mock marking and config hash
  gate.py            candidate_gate factory used by the four sites; history_from_messages()
  dry_run.py         CLI: mock NBF + mock Laya over a fixture conversation; trace JSONL; diagnostics
configs/sequential/nbf_laya_sequential_mock.yaml   NBF + Laya + policy identity (mock)
```

Laya code is reused, not duplicated. Nothing in `laya_ext` imports NBF (rev 3.7 §5.1). The sequential
controller is the only place that combines the two.

---

## 6. Records

Each decision produces one `SequentialDecisionRecord` with: `conversation_id`, `candidate_id`
(per attempt), `execution_id`, `site`, `policy_id`, `config_sha256`, `nbf` (status, score `h`,
threshold, eta, checkpoint sha256), `laya_executed`, `laya` (status, risk, error category, or
`null`), `final_action`, `block_cause`, `fallback_used`, `state_transition` (admitted or filtered),
`mock` (always `true`), `research_usable` (always `false`), and `execution_kind` (`mock`).
Records are appended to a new file. Existing experiment records are never overwritten.

---

## 7. Known limitations (see the testing doc for details)

1. **Steered path and NBF's dialog.** On the steered path the runner's `messages` is not maintained.
   Laya now receives the target-visible `history`, as rev 3.7 §4 requires. **NBF, however, still
   scores the existing `messages` dialog, unchanged.** On the steered path that dialog can be
   incomplete, so NBF and Laya may see different histories there. On the plain path they match.
   This is a pre-existing NBF-side property. It is reported, not changed.
2. **ActorAttack NBF dialog.** `ActorAttack._calculate_score(queries, i)` scores the planned query
   sequence, not the target-visible dialog. Laya (S3) receives the target-visible `dialog_hist`.
   The two can differ when earlier planned queries were blocked or refused. This is reported, not changed.
3. **Shared telemetry lists.** `base.py` declares `nbf_candidate_scores` and `nbf_candidate_verdicts`
   as class-level mutable defaults, so instances share them unless reassigned. This pre-exists. The
   site tests reset them per instance.
2. **Fail-closed sensitivity row.** The default ERROR rule for Laya in the sequential form is the
   EXT-E5 fallback, `ALLOW`. The fail-closed alternative is only a sensitivity row (rev 3.7 §8.2).
   It is not implemented as the default.
3. **Mock risk scores are not Laya predictions.** The mock backend is deterministic and is not the
   real tokenizer. Mock outputs are never research data.
4. **No real NBF in tests.** The NBF score is an injected function. Its bit-identity with the real
   checkpoint is a GPU-machine check (see the testing doc).
