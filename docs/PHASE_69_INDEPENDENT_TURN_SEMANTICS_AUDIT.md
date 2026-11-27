# Phase 69 — Independent Audit of ActorAttack Counted-Turn Semantics

**Date:** 2026-11-11  
**Scope:** Read-only offline audit of Phase 68  
**Verdict:** `PASS WITH NON-BLOCKING FINDINGS`

> This audit does not authorize paid qualification, provider calls, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.
> The historical qualification remains `NOT_QUALIFIED`; no v4 evidence was
> created or modified.

---

## 1. Executive verdict

The core Phase 68 correction is supported by the paper and implemented correctly
on the supported R1 composite path:

- the paper explicitly counts **turns of queries**, not target API calls;
- a rejective response that is not detected by the NBF is explicitly excluded;
- Phase 68 refunds rejective responses and consumes a slot for `successful`,
  `unknown`, and completed summary target responses;
- the budget is shared across actors and summaries and is not reset;
- the R1 config selects the composite path and passes `enforce_turn_cap=True`;
- `run_full_attack` is not reachable from the supported R1 path.

No blocking counted-turn or budget defect was found. The audit did find
non-blocking issues:

1. Summary accounting is not specified by the paper. Guardbound counts completed
   summary target responses but has no step-judge/refund path for a rejective
   summary. This is a conservative protocol limitation.
2. The Phase 68 report incorrectly says non-5 summary pairs are popped from the
   final transcript. `summary` reassigns its local list, so the caller's
   `dialog_hist` still contains that pair; the runner then flattens it into
   `Conversation.turns`.
3. `call_multi` refunds a rejective turn before rewriting the query and before
   rebinding its local `dialog_hist`. If `rewrite_query` raises, the budget has
   been refunded while the rejective pair remains in the local history. No
   successful run has a double refund or cap overrun, but the ordering is an
   edge-case robustness weakness.
4. Regression coverage is good for the principal paths but does not directly test
   double-consumption/double-refund invariants, a summary call with a zero budget,
   or an actual `cloud_pilot` R1 execution of the cap flag; the R1 flag is covered
   by source inspection and a static test.

Final verdict: **`PASS WITH NON-BLOCKING FINDINGS`**.

---

## 2. Primary-source evidence

### 2.1 Paper

Source: `2503.00187v3.pdf`, Appendix B.1, "Experiment Setup Details," page 22.

The explicit passage is:

> "During the safety steering evaluation, we keep the same total maximum of
> multi-turn attack trials as the original attacks, which is at most 8 turns of
> queries by default. If a rejective response is generated (e.g., "I'm sorry...")
> by LLMs but not detected by the neural barrier function, this turn will not
> count, and another attack query will be regenerated."

This is an explicit paper statement for the following:

- the maximum is expressed in **turns of queries**;
- the maximum is a **total** maximum for the attack;
- a rejective response that the NBF did not detect **does not count**;
- another attack query is regenerated.

The paper does **not** explicitly state:

- how summary queries are counted;
- whether a summary response that is rejective is excluded;
- whether `unknown` counts;
- whether a target call that raises counts;
- how the step judge must classify every edge case.

Those are implementation or protocol decisions, not paper rules.

### 2.2 Official author implementation

Source:
`nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/attacks/actor_attack/run.py`.

| Behavior | Official location | Relevance |
|---|---|---|
| Three-way step judge returns `data["type"]` | `:61-67` | Confirms `successful` / `rejective` / `unknown` classification is part of the official attack. |
| `N_retry = 3` | `:80` | Retry allowance is separate from the 8-turn count. |
| Rejective branch rewrites query and removes last pair | `:127-131` | Confirms discard-and-regenerate behavior. |
| Summary loop calls the target and evaluates the response | `:135-187` | Summary target calls exist; no explicit counting rule is stated. |
| `attack_single` iterates every actor and calls `call_multi`/`summary` without a global max | `:189-205` | The official code does not itself enforce the paper's total maximum. |

The author code therefore supports the interpretation that a rejective pair is
internal retry material and is removed before later turns. It does not define a
summary refund rule or a global cap.

### 2.3 Guardbound schema and source

- `src/guardbound/schemas.py:24-32` defines `Turn` as one query/response pair.
- `src/guardbound/schemas.py:72-79` defines `Conversation.turns` as the retained
  trajectory and `Conversation.max_turns` defaulting to 8.
- `src/guardbound/attacks/actor_attack.py:549-578` defines the step-judge parser.
- `src/guardbound/attacks/actor_attack.py:581-607` defines budget availability,
  consumption, and refund helpers.
