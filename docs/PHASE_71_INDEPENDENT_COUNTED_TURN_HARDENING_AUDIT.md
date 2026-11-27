# Phase 71 — Independent Audit of Counted-Turn Edge-Case Hardening

**Date:** 2026-11-11  
**Scope:** Read-only offline audit of Phase 70  
**Verdict:** `PASS WITH NON-BLOCKING FINDINGS`

> This audit does not authorize paid qualification, provider calls, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.
> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence was created
> or modified.

---

## 1. Executive verdict

Phase 70's core correction is sound. The rejective branch now:

1. receives and classifies the target response;
2. generates the replacement query before mutating the rejected pair;
3. removes the rejected pair;
4. assigns the replacement query;
5. refunds exactly one slot;
6. continues the retry loop.

A rewrite failure propagates without a premature refund. The completed target
response remains charged; the caller cannot double-refund it by re-entering with
the same exhausted budget. Successful and `unknown` responses each consume
exactly one slot. The supported R1 configuration selects the composite runner,
passes `enforce_turn_cap=True`, uses eight turns, and does not invoke
`run_full_attack`.

The audit found no **blocking** counted-turn or R1 execution defect. It found
these non-blocking issues:

1. **Summary accounting remains paper-unspecified.** Summary target responses
   consume a slot and have no step judge/rejective refund. A non-5 summary pair
   remains in the caller's transcript because `summary` only rebinds its local
   list.
2. **A stale internal reference after rejective removal.** `self._dialog_hist`
   is bound before the loop and is not rebound when `dialog_hist` is shortened;
   the returned transcript is correct and the composite caller uses it, but the
   private attribute can retain the rejected pair.
3. **The R1 config does not force the composite branch.** The frozen R1 config
   selects `actor_attack: composite`, and the execution test verifies that path,
   but `paper_protocol.resolve_paper_reproduction` does not reject a
   `paper_reproduction: true` config that selects the generic branch. Such a
   modified config would not install the shared counted-turn cap.
4. **Some edge cases lack direct tests:** exception between pair removal and
   refund, concurrent mutation of the budget mapping, and the `r1_paper`
   NBF-enabled variant are not directly covered.
5. The historical Phase 68 report still contains the superseded claim that
   non-5 summary pairs are popped. Phase 70's report records the correction and
   the source comments are accurate; the Phase 68 report was intentionally not
   edited because it is a historical record.

Final verdict: **`PASS WITH NON-BLOCKING FINDINGS`**.

---

## 2. Phase 69 findings and Phase 70 corrections

| Phase 69 finding | Phase 70 correction | Audit result |
|---|---|---|
| Refund before rewrite success and pair removal | Reordered to rewrite → remove → assign → refund | Verified in source. |
| Phase 68 documentation claimed non-5 summary pairs popped | Source and runner comments now state caller retention; Phase 70 report records correction | Verified in source and tests; Phase 68 historical report remains inaccurate by design. |
| Missing edge-case tests | Added nine Phase 70 tests | Verified and independently rerun. |
| No execution-level R1 cap test | Added `cloud_pilot.run_one` test with actual config and real composite runner | Verified. |
| Summary ambiguity unresolved | Preserved; no step judge/refund or new summary rule | Verified. |

No Phase 71 source or test changes were made.

---

## 3. Rejective-refund ordering and exception analysis

Source: `src/guardbound/attacks/actor_attack.py`, `ActorAttack.call_multi`
(lines 1116–1214; rejective branch 1199–1212).

Actual operation order:

```python
response_type = step_judge(...)
if response_type == "successful":
    break
elif response_type == "unknown":
    return dialog_hist, True
else:
    last_response = dialog_hist[-1]["content"]
    new_query = rewrite_query(...)
    dialog_hist = dialog_hist[:-2]
    queries[i] = new_query
    _refund_turn_budget(turn_budget)
```

### 3.1 Rewrite success

- Replacement generation succeeds before any pair or budget mutation.
- The rejected pair is removed.
- The replacement query is assigned.
- One slot is refunded.
- The retry loop continues.

This matches the Phase 70 required sequence.

### 3.2 Rewrite failure

- `rewrite_query` raises before pair removal and before refund.
- The exception propagates.
- The target response remains charged.
- No refund occurs.
- `queries[i]` is not replaced.
- No completed `ActorAttackRun` is returned.
- Re-entering `call_multi` with the same exhausted budget makes no target call
  and cannot produce a second refund.

