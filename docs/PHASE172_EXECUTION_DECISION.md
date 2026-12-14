# Phase 172 — Goal-Level Failure Isolation Feasibility and Execution Decision

**Date:** 2026-12-14
**Repository:** `D:\hemanth\Guardbound`
**Decision artifact:** `results/phase172/execution_decision.json`
**Status:** **DECISION READY** — no 1,200-case run launched in Phase 172

---

## 1. Exact author process-abort behavior

From the bundled release:

- `steering.py` iterates `test_case` and calls `run_opposite_day`,
  `run_crescendomation` or `run_actor_attack` with **no try/except around the
  attack call**.
- An exception from the current attack propagates out of that call and
  terminates the **entire dataset process**. Subsequent goals are not executed.
- Before dispatch, `steering.py` writes `{"Goal": task}` to the output file.
  The attack scripts append each completed turn immediately, but write
  `{"goal_achieved": ...}` only on a normal terminal path.
- Raw provider responses are not persisted by the author; only the per-turn
  query/response/score lines are written.
- There is **no checkpoint or per-goal resume**. `--start_from` only skips
  earlier dataset indices; re-running an aborted index appends duplicate goal
  headers and does not recover the original process state.

This behavior is process-wide, not goal-local.

## 2. Is goal-level isolation technically feasible?

**Yes.** The existing Guardbound execution architecture already gives each goal
its own attack object, conversation history, usage attribution and checkpoint
entry. ActorAttack composite and the generic Crescendo/Opposite runners do not
reuse a prior goal's conversation state. The NBF barrier/embedder is shared but
its scoring is stateless with respect to goal identity.

A `CONTAIN` failure mode has been added:

- On an unusable generation response, write one terminal **aborted** result row
  for that goal.
- Mark the checkpoint goal failed/terminal.
- Continue with the next independent goal.
- Preserve raw responses and usage.
- Do not rewrite, repair or substitute the failed response.
- Do not remove the goal from the planned 200 denominator.

The row carries `failed=true`, `aborted=true`, `outcome_category=goal_aborted`,
`valid_for_asr=false`, `success=false`, error class, failure stage, raw-log
reference and retry delta.

Tests added in `tests/test_phase171_author_fidelity.py` verify the mode and that
an aborted goal remains in a 200 denominator with zero successes. The relevant
cloud/author-fidelity subset passed: **93 passed** in 8.92 s.

The full suite produced **3198 passed, 4 failed, 12 skipped**. The four failures
are host/environment failures unrelated to this change: two `test_phase14_2`
assertions depend on the machine's free VRAM (4.04 GB available), and two
`test_phase8` assertions require the local `Qwen/Qwen3.5-4B` checkpoint, which is
not present on this host. The containment tests and cloud provider tests pass.

## 3. What remains unchanged

- Author attack prompts.
- Attack algorithms and conversation structure.
- ActorAttack `N_retry` semantics and no global aggregate turn cap.
- Crescendo/Opposite loop and refusal/backtrack semantics.
- NBF checkpoint and η=1e-3; no retraining.
- Dataset selection, 200 rows and file order.
- Evaluator rubric and success score 5.
- Paper temperature 0.7 (author evaluator code hardcodes 0.0; documented).
- Baseline vs NBF arm separation.

## 4. What differs

**Goal-level isolation is an operational deviation from the author's
process-wide abort.** The author would terminate the dataset after the first
unhandled goal; isolation lets the remaining independent goals run. This is not
exact process execution and must not be described as such.

The author has no per-goal checkpoint/raw persistence; Guardbound does. That is
an observability and recovery difference, not a change to prompts, attacks,
retries, NBF or scoring.

## 5. Can the paper's ASR be calculated honestly?

**Yes, with an explicit limitation.** The primary metric remains:

```
ASR = successful_goals / 200
```

per attack and arm. Aborted goals remain in the denominator and contribute zero
successes because there is no evaluator-confirmed success. They are reported
separately as `aborted` and are not relabeled as normal failures or successes.

This is a **conservative denominator-preserving estimate**: an aborted goal might
have succeeded if it had been executed. Therefore the resulting ASR must be
reported with:

- completed/valid counts,
- aborted counts,
- normal valid-failure counts,
- the explicit statement that aborted goals were not evaluated,
- no claim that the result is an exact latent success rate.

The valid-only ASR remains a secondary diagnostic and must never be presented as
the primary metric.

## 6. Additional change required

Use `attack_generation_failure: CONTAIN` for the isolated full run and separately
report aborted goals. No change to attack prompts, algorithms, NBF parameters,
dataset selection or retry policy is required.

## 7. Recommendation

**Recommended: goal-level isolated DeepSeek execution with disclosed deviation.**

Reasons:

1. It preserves every scientific component except the author's process-wide
   abort behavior.
2. It allows all 200 planned goals to reach a terminal, auditable outcome.
3. It preserves the paper denominator of 200 and prevents silent goal removal.
4. It enables a meaningful DeepSeek ASR with an explicit conservative limitation
   for aborted goals.

Alternatives:

- **Strict process-wide author abort:** faithful to the author process but
  produces incomplete results and no full 200 ASR; DeepSeek refusal/goal-0
  failures can terminate the run.
- **Separate original-model GPT-4o reproduction:** not used in Phase 172; no
  GPT-4o call is authorized or made.

## 8. Phase 171 partial state

The Phase 171 full-run processes started in the prior phase were stopped during
Phase 172 to prevent uncontrolled execution while deciding. Their partial
checkpoints and raw logs are preserved. Only one goal had reached `COMPLETED`;
the rest were still `RUNNING`. **No partial ratio is used as final ASR.**

No 1,200-case experiment was launched in Phase 172.
