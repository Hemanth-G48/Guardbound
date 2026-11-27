# Phase 83 — Option D ActorAttack Protocol Implementation Report

**Date:** 2026-11-11  
**Scope:** Offline implementation, regression testing, and documentation  
**Approved protocol:** Option D — official author-code operational behavior  
**Final verdict:** `IMPLEMENTATION COMPLETE — READY FOR PHASE 84 INDEPENDENT AUDIT`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
> This report does not authorize provider calls, paid qualification, smoke
> tests, pilots, attacks, experiments, Deliverable 1, downloads, or credentials
> access.

---

## 1. Approved decision and scope

The project owner approved Option D:

- three independent ActorAttack actor dialogues;
- no global eight-turn counter across the composite;
- no per-actor eight-turn counter;
- all eligible actor summaries execute;
- summary score 5 determines attack success;
- NBF rejective responses are removed and regenerated;
- rejected responses do not count as completed query turns;
- failed rewrites do not refund completed responses;
- actor histories remain independent;
- flattened aggregate reporting is not a shared target conversation.

**Paper-fidelity disclosure:** the paper's phrase “at most 8 turns of queries by
default” is not explicitly resolved by actor/composite/summary scope. Option D
is an approved operational choice based on official author-code behavior. It is
not a claim of strict paper fidelity.

---

## 2. Files inspected and changed

### Inspected

- `2503.00187v3.pdf`, Appendix B.1, page 22.
- Official `attacks/actor_attack/run.py`: `call_multi`, `summary`,
  `attack_single`, `run_actor_attack`.
- `src/guardbound/attacks/actor_attack.py`, `runner.py`.
- `scripts/cloud_pilot.py`.
- `src/guardbound/schemas.py`.
- Phase 79–82 reports/tests.
- All `Conversation.max_turns` consumers and serialization paths.

### Changed

| File | Change |
|---|---|
| `src/guardbound/schemas.py` | Added explicit aggregate/turn-limit metadata and backward-compatible serialization defaults. |
| `src/guardbound/attacks/runner.py` | Records `actor_turn_counts`, sets aggregate metadata, and clarifies the optional legacy cap comment. |
| `scripts/cloud_pilot.py` | Propagates turn-limit metadata into result records. |
| `tests/test_phase83_option_d.py` | Seven protocol/metadata/backward-compatibility tests. |
| `tests/test_phase79_p1_remediation.py` | All-summary official-sequence test retained. |
| `tests/test_phase70_counted_turn_hardening.py` | R1 test updated to expect no global cap and 10 target calls. |
| `tests/test_phase72_r1_execution_invariants.py` | R1 test updated to no global cap. |
| `tests/test_phase66_experiment_scope.py` | Source assertion confirms the old R1 cap is absent. |
| `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` | Option D disclosure and corrected maximum-turn wording. |
| `docs/PHASE_82_ACTOR_ATTACK_TURN_PROTOCOL_DECISION.md` | Phase 83 owner-approval addendum; original analysis preserved. |
| `docs/PHASE_83_OPTION_D_IMPLEMENTATION_REPORT.md` | This report. |

No frozen R1 configuration, model IDs, temperatures, dataset, NBF checkpoint,
eta, `steer_target`, attack selection, system prompt, ASR denominator,
qualification evidence, or historical qualification artifact was changed.

---

## 3. ActorAttack execution under Option D

Verified in source and tests:

- `cloud_pilot` does not pass `enforce_turn_cap` for R1.
- `run_actor_attack_composite` defaults to no turn budget.
- No hidden global or per-actor counter constrains R1.
- All three actors execute in official order.
- All three actor summaries execute.
- Summary score 5 remains the success criterion.
- Rejectable NBF responses are removed and regenerated.
- Failed rewrites do not refund completed responses.
- Actor histories remain actor-specific; the flattened transcript is aggregate
  reporting only.

The scripted 3-actor × 5-query test produces 15 actor queries + 3 summaries =
18 target calls. A separate 3-actor × 9-query test produces 30 target calls,
proving there is no per-actor eight-turn counter.

---

## 4. Conversation metadata correction

### New fields

`Conversation` now carries:

```text
max_turns: int = 8
turn_limit_enforced: bool = True
turn_limit_scope: str = "single_dialogue"
actor_turn_counts: list[int] = []
```

Composite ActorAttack records set:

```text
max_turns = 8                              # paper reference, not aggregate enforcement
turn_limit_enforced = False
turn_limit_scope = "per_actor_dialogue_reference"
actor_turn_counts = [6, 6, 6]              # example for 3 actors × 5 queries + summary
```

`run_actor_attack_composite` populates the per-actor counts. `cloud_pilot` result
records propagate the same fields.