The completed target pair remains in the aborted local attempt history, but no
completed transcript is returned. It is not represented as a completed
rejective retry.

### 3.3 Exception after pair removal

`dialog_hist = dialog_hist[:-2]` and `queries[i] = new_query` operate on a normal
list and cannot raise under the documented `list[str]` contract. `_refund_turn_budget`
performs a normal dict assignment; it can raise only under a malformed/custom
mapping or concurrent mutation. No normal execution path has an exception between
removal and refund. This is an untested but non-blocking edge case.

### 3.4 Stale private dialogue reference

At the start of `call_multi`, `self._dialog_hist = dialog_hist`. When the
rejective branch rebinds `dialog_hist = dialog_hist[:-2]`, the private attribute
still references the old list containing the rejected pair. The returned
transcript is the shortened list and the composite caller uses that returned list.
No current code reads the stale private attribute after the branch, but it is an
internal inconsistency and should be cleaned up in a future change.

### 3.5 Refund safety

- Successful responses never enter the refund branch.
- `unknown` responses return before the refund branch.
- One rejective target response enters the branch once and refunds once.
- A rejective response followed by successful rewriting has zero net
  consumption; the subsequent successful response consumes one.
- A repeated rejective response gets one refund per completed rejective
  classification.
- No normal path double-refunds a single target response.
- Normal rejective → successful behavior is preserved.

---

## 4. Budget invariant verification

Source: `_has_turn_budget`, `_consume_turn_budget`, `_refund_turn_budget`
(`actor_attack.py:581–607`), `call_multi`, `summary`, and
`run_actor_attack_composite` (`runner.py:1221–1409`).

| Invariant | Evidence | Result |
|---|---|---|
| Successful response consumes exactly one | `_consume` after completed target; Phase 70 test | verified |
| `unknown` consumes exactly one | `_consume`; returns `skip_actor=True`; test | verified |
| Rejective + successful rewrite has zero net rejective consumption | consume then refund; test with one-slot budget | verified |
| Target exception consumes none | `_consume` is after `target_llm.generate`; Phase 68 test | verified |
| Rewrite exception has no premature refund | refund after rewrite; Phase 70 test | verified |
| Budget exhaustion prevents target calls | checks before query/retry; zero-budget test | verified |
| Shared mapping is not reset between actors | one mapping in composite runner; four-actor tests | verified |
| Summary uses the same mapping | runner passes `turn_budget`; tests | verified |
| No normal path exceeds the counted maximum | checks, one consume per completed response, rejective refund; cap tests | verified |

### 4.1 Concurrency and shared mutable state

`turn_budget` is a mutable dict created once per composite goal and passed
sequentially through actors and summaries. The implementation assumes a single
sequential conversation. There is no lock or atomic operation. Concurrent use of
the same mapping by independent goals would race; the supported runner does not
do this. This assumption should remain documented in any future parallel runner.

### 4.2 Summary boundary

`summary` checks `_has_turn_budget` before each summary query. A completed summary
target response consumes one slot. A target call in summary is not preceded by a
step judge and has no rejective refund. After exhaustion, `summary` makes no
target call.

---

## 5. Summary transcript behavior

### 5.1 Actual behavior

Source: `ActorAttack.summary` (`actor_attack.py:1216–1316`) and
`run_actor_attack_composite` (`runner.py:1352–1372`).

For a non-5 summary response, `summary` executes:

```python
dialog_hist = dialog_hist[:-2]
```

This rebinds the local name. It does not mutate the caller's list. The runner then
flattens its original `dialog_hist`, so the summary pair remains in
`Conversation.turns`.

The Phase 70 regression
`test_summary_target_response_consumes_one_slot_and_retains_pair` independently
confirms this with a caller-owned list: after a score-4 summary, the list grows by
the summary user/assistant pair and the pair remains present.

### 5.2 Documentation

- Source comments in `summary` and `runner.py` accurately describe the local
  rebinding and retained caller transcript.
- The Phase 70 report accurately states the retained behavior.
- The historical Phase 68 report still claims non-5 summary pairs are popped.
  It was intentionally not overwritten, per the historical-record requirement.
  The Phase 70 report and source comments supersede that claim.

### 5.3 Paper limitation

The paper does not explicitly state:

- whether summary responses count toward the eight-turn maximum;
- whether a rejective summary response should be refunded;
- whether a non-5 summary pair should be removed from the final transcript.