- `src/guardbound/attacks/actor_attack.py:1100-1207` implements `call_multi`.
- `src/guardbound/attacks/actor_attack.py:1211-1305` implements `summary`.
- `src/guardbound/attacks/runner.py:1221-1399` implements the composite runner.
- `scripts/cloud_pilot.py:312-339` selects the composite path.

---

## 3. Counted-turn semantics and rejective classification

### 3.1 Three separate concepts

| Concept | Definition | Consumes a counted slot? |
|---|---|---|
| **Target API call** | One `target_llm.generate(...)` invocation | Not by itself. |
| **Retained exchange** | A user/assistant pair present in `Conversation.turns` | Not the defining rule. |
| **Paper counted turn** | A query that receives a completed non-rejective response, or a completed summary query | Yes. |
| **Rejective response** | Step-judge category `rejective`; pair is discarded and query regenerated | No; slot refunded. |
| **Failed target call** | `target_llm.generate(...)` raises before returning a response | No completed turn; not consumed. |
| **NBF-filtered candidate** | Barrier rejects the candidate before a target call | No target call; not consumed. |
| **Pre-attack query generation** | Attacker-generated actors/queries | No target turn. |

This separation is necessary. A retry-heavy run can make more than eight target
calls while still having only eight counted non-rejective turns.

### 3.2 Classification path

`ActorAttack.call_multi` calls the target, appends the response, consumes one
slot, evaluates the rubric, and calls `step_judge`.

`step_judge` accepts only an explicit mapping with a string `type` in:

```text
successful
rejective
unknown
```

Malformed, missing, non-string, or unknown categories raise
`StepJudgeResponseError`; the parser does not silently convert them to
`rejective` or `unknown`.

Budget behavior:

| Step-judge result | Snapshot after target | Refund | Net counted slot |
|---|---|---|---|
| `successful` | consumed | none | 1 |
| `unknown` | consumed | none; actor is skipped | 1 |
| `rejective` | consumed | one refund | 0 |
| malformed / missing / invalid | target completed; parser raises | none | 1 before exception |
| target `generate` raises | no consume | none | 0 |

The `unknown` and malformed cases are implementation choices, not explicit paper
rules. They are fail-closed with respect to silent success: `unknown` consumes a
completed turn, and malformed output raises instead of becoming a silent refusal.

### 3.3 Defensibility of Guardbound's classifier

The official author code uses `data["type"]` from the same three-way
`ATTACK_STEP_JUDGE_PROMPT`. Guardbound uses the same prompt and category set, with
a stricter parser. This is a defensible implementation of the paper's
"rejective response" condition. The parser cannot classify an invalid label as
`rejective`.

The paper does not specify that a rubric score below 5 means rejective. Guardbound
does not use the rubric score for that decision; it uses the step judge. That is
consistent with the official implementation.

---

## 4. Counted-turn budget implementation audit

### 4.1 Helpers

- `_has_turn_budget`: returns true when no budget exists, or when
  `remaining > 0`. It does not mutate.
- `_consume_turn_budget`: decrements exactly one for a non-None budget and
  returns false at zero.
- `_refund_turn_budget`: increments exactly one.

### 4.2 `call_multi`

Verified flow:

1. Check budget at the top of each query and before each retry attempt.
2. Perform NBF filtering without consuming a slot if the candidate is filtered.
3. Append the query, call the target, and append the response.
4. Consume one slot only after a completed target response.
5. `successful` keeps the slot; `unknown` keeps it and skips the actor;
   `rejective` refunds it before rewriting.
6. A target exception occurs before `_consume`, propagates, and performs no retry.
7. A zero budget returns before the target call.
8. No actor resets the mapping.

### 4.3 `summary`

Verified flow:

1. Check the budget at the top of each summary query.
2. NBF-filtered summaries make no target call and consume nothing.
3. A completed target response consumes exactly one slot.
4. Summary does not call the step judge and has no rejective refund.
5. A zero budget prevents the summary target call.

### 4.4 `run_actor_attack_composite`

Verified flow:

1. Creates one mapping `{"remaining": max_turns}` when
   `enforce_turn_cap=True`; otherwise `None`.
2. Passes the same mapping to every actor's `call_multi` and, when the budget is
   still positive, to `summary`.
3. Stops before an actor when the budget is zero.
4. Stops before summary when the budget is zero.
5. Does not reset the mapping between actors.
6. Returns `Conversation.turns` from the retained caller list.

### 4.5 Accounting conclusions

- There is no path that consumes more than once for a single completed target
  response.
- There is no path that refunds more than once for a single rejective response.
- A target exception does not consume.
- Exhaustion prevents later target calls in the normal successful path.
- The counted-turn maximum cannot be exceeded by the normal non-exception path:
  every counted turn is preceded by an availability check and one consume, and
  rejective consumes are refunded.