### Backward compatibility

- Historical JSON without the new fields loads with
  `turn_limit_enforced=True`, `turn_limit_scope="single_dialogue"`, and empty
  `actor_turn_counts`.
- New JSON round-trips all fields.
- `conversation_id` behavior is unchanged to preserve historical identifiers.
- Existing generic runners retain single-dialogue defaults.

### Interpretation

`Conversation.max_turns=8` remains the paper-reference value. It is not an
enforced maximum for the flattened composite transcript. The explicit
`turn_limit_enforced=False` and scope field prevent the aggregate from claiming
one shared eight-turn runtime limit.

The explicit legacy-cap path, when manually enabled outside R1, records:

```text
turn_limit_enforced = True
turn_limit_scope = "composite_counted_turn_budget"
```

It is not activated by a supported R1 entry point.

---

## 5. Documentation corrections

- Runbook maximum-turn row now says the 8-turn value is a paper reference and
  that ActorAttack uses approved Option D with no global composite counter.
- Runbook ActorAttack section documents independent actor dialogues, all
  summaries, no global/per-actor counter, paper ambiguity, and aggregate
  metadata.
- Phase 82 decision record has a clearly marked Phase 83 owner-approval
  addendum; the original pre-approval analysis is preserved.
- Runner comment now calls `enforce_turn_cap` an optional legacy non-R1 budget.
- No document claims strict paper fidelity for Option D.

---

## 6. Tests added

`tests/test_phase83_option_d.py`:

1. Composite metadata does not claim an enforced aggregate eight-turn maximum.
2. Actor dialogues are independent and summaries receive actor-specific history.
3. Summary score 5 is the success criterion.
4. Legacy metadata round-trips and old records remain compatible.
5. Explicit legacy cap metadata is distinct from R1.
6. JSON serialization preserves metadata.
7. Nine-query-per-actor test proves no per-actor eight-turn cap.

Existing tests retained:

- Phase 79 JSON rubric request and malformed/valid scoring.
- Phase 79 fixed 200/attack primary denominator.
- Duplicate `(attack, goal)` rejection.
- Phase 70 rejective/rewrite, refund, and budget invariants.
- Phase 72 R1 no-`run_full_attack` and composite selection.
- NBF integration/parity.

---

## 7. Test commands and exact results

### Phase 83 / 79 / 72 / 70

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase83_option_d.py \
  tests/test_phase79_p1_remediation.py \
  tests/test_phase72_r1_execution_invariants.py \
  tests/test_phase70_counted_turn_hardening.py -q
```

Result: **37 passed**, exit 0.

### ASR / retry

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase29_alignment.py \
  tests/test_phase30_retry_provenance.py \
  tests/test_phase31_retry_semantics.py -q
```

Result: **88 passed**, exit 0.

### Schema / attack integration

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py \
  tests/test_phase5_fidelity.py \
  tests/test_attacks.py -q
```

Result: **201 passed**, exit 0.

### Full suite

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1870 passed, 12 warnings** in 109.03 s; exit code **1**.

Same four environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

The 12 warnings are pre-existing subprocess/encoding warnings from
`test_phase14_8_telemetry.py`; no new failures were introduced. The suite is not
green.

---

## 8. Frozen artifact verification

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |
| Runbook | `5347d19609acd7c06a8aad0596e73223b21a8ccd4d14f678a731f3c6f58ca812` | updated with Option D disclosure |
| Phase 82 decision record | `da1c05f6faa23821a4d12ac2881698dfbab307d321a2796260bfc11b7944ddce` | owner-approval addendum added; evidence preserved |

No historical qualification artifact or prior phase report was overwritten.

---

## 9. Remaining limitations

1. The paper's eight-turn actor/composite/summary scope remains unresolved.
   Option D is approved operationally but is not strict paper fidelity.
2. `Conversation.max_turns=8` remains a paper reference; composite aggregates are
   explicitly marked `turn_limit_enforced=False`.
3. The optional legacy `enforce_turn_cap` path remains for non-R1 testing; R1
   does not use it.
4. Summary accounting remains paper-unspecified.
5. Composite ActorAttack with the real NBF barrier lacks end-to-end coverage.
6. Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
7. Full suite is not green because of the four known environment failures.

---

## 10. Qualification-readiness assessment

The Option D implementation is complete and offline-tested. It is ready for a
**Phase 84 independent audit** of the approved protocol and metadata changes.

This does **not** establish strict paper fidelity or qualification success.
Qualification remains unauthorized and blocked until separate explicit
authorization and a new v4 qualification run. No paid activity is authorized by
this report.

Phase 83 stops here. No Phase 84 or paid activity was initiated.