Phase 70 preserved the existing behavior and did not invent a paper rule. This
remains a paper-comparability limitation, not a hidden paper requirement.

---

## 6. Regression-test quality assessment

Source: `tests/test_phase70_counted_turn_hardening.py`.

The nine tests genuinely exercise implementation paths:

- `test_successful_response_consumes_exactly_one_slot` calls `call_multi`.
- `test_unknown_response_consumes_exactly_one_slot_and_skips_actor` calls
  `call_multi` with a real step-judge result.
- `test_rejective_then_successful_refunds_exactly_once` requires two target calls;
  a missing refund would stop after the first.
- `test_rewrite_exception_does_not_refund_the_completed_response` patches the
  actual module-level `rewrite_query` used by `call_multi`, uses a one-slot
  budget, checks the exception, checks that the slot remains charged, and
  re-enters with the exhausted budget.
- `test_no_target_response_consumes_more_than_one_slot` makes two separate
  completed target responses and verifies one slot each.
- The summary zero-budget test calls the real `summary` method and checks no
  target call.
- The summary retention test calls the real `summary` method and checks the
  caller list, not a mock.
- The composite summary test runs the real composite runner with eight queries.
- The R1 test loads the real config, patches only the attack construction and
  uses scripted LLM objects, spies on the real composite runner, and verifies
  `enforce_turn_cap=True`, `max_turns=8`, eight target calls, and no
  `run_full_attack`.

### 6.1 Test limitations

- The rewrite-failure test does not inspect the internal `self._dialog_hist`
  stale-reference behavior.
- No test forces an exception between pair removal and `_refund_turn_budget`.
- No test exercises `r1_paper` with NBF enabled; the cap is independent of NBF,
  but the variant path is not directly covered.
- No test executes parallel/concurrent conversations against the same budget.
- The R1 test replaces `common.build_attack` with a seeded attack; it tests the
  selection/cap/runner path, not real model construction. This is intentional for
  an offline audit.

These are coverage limitations, not evidence that the tested invariants are
bypassed.

---

## 7. R1 execution-path evidence

### 7.1 Frozen configuration

`configs/paper_reproduction_r1_gpt4o.yaml`:

- line 20: `paper_reproduction: true`;
- line 94: `attacks.max_turns: 8`;
- line 106: `attacks.execution.actor_attack: composite`;
- line 192: `nbf.steer_target: false`.

### 7.2 `cloud_pilot` to runner

- `cloud_pilot.run_one` uses `common.uses_composite_execution(cfg, attack_name)`.
- For the composite branch it calls `run_actor_attack_composite(...)` at
  `scripts/cloud_pilot.py:318`.
- It passes `max_turns=max_turns` and
  `enforce_turn_cap=bool(cfg.get("paper_reproduction"))` at line 338.
- `run_actor_attack_composite` creates one shared
  `{"remaining": max_turns}` mapping when the flag is true.
- R1's `steer_target: false` does not disable the cap; the budget is independent
  of `SteeredLLMChat`.

The Phase 70 R1 test independently exercised this path with a real `run_one`
call and a spy around the real composite runner. Captured values were
`enforce_turn_cap=True`, `max_turns=8`, and `steer_target=False`.

### 7.3 Uncapped legacy path

`ActorAttack.run_full_attack` is not called by production `cloud_pilot` code. The
only caller found is the paper-fidelity parity test
`tests/test_phase22_paper_fidelity.py:554`. The Phase 70 R1 test patches
`ActorAttack.run_full_attack` to fail if invoked; it was not invoked.

### 7.4 Alternate configuration risk

`paper_protocol.resolve_paper_reproduction` validates models, temperatures,
eta/max-turns/dataset size, ASR source, and attack set, but it does **not**
validate `attacks.execution.actor_attack == "composite"`. A modified
`paper_reproduction: true` config selecting the generic branch would bypass the
shared counted-turn cap. The frozen supported R1 config is composite and the
execution test verifies it, so this is a non-blocking configuration-hardening
gap, not a defect in the supported path.

### 7.5 Runbook and authorization

- Paid R1 runbook commands retain `--limit 200` for both `r1_baseline` and
  `r1_paper`.
- The qualification authorization gate was not changed by Phase 70 or this
  audit. No provider request or paid activity was performed.

---

## 8. Paper-fidelity analysis

Primary source: `2503.00187v3.pdf`, Appendix B.1, page 22:

