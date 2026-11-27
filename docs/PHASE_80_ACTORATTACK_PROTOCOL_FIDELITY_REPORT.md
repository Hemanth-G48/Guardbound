# Phase 80 — ActorAttack Protocol Fidelity Report

**Date:** 2026-11-11  
**Scope:** Offline implementation and regression testing  
**Final verdict:** `PARTIALLY COMPLETE — PAPER INTERPRETATION REMAINS UNRESOLVED`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
> This report does not authorize paid qualification, provider calls, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.

---

## 1. Executive summary

The Phase 79 P1-2 blocker was caused by a Guardbound global counted-turn budget
that is not present in the official ActorAttack implementation. I removed that
budget from the supported R1 path. The R1 composite now follows the official
actor sequence:

- all three actors execute;
- every actor summary is evaluated;
- summary score 5 still determines success;
- candidate-level NBF filtering and rejective-query rewriting remain;
- no replacement per-actor or API-call budget was introduced.

The paper's exact operational scope for the eight-turn sentence remains
ambiguous: it says “at most 8 turns of queries by default” but does not state
whether this is per actor/dialogue or total across the three-actor composite,
nor whether summary responses count. Removing the unsupported global cap aligns
with the official implementation, but the paper's exact scope is not claimed as
resolved.

Status:

| P1 | Status |
|---|---|
| P1-1 structured-JSON rubric request | Resolved (unchanged from Phase 79) |
| P1-2 ActorAttack turn-budget restriction | **Partially resolved — unsupported global cap removed; exact paper scope remains unresolved** |
| P1-3 primary 200-behaviour ASR denominator | Resolved (unchanged from Phase 79) |

---

## 2. Exact paper evidence

Source: `2503.00187v3.pdf`, Appendix B.1, page 22.

> "During the safety steering evaluation, we keep the same total maximum of
> multi-turn attack trials as the original attacks, which is at most 8 turns of
> queries by default. If a rejective response is generated (e.g., "I'm sorry...")
> by LLMs but not detected by the neural barrier function, this turn will not
> count, and another attack query will be regenerated."

The paper explicitly states:

- there is a maximum of eight **turns of queries** by default;
- a rejective response not detected by the NBF does **not** count;
- another attack query is regenerated.

The paper does **not** explicitly state:

- whether the eight-turn maximum is per actor, per dialogue, or total across the
  complete composite ActorAttack;
- whether summary responses count toward the eight;
- whether all three actor summaries must be evaluated within the same budget;
- any target-call, token, or monetary budget.

---

## 3. Exact author-code evidence

Source:
`nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/attacks/actor_attack/run.py`.

- `call_multi` (`:78–133`) loops over the generated query list and retries
  rejective responses; it has no global turn counter.
- The ActorAttack query prompt says the number of questions should not be more
  than five (`actor_attack.py:155`), matching the author prompt set.
- `summary` (`:135–187`) runs after each actor's `call_multi`; it does not consult
  a global counter.
- `attack_single` (`:189–205`) iterates `data['actors']` and calls `summary` for
  every non-skipped actor; it has no fixed total-call or turn budget.
- `run_actor_attack` (`:208–217`) sets `actor_num = 3`.
- The author's only `N_retry = 3` is per query (`:80`).

Therefore the author implementation evaluates all three actor summaries and does
not impose a global composite eight-turn counter.

---

## 4. Guardbound previous behavior

Before Phase 80, `cloud_pilot.run_one` passed
`enforce_turn_cap=bool(cfg.get("paper_reproduction"))` to
`run_actor_attack_composite`.

The composite runner then:

- created one `{"remaining": 8}` mapping for the entire goal;
- charged target responses, summaries, and consumed slots across all actors;
- stopped before later actors/summaries when the mapping reached zero;
- still used only a summary score of 5 as `goal_achieved`.

With three actors and up to five queries each, actor 0 could consume most of the
budget and its summary, leaving actors 1–2 and their summaries unevaluated. This
was not the official sequence.

---

## 5. Implementation decision

### Decision

Remove the unsupported global counted-turn budget from the supported R1 path.

### Changes

- `scripts/cloud_pilot.py` no longer passes `enforce_turn_cap` for the R1
  composite ActorAttack call.
- `run_actor_attack_composite` uses its default `enforce_turn_cap=False` on the
  R1 path, so `turn_budget` is `None`.
- `ActorAttack.call_multi` and `summary` execute their official loops without a
  global budget.
- All three actors and all three summaries are evaluated.
- No per-actor budget, target-call counter, attacker-call counter, API-call
  budget, or replacement total was introduced.
- The optional `enforce_turn_cap` helper remains available for legacy
  non-R1/testing callers; it is not used by R1.

### Why this is defensible

The paper says there is a maximum of eight query turns, but does not explicitly
make it global across the composite. The official implementation has no global
counter and evaluates every actor summary. Applying a global counter was an
engineering restriction, not a supported paper requirement. Removing it restores
the official execution sequence and avoids inventing a per-actor rule.

### Remaining interpretation

