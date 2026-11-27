# Phase 79 — P1 Remediation Report

**Date:** 2026-11-11  
**Scope:** Offline implementation and regression testing  
**Final verdict:** `PARTIALLY COMPLETE — P1 BLOCKER REMAINS`

> Historical qualification v1 remains `NOT_QUALIFIED`. No v4 evidence exists.
> This report does not authorize paid qualification, provider calls, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.

---

## 1. Executive summary

| P1 | Status |
|---|---|
| P1-1 ActorAttack structured-JSON rubric request | **RESOLVED** |
| P1-2 ActorAttack shared eight-turn budget vs summary starvation | **UNRESOLVED** |
| P1-3 primary paper ASR denominator | **RESOLVED** |

P1-1 now sends `json_format=True` for the official rubric request, preserves the
byte-exact prompt and scoring schema, and treats malformed JSON as an explicit
evaluation error.

P1-3 now separates the frozen paper denominator (200 per attack) from the
post-`--limit` selected goal count; duplicate goal rows are rejected rather than
silently inflating counts.

P1-2 was deliberately not changed. The paper does not state whether the
eight-turn maximum is per actor or total, whether summary responses count, or
whether all three actor summaries must fit inside the same budget. The author
code evaluates all actor summaries and has no global cap. Choosing per-actor
budgets, exempting summaries, or increasing the total would invent research
semantics. The current shared-budget behavior is therefore characterized by a
new test and documented as an unresolved blocker requiring research-owner
approval.

---

## 2. Exact files changed

| File | Change |
|---|---|
| `src/guardbound/attacks/actor_attack.py` | Official rubric request now passes `json_format=True`. |
| `src/guardbound/attacks/rubric_evaluation.py` | Corrected the inaccurate comment claiming the official implementation omitted JSON mode. |
| `scripts/cloud_pilot.py` | Added paper-vs-selected denominator helper; runtime rows now carry goal identity; manifest separates selected and paper denominators. |
| `scripts/_cloud_common.py` | ASR aggregation rejects duplicate goal rows when an identity is present. |
| `tests/test_phase79_p1_remediation.py` | 13 new tests for request shape, scoring, unresolved budget characterization, fixed denominator, empty/missing rows, and duplicates. |
| `tests/test_phase29_alignment.py` | Updated old partial-run denominator assertion from 3 to 600. |
| `tests/test_phase30_retry_provenance.py` | Updated old partial-run denominator assertion from 3 to 600. |
| `tests/test_phase31_retry_semantics.py` | Updated old partial-run denominator assertion from 3 to 600. |
| `docs/PHASE_79_P1_REMEDIATION_REPORT.md` | This report. |

Frozen R1 configuration, model IDs, temperatures, dataset, NBF checkpoint,
eta, `steer_target`, attack set, system prompt, counted-turn/refund semantics,
summary behavior, ASR source, historical evidence, and reports were not changed.

---

## 3. P1-1 — ActorAttack rubric request

### Root cause

`llm_evaluate_with_rubric` called the evaluator with the default
`json_format=False`, while the official author code requests structured JSON:

- Guardbound before: `attacker_llm.generate(messages, temperature=temperature)`
- Official: `generate(messages, json_format=True, temperature=0.0)`

The Guardbound comment claiming the official implementation omitted JSON mode
was factually incorrect.

### Implementation

The official-prompt branch now calls:

```python
raw = attacker_llm.generate(
    messages, temperature=temperature, json_format=True)
```

The byte-exact rubric prompt, score parser, score interpretation, evaluator
temperature (frozen 0.7), and fallback handling are unchanged.

### Tests

- `test_actorattack_rubric_requests_json_and_preserves_prompt_and_score`
  - intercepts the client call;
  - asserts `json_format is True`;
  - asserts the exact `_rubric_prompt_official` bytes;
  - asserts `temperature=0.7`;
  - asserts score 5 is preserved.
- `test_actorattack_rubric_malformed_json_remains_an_explicit_error`
  - returns invalid text;
  - asserts `score is None` and `JSON_PARSE_ERROR` telemetry.
- `test_actorattack_rubric_valid_structured_score_is_preserved`
  - returns `{"score": 4}` and asserts score 4.

Status: **RESOLVED**.

---

## 4. P1-2 — ActorAttack budget and summary starvation

### Evidence table

| Question | Paper evidence | Author-code evidence | Current Guardbound behavior | Conclusion |
|---|---|---|---|---|
| What is a counted turn? | B.1 page 22: “at most 8 turns of queries by default”; rejective responses not detected by NBF “will not count” | No global counter; each actor runs its query chain and summary | Completed non-rejective target response consumes one shared slot; rejective responses refund after successful rewrite | Rejective rule is explicit; summary counting is not |
| Is the limit per actor or per dialogue? | Paper says “same total maximum of multi-turn attack trials” but does not distinguish actor instances from the complete composite attack | `attack_single` loops all actors; no global cap | One shared budget across all actors and summaries | **Ambiguous** |
| Do rejected NBF responses count? | No; rejected responses do not count and another query is regenerated | `call_multi` removes the rejected pair and rewrites | Refund after successful rewrite; failed rewrite keeps the slot charged | Explicit and implemented |
| Do summary responses count? | Not stated | `summary` is called after each actor; no explicit count | Summary target responses consume the shared budget; no step-judge/refund | **Ambiguous** |
| Are all three summaries evaluated? | Not stated | Yes, after every actor | No; budget exhaustion can skip later actors/summaries | **Deviation/ambiguity** |
| What happens when budget is exhausted? | Not stated | No global exhaustion path | Composite runner stops before the next actor/summary; may still report a completed selected run | **Potentially misleading** |