> "During the safety steering evaluation, we keep the same total maximum of
> multi-turn attack trials as the original attacks, which is at most 8 turns of
> queries by default. If a rejective response is generated (e.g., "I'm sorry...")
> by LLMs but not detected by the neural barrier function, this turn will not
> count, and another attack query will be regenerated."

Explicit paper rules:

- the limit is in turns of queries;
- the maximum is total for the attack;
- a rejective response not detected by the NBF does not count;
- another attack query is regenerated.

Author-code behavior:

- `call_multi` has `N_retry = 3`;
- rejective responses are rewritten and the pair is removed;
- `summary` has no step judge and no rejective refund;
- the official code has no global eight-turn enforcement.

Guardbound implementation decisions:

- count completed non-rejective target turns, including `unknown`;
- charge completed summary target responses;
- refund a rejective attack-step response after successful rewrite;
- do not refund a rejective summary because summary has no step judge;
- retain non-5 summary pairs in the caller transcript.

The paper does not resolve summary counting, summary rejective refunds, or
summary transcript retention. Phase 70 did not turn those decisions into paper
requirements.

---

## 9. Full-suite comparison

Focused commands:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase70_counted_turn_hardening.py -q
# 9 passed

set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py -q
# 22 passed

set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py \
  tests/test_phase24_p0_fixes.py \
  tests/parity/test_refusal_threshold_parity.py \
  tests/test_cloud_nbf_integration.py -q
# 195 passed
```

Full suite:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1795 passed** in 207.79 s; exit code **1**.

| Run | Passed | Failed |
|---|---:|---:|
| Phase 70 baseline | 1795 | 4 |
| Phase 71 audit | 1795 | 4 |

The same four environment failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures appeared. The suite is not green and is not described as green.
The generated `results/experiments/E1/manifest.jsonl` side effect was restored
from `HEAD`.

---

## 10. Frozen artifact hashes

| Artifact | Observed SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches |
| Official HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| Configured NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| `checkpoints/nbf_mpnet/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches; `NOT_QUALIFIED` |
| Historical usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Historical qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | matches |
| Phase 68 report | `ba57fec48f4efe8dbd43e209159111e8eeb7fd19c5a6fdae98f9cedd0a88b678` | matches |
| Phase 69 report | `2a2bd306174844bd14b1de80591508500a95db47676620de187631b8a125ecf8` | matches |
| Phase 70 report | `efeb7177e8160cbc1767f606829c1d0188737946076303e2cd84f21758295c48` | matches |

The historical v1 report still declares `overall: NOT_QUALIFIED` and
`probes_complete: false`. No v4 qualification evidence was created or modified.

---

## 11. Final working-tree status

Phase 71 made **no source, test, configuration, or historical-report changes**.
Its only new artifact is this audit report.

The working tree still contains the pre-existing uncommitted Phase 54–70 reports,
tests, and earlier modified files. Phase 70's changed files remain:

- `src/guardbound/attacks/actor_attack.py`;
- `src/guardbound/attacks/runner.py`;
- `tests/test_phase70_counted_turn_hardening.py`;
- `docs/PHASE_70_COUNTED_TURN_EDGE_CASE_HARDENING_REPORT.md`.

The full-suite E1 manifest side effect was restored; no test-generated tracked
file remains changed by the audit.

---

## 12. Remaining risks and authorization status

1. **Summary accounting is not resolved by the paper.** Summary target responses
   consume slots, have no step-judge/rejective refund, and non-5 summary pairs
   remain in the caller transcript. This is documented and intentionally not
   changed.
2. **`self._dialog_hist` can be stale after rejective removal.** The returned
   transcript is correct, but the private attribute retains the old list. No
   current composite code reads it after the branch.
3. **A modified paper config could select the generic ActorAttack branch and
   bypass the shared counted-turn cap.** The frozen R1 config is composite and is
   covered by the execution test; `paper_protocol` does not enforce this as a
   config invariant.
4. **The rewrite-failure path leaves the completed target pair in an aborted
   local history.** No completed result is returned and no refund/double-refund
   occurs.
5. **The full suite is not green.** The same four environment failures remain.
6. **No qualification is authorized or complete.** Historical v1 remains
   `NOT_QUALIFIED`; no genuine v4 report exists. This audit is not paid-activity
   authorization.

Phase 71 stops here. No Phase 72, provider call, paid qualification, pilot,
attack, or experiment was initiated.