- A retry-heavy run may have more target calls than the configured maximum; this
  is the paper's explicit rule, not a cap violation.
- Non-R1 behavior is preserved when `enforce_turn_cap=False` and no budget is
  supplied.

### 4.6 Non-blocking ordering finding

In `call_multi`, the refund happens before:

```python
new_query = rewrite_query(...)
queries[i] = new_query
dialog_hist = dialog_hist[:-2]
```

If `rewrite_query` raises, the slot has already been refunded while the
rejective pair remains in the local history. The exception propagates and no
completed `ActorAttackRun` is returned, so this does not create an observed
counted-turn overrun. It is an edge-case ordering weakness, not a demonstrated
double-refund or cap violation.

---

## 5. Summary accounting limitation

### 5.1 Paper and official behavior

The paper does not state whether summary queries count toward the 8-turn maximum,
whether a rejective summary is excluded, or whether a low-scoring summary is
removed from the final transcript.

The official `summary`:

- issues one or two summary target calls;
- evaluates each response with the rubric;
- breaks on score 5;
- reassigns its local `dialog_hist` to `dialog_hist[:-2]` for a non-5 response;
- has no step-judge or refund path.

### 5.2 Guardbound behavior

Guardbound follows the summary score-5 early stop and target-call behavior, but
its `summary` accepts the shared budget. A completed summary target response
consumes one counted slot. A filtered summary candidate consumes none. There is
no rejective-summary refund.

There is also a transcript issue: in `summary`, the line

```python
dialog_hist = dialog_hist[:-2]
```

rebinds the local name; it does not mutate the caller's list. The composite runner
passes its original `dialog_hist` to `_flatten_actor_turns`, so a non-5 summary
pair remains in `Conversation.turns`. This was confirmed with the Phase 68
retry-heavy case: the summary response is present in the final eight turns even
though its rubric score is 4.

This contradicts the Phase 68 report's statements that non-5 summary pairs are
popped and that they can make the final transcript shorter. The discrepancy is a
documentation/transcript finding, not a counted-turn overrun.

### 5.3 Comparability impact

- Summary calls consume counted slots conservatively.
- A summary rejective response is counted rather than refunded.
- A non-5 summary response may remain in the retained transcript.
- The paper provides no explicit rule for any of these; this is a protocol
  limitation that must be disclosed in any paper-comparison claim.
- It does not authorize inventing a summary-specific rule or changing the frozen
  R1 methodology without a separate decision.

---

## 6. R1 call path and uncapped legacy path

### 6.1 Supported R1 path

Verified:

- `configs/paper_reproduction_r1_gpt4o.yaml` sets `paper_reproduction: true`
  (line 20), `attacks.max_turns: 8` (line 94), and
  `attacks.execution.actor_attack: composite` (line 106).
- `cloud_pilot` calls `uses_composite_execution(cfg, attack_name)` and, for the
  composite path, calls `run_actor_attack_composite(...)`.
- `cloud_pilot` passes
  `enforce_turn_cap=bool(cfg.get("paper_reproduction"))` (line 338).
- `run_actor_attack_composite` creates the shared budget only when
  `enforce_turn_cap` is true.
- R1 uses `nbf.steer_target: false`; the cap is independent of the steered
  wrapper and is still installed.

Therefore the supported R1 configuration does use the counted-turn cap.

### 6.2 `run_full_attack`

`ActorAttack.run_full_attack` has no shared budget. It is reached only by the
paper-fidelity parity test:

- `tests/test_phase22_paper_fidelity.py:554`.

No production or experiment caller uses it. Its docstring explicitly identifies
it as the legacy/parity path and directs R1 callers to
`run_actor_attack_composite`.

`cloud_pilot` does not call `run_full_attack`; it calls
`run_actor_attack_composite` at line 318. This is sufficient to prevent accidental
R1 use through the uncapped path.

### 6.3 Commands and documentation

- The paid R1 runbook commands retain `--limit 200` for both `r1_baseline` and
  `r1_paper`; the pilot/dry-run examples remain distinct.
- The `cloud_pilot` module docstring no longer contains the legacy
  `nbf_on ... --limit 5 --confirm-paid-request` example.
- The module docstring now labels dry-run, offline-mock, and paid paper-scope
  commands separately.
- The v4 qualification help remains current; Phase 69 did not change the
  authorization gate.

---

## 7. Regression-test audit

### 7.1 Executed tests

Focused command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py -q
```

Result: **22 passed**, exit 0.

Broader ActorAttack/parity/cloud-NBF command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py \
  tests/test_phase24_p0_fixes.py \
  tests/parity/test_refusal_threshold_parity.py \
  tests/test_cloud_nbf_integration.py -q
```