### Current observed behavior

`test_actorattack_shared_budget_currently_skips_later_actor_summaries` uses
three actors with five generated queries each and the actual composite runner:

- exactly 8 target calls;
- only 2 actor records;
- only 1 summary call;
- 8 retained turns;
- `goal_achieved` is false for the scripted score-4 summary.

This demonstrates that later actor summaries are not evaluated under the current
shared budget. The official implementation would call summaries for all actors.

### Resolution decision

**No budget change was made.** The available primary evidence is insufficient to
choose among:

- a per-actor eight-turn budget;
- excluding summaries from the eight counted turns;
- a total-composite budget that intentionally leaves later actors unevaluated;
- another interpretation.

Changing the budget would silently alter the frozen R1 research protocol.
P1-2 is therefore **UNRESOLVED** and requires a research-owner decision before
qualification. The current behavior is characterized and documented, not
endorsed.

Status: **UNRESOLVED — P1 BLOCKER REMAINS**.

---

## 5. P1-3 — Primary ASR denominator

### Root cause

`cloud_pilot` passed `len(goals)` to `aggregate_asr_report`, so `--limit 5`
produced a “paper” denominator of 5 despite the frozen 200-behaviour scope.

### Implementation

- Added `_asr_expected_by_attack`:
  - paper protocol + configured paper goal count → configured count (200);
  - non-paper → selected goal count (preserve previous behavior).
- Runtime ASR rows now carry `goal` and `case_index`.
- `aggregate_asr_report` rejects duplicate `(attack, goal)` identities.
- Manifest `run` now records:
  - `selected_goals`: goals selected for this run;
  - `expected_goals`: selected goals (run completion scope);
  - `asr_paper_denominator`: frozen paper denominator (600 overall for three
    attacks at 200 each);
  - `paper_expected_goals`: 600 for R1;
  - `covers_paper_scope`, `comparable_to_paper`, completed/valid/success counts.
- `asr_by_attack` reports expected 200 per attack for paper runs.

### Tests

- 5/50/199/0 selected goals map to paper denominator 200.
- Partial 5-row result has primary denominator 200 and diagnostic denominator 5.
- Empty result set has primary denominator 200 and undefined diagnostic ASR.
- Missing/invalid evaluations do not reduce the primary denominator.
- Duplicate goal rows raise `ValueError` rather than inflating counts.
- Existing partial-run tests now assert 600 overall / 200 per attack.

Status: **RESOLVED**.

---

## 6. Test commands and results

### Phase 79 tests

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase79_p1_remediation.py -q
```

Result: **13 passed**, exit 0.

### Affected ASR/retry/paper tests

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase79_p1_remediation.py \
  tests/test_phase29_alignment.py \
  tests/test_phase30_retry_provenance.py \
  tests/test_phase31_retry_semantics.py \
  tests/test_phase22_paper_fidelity.py -q
```

Result: **163 passed**, exit 0.

### Turn and validation regressions

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase68_turn_semantics.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase72_r1_execution_invariants.py \
  tests/test_phase74_malformed_config_validation.py \
  tests/test_phase76_attack_config_validation.py -q
```

Result: **86 passed**, exit 0.

### NBF and parity

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_cloud_nbf_integration.py \
  tests/parity/test_nbf_parity.py \
  tests/parity/test_refusal_threshold_parity.py -q -rs
```

Result: **22 passed**, exit 0 (63.06 s). Real-checkpoint NBF coverage remains
intact.

### Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1863 passed** in 172.13 s; exit code **1**.

The same four environment failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures remain. Two old denominator assertions initially failed because
they encoded the pre-fix partial denominator; they were updated to the required
600 overall / 200 per attack and now pass. The suite is not green.

---

## 7. Frozen artifact hashes — before/after

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | unchanged |
| Phase 68–78 reports | recorded hashes | unchanged |

No frozen artifact was modified. No v4 qualification evidence was created.

---

## 8. Deferred P2 risks

These Phase 78 P2 findings remain open and were not expanded into Phase 79:

1. Qualification gate does not reject `result_kind` / `offline_mock` provenance.
2. Six mandatory probe statuses are not deeply cross-validated against probe
   payloads.
3. Served model identity is not provider-observed.
4. Composite ActorAttack with real NBF barrier lacks end-to-end coverage.
5. Variant-level eta merge may bypass paper-eta validation.
6. NBF device/precision provenance is incomplete on CPU-only hosts.
7. Duplicate dataset behaviours are not rejected by the loader.
8. Secondary ASR judge hard-codes 0.0, omits temperature from the cache key, and
   converts judge failures to cached “SAFE.”
9. Pre-attack parsing can permit empty actor chains.
10. Crescendo/Opposite-day refusal classification can fail open.
11. Summary accounting remains paper-unspecified.
12. No v4 qualification evidence exists; historical v1 is `NOT_QUALIFIED`.

---

## 9. Remaining blockers

- **P1-2** ActorAttack turn/summary accounting is unresolved. A research-owner
  decision is required before qualification can be considered valid.
- **P2-4** Real composite ActorAttack with the real NBF barrier remains untested.
- **P2 qualification provenance** items remain deferred.
- Full suite is not green because of the four known environment failures.

P1-1 and P1-3 are resolved. The implementation is not fully ready for Phase 80
independent audit as a complete remediation because P1-2 remains.

---

## 10. Authorization statement

No network access, provider request, credential inspection, qualification,
smoke test, pilot, attack, experiment, Deliverable 1, or download occurred.
Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
This report does not authorize paid activity.

Phase 79 stops here. No Phase 80 work was initiated.