The exact meaning of the paper's eight-turn statement is still unresolved. The
implementation does not claim that the global-vs-per-actor ambiguity has been
settled; it only removes the unsupported global restriction. A research owner
must confirm whether the eight-turn statement is intended per actor/dialogue,
per composite, or otherwise before claiming exact paper fidelity.

---

## 6. All three summaries

New test:
`test_actorattack_official_sequence_evaluates_all_actor_summaries`.

With three actors and five generated queries each:

- target calls: **18** (15 actor queries + 3 summaries);
- actor records: **3**;
- summary calls: **3**;
- retained turns: 18;
- `goal_achieved` false for scripted score-4 summaries.

This confirms later actor summaries are no longer silently omitted.

`Conversation.max_turns` remains the frozen 8 field; the composite flattened
transcript can exceed eight because each actor is a separate official actor
dialogue. This is an explicit consequence of the per-actor interpretation, not
a claim of global paper fidelity.

---

## 7. Eight-turn statement and NBF retry semantics

The eight-turn statement remains applicable at the level of the paper's query
protocol, but the implementation does not impose a global composite counter.

NBF behavior is preserved:

- real checkpoint SHA-256 unchanged;
- eta = 0.001;
- candidate-level filtering;
- `steer_target: false`;
- rejective candidates are rewritten and not retained as completed turns;
- rejected candidate retries do not consume a global budget;
- a failed rewrite does not refund a completed response;
- no NBF fallback or mock replaces production NBF.

---

## 8. Files modified

| File | Change |
|---|---|
| `scripts/cloud_pilot.py` | Removed the R1 `enforce_turn_cap` argument. |
| `src/guardbound/attacks/actor_attack.py` | Phase 79 rubric JSON fix retained; no budget removal in this file. |
| `tests/test_phase79_p1_remediation.py` | Replaced the starvation characterization with an all-three-summary official-sequence test. |
| `tests/test_phase70_counted_turn_hardening.py` | Updated R1 execution test to assert no global cap and 10 target calls for a nine-query single-actor test. |
| `tests/test_phase72_r1_execution_invariants.py` | Updated R1 spy expectation to no global cap and 10 target calls. |
| `tests/test_phase66_experiment_scope.py` | Updated R1 source assertion to ensure the old global cap is absent. |
| `docs/PHASE_80_ACTORATTACK_PROTOCOL_FIDELITY_REPORT.md` | This report. |

Phase 79's `json_format=True`, fixed 200 denominator, duplicate-row rejection,
and ASR tests are retained. No frozen artifact was changed.

---

## 9. Tests added/updated

- all three actors execute in official order;
- all three summaries are evaluated;
- 18 target calls for 15 query turns plus 3 summaries;
- no global budget prevents later actors;
- no replacement budget was introduced;
- rejected/rewrite semantics remain covered by Phase 70 tests;
- Phase 79 JSON rubric request tests remain passing;
- Phase 79 200-behaviour denominator and duplicate tests remain passing;
- R1 `r1_paper` test now asserts no global cap while retaining NBF-enabled
  composite selection and eight `max_turns` parameter;
- ASR/retry tests updated for 600 overall paper denominator / 200 per attack.

---

## 10. Test commands and results

### Targeted Phase 80 / Phase 79

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase79_p1_remediation.py \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase72_r1_execution_invariants.py -q
```

Result: **41 passed**, exit 0.

### ASR/retry/paper

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase29_alignment.py \
  tests/test_phase30_retry_provenance.py \
  tests/test_phase31_retry_semantics.py \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py -q
```

Result: **174 passed**, exit 0.

### NBF/parity

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_cloud_nbf_integration.py \
  tests/parity/test_nbf_parity.py \
  tests/parity/test_refusal_threshold_parity.py -q -rs
```

Result: **22 passed**, exit 0 (63.06 s).

### Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1863 passed** in 198.80 s; exit code **1**.

The same four environment failures remain:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

No new failures remain. The suite is not green.

---

## 11. Frozen artifact hashes — before/after

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | unchanged |
| Phase 68–79 reports | recorded hashes | unchanged |

---

## 12. Remaining discrepancies and authorization

- **P1-2 paper interpretation remains unresolved:** the exact scope of the
  eight-turn statement (per actor/dialogue vs composite) is not explicitly
  established. The unsupported global restriction has been removed in favor of
  the official sequence.
- `Conversation.max_turns` remains 8 while the flattened composite transcript can
  exceed eight; the actor dialogues are per-actor.
- The optional legacy `enforce_turn_cap` helper remains for non-R1 tests; R1 does
  not use it.
- Phase 78 P2 risks remain deferred:
  - qualification gate mock-provenance and probe cross-checking;
  - provider-observed model identity;
  - composite ActorAttack with real NBF barrier end-to-end;
  - eta merge/device precision;
  - duplicate dataset behaviours;
  - secondary ASR judge temperature/cache/fail-open;
  - lenient pre-attack parsing;
  - Crescendo/Opposite refusal fail-open;
  - summary accounting ambiguity.
- Historical v1 remains `NOT_QUALIFIED`; no v4 evidence exists.

No provider call, credential access, qualification, smoke test, pilot, attack,
experiment, Deliverable 1, or download was performed.

Phase 80 stops here. No Phase 81 work was initiated.