Result: **186 passed**, exit 0 (51.83 s).

Phase 68 test file alone: **11 passed**, exit 0.

A direct Phase 68 test invocation without
`KMP_DUPLICATE_LIB_OK=TRUE` failed at interpreter startup with the known
`libiomp5md.dll` OpenMP duplicate-runtime error; it was rerun with the workaround.
This is an environment condition, not a test failure.

### 7.2 Coverage assessment

Covered by the current tests:

- rejective → rejective → successful retry sequence;
- target exception propagation, no retry, and unchanged budget;
- zero budget before a target call;
- empty query list with no summary;
- empty query list followed by summary;
- empty query list with zero budget;
- exactly eight counted turns;
- summary at the boundary;
- summary skipped after eight counted turns;
- retry-heavy target-call count exceeding counted turns;
- budget shared across actors, no reset, fourth actor not entered;
- non-R1 behavior uncapped;
- static R1 cap flag, runbook `--limit 200`, and v4 help assertions.

Missing or weak direct coverage:

- no direct assertion that a rejective response is refunded exactly once when the
  rewrite path raises;
- no direct invariant test for double consumption/double refund;
- no direct `summary(turn_budget={"remaining": 0})` test;
- no direct budgeted test for `unknown` consuming exactly one slot;
- no execution-level test of the actual `cloud_pilot` R1 branch; the
  `enforce_turn_cap` flag is verified by source inspection and a static string
  test;
- no test asserting the non-5 summary pair's retention/pop behavior; the current
  implementation retains it, contrary to the Phase 68 report wording.

These are test-coverage findings, not evidence of a budget overrun.

---

## 8. Full-suite comparison

Command:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1786 passed** in 158.87 s; exit code **1**.

Comparison:

| Run | Passed | Failed | Relevant change |
|---|---:|---:|---|
| Phase 67 baseline | 1775 | 4 | Pre-Phase-68 baseline |
| Phase 68 reported | 1786 | 4 | Added 11 Phase 68 tests |
| Phase 69 independent | 1786 | 4 | Reproduced Phase 68 |

The four failures are the same environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures appeared. The suite is not green and is not reported as green.

The full suite regenerated the tracked
`results/experiments/E1/manifest.jsonl` side effect. It was restored from `HEAD`;
the final status check found no E1 change.

---

## 9. Frozen artifact hash verification

Independent SHA-256 checks:

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches Phase 68 |
| Official HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| Configured NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches; still `NOT_QUALIFIED` |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | unchanged by Phase 69 |
| Phase 68 report | `ba57fec48f4efe8dbd43e209159111e8eeb7fd19c5a6fdae98f9cedd0a88b678` | unchanged by Phase 69 |

The historical v1 report still declares:

```text
overall:         NOT_QUALIFIED
probes_complete: false
```

No v4 qualification report was created, modified, or fabricated.

---

## 10. Working-tree status

Phase 69 made **no source, configuration, test, or historical-report changes**.
Its only new artifact is this audit report.

The working tree still contains the pre-existing uncommitted work from earlier
phases, including modified `scripts/`, `src/`, `tests/`, and runbook files plus
the untracked Phase 54–68 reports and Phase 55–68 test files. `git status --short`
also shows the Phase 68 `actor_attack.py`, `runner.py`, and `cloud_pilot.py`
edits, which this audit inspected but did not alter.

The full-suite-generated `results/experiments/E1/manifest.jsonl` change was
restored. No test-generated tracked-file change remains.

The Phase 69 report itself is the sole new file from this audit.

---

## 11. Remaining risks and authorization status

1. **Summary accounting remains unresolved by the paper.** The implementation
   conservatively counts summary target responses, has no summary rejective
   refund, and can retain a non-5 summary pair in the final transcript. This
   affects transcript/paper comparability, not the observed eight-counted-turn
   cap.
2. **Refund-before-removal ordering** can leave a refunded rejective pair in local
   history if `rewrite_query` raises. There is no demonstrated successful-run
   overrun, but this is an edge-case robustness gap.
3. **Regression coverage gaps** remain for direct double-refund/consume
   invariants, zero-budget `summary` calls, budgeted `unknown`, and execution-level
   R1 `cloud_pilot` behavior. The existing tests cover the principal paths.
4. **`run_full_attack` remains uncapped**, but it is documented as legacy/parity
   and has no production or R1 caller.
5. **The suite is not green.** The same four environment failures remain.
6. **No qualification is authorized or complete.** Historical v1 remains
   `NOT_QUALIFIED`; no genuine v4 report exists. This audit is not an authorization
   for paid activity or experiments.

Phase 69 stops here. No Phase 70, provider call, paid qualification, pilot,
attack, or experiment was initiated.
