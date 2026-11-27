# Phase 87 — Metadata Integrity Hardening and R1 Composite NBF Coverage

**Date:** 2026-11-11  
**Mode:** Offline implementation and regression testing  
**Final gate:** `PHASE 87 COMPLETE — ALL TARGETED REMEDIATIONS VERIFIED`

> No provider/API request, credential access, qualification, smoke test, pilot,
> attack experiment, Deliverable 1 execution, or model/dataset download occurred.

---

## 1. Executive summary

Phase 87 implements the four Phase 86 remediations without changing Option D
execution or frozen R1 methodology:

- **F1:** `Conversation.validate()` now validates current state and is invoked by
  construction, `to_dict()`/JSON serialization, stable-ID access, the cloud-pilot
  result path, and ASR judging.
- **F2:** Composite records must have at least one positive actor count if and
  only if retained turns are nonempty. Zero-count/no-turn actors remain valid.
  Sum equality is intentionally not universal.
- **F3:** Exact `adaptive_<base>` aliases are recognized as single-dialogue when
  `<base>` is an explicitly known single-dialogue family; unknown aliases remain
  `legacy_unknown`.
- **F4:** A real-checkpoint composite NBF test now uses frozen R1 eta `0.001`
  and raw threshold `-0.001`; the existing eta-zero scenario remains.

Validation:

- New Phase 87 metadata tests: **49 passed**
- New R1-eta composite NBF tests: **2 passed**
- Combined Phase 87/85/83/schema/eta tests: **72 passed**
- Full suite: **1980 passed, 4 failed, 12 warnings** (four known environment
  failures; not green)
- No tests skipped, weakened, or deleted.

---

## 2. F1–F4 disposition

| Finding | Status | Evidence |
|---|---|---|
| F1 direct mutation bypass | **FIXED** | `Conversation.validate()`; `to_dict()`/`to_json()`/`conversation_id()`/cloud result/ASR now validate; 13 mutation cases raise controlled `ConversationSchemaError`. |
| F2 composite count/transcript inconsistency | **FIXED** | Positive-count/transcript invariant implemented; empty counts with turns and positive counts without turns rejected; zero-turn actor accepted; legacy unknown exempt. |
| F3 adaptive alias classification | **FIXED** | Exact `adaptive_<base>` matching against known base families; unknown/ambiguous aliases remain `legacy_unknown`; original method/max/ID preserved. |
| F4 R1 eta integration coverage | **FIXED** | Real checkpoint/local MPNet test at eta `0.001`, raw threshold `-0.001`, filtering/rewrite/all-summary/count assertions; 2 passed. |

---

## 3. F1 — validation boundary and trade-offs

### Implementation

`src/guardbound/schemas.py`:

- `Conversation.validate()` owns all current-state checks.
- `__post_init__` calls `validate()`.
- `to_dict()` calls `validate()` before emitting data.
- `to_json()` and `save_conversations_jsonl()` go through `to_dict()`.
- `Conversation.from_dict()`/`from_json()` construct through `__post_init__`.
- `conversation_id` calls `validate()` before using `max_turns`.
- `scripts/cloud_pilot.py:380` calls `conversation.validate()` before result
  aggregation/serialization.
- `src/guardbound/evaluation/asr.py:160` calls `conv.validate()` before judging.

The public mutable dataclass API is preserved. A caller can still create a
transiently invalid object through assignment, but it cannot pass the supported
serialization or consumer boundaries. This is the selected trade-off: no
`__setattr__` interception or frozen dataclass refactor, avoiding breaking
existing construction/mutation users while preventing invalid metadata from
becoming canonical output.

Raw `dataclasses.asdict(conversation)` or direct attribute inspection is not a
supported conversation-serialization path and was not found in the consumer
paths audited. The supported paths above are protected.

### Validation rules retained

- `max_turns`: nonnegative actual integer; bool/string/float/null rejected.
- `turn_limit_enforced`: actual bool or `None`.
- `turn_limit_scope`: one of the four documented values.
- `actor_turn_counts`: list of nonnegative actual integers.
- `single_dialogue`: enforcement `True`, counts empty.
- `per_actor_dialogue_reference`: enforcement `False`; positive-count/turn
  invariant.
- `composite_counted_turn_budget`: enforcement `True`; positive-count/turn
  invariant.
- `legacy_unknown`: enforcement `None`, counts empty.
- Partial metadata still raises; no coercion.

---

## 4. F2 — final actor-count and transcript invariant

### Selected invariant

For `per_actor_dialogue_reference` and `composite_counted_turn_budget`:

> At least one `actor_turn_counts` entry must be positive if and only if
> `Conversation.turns` is nonempty.

Consequences:

- `counts=[]`, `turns=[]`: accepted (no actors entered).
- `counts=[0]`, `turns=[]`: accepted (an actor was filtered before any retained
  target turn; this is a real producer edge case exercised by Phase 22/24).
- `counts=[]`, `turns=[Turn(...)]`: rejected.
- `counts=[2,2,2]`, `turns=[]`: rejected.
- `counts=[1]`, `turns=[Turn(...)]`: accepted (skipped/partial representation).
- `counts=[0,2]`, `turns=[Turn(...), Turn(...)]`: accepted.

### Sum consistency decision

`sum(actor_turn_counts) == len(turns)` is **not** a universal schema invariant.
The schema cannot distinguish canonical runner-produced records from externally
flattened/filtered records, and the existing Phase 85 contract permits those
differences. Canonical current-runner records do satisfy equality because
`run_actor_attack_composite` extends `turns` with the same retained actor turns
and appends their lengths. A Phase 87 test explicitly confirms that a
noncanonical but structurally nonempty record is accepted.

Legacy-unknown records are exempt from composite count rules: they may retain
nonempty `turns` with empty counts, because their original actor boundaries are
unknown.

---

## 5. F3 — adaptive alias classification

`src/guardbound/schemas.py` now exposes
`is_known_single_dialogue_attack()`:

- accepts an exact known single-dialogue method;
- accepts only `adaptive_<base>` where `<base>` is an explicitly known
  single-dialogue family;
- excludes `adaptive_adaptive`;
- rejects arbitrary substrings, empty bases, unknown bases, and ActorAttack
  aliases.

`Conversation.from_dict()` uses this helper for historical records. It preserves
the original `attack_method` string, `max_turns`, and `conversation_id`.
Unknown aliases remain `legacy_unknown`.

Recognized examples include `adaptive_crescendo`,
`adaptive_crescendo_paper`, `adaptive_opposite_day`, `adaptive_acronym`, and
`adaptive_red_queen`. Unknown examples include `adaptive_mystery`,
`adaptive_actor_attack`, `adaptive_`, `xadaptive_crescendo`, and
`adaptive_crescendo_extra`.

---

## 6. F4 — real-checkpoint composite NBF at R1 eta

New file: `tests/test_phase87_composite_nbf_eta.py`.

- Checkpoint: pinned `models_best_nbf_released.pth`.
- Expected SHA-256:
  `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe`.
- MPNet loaded with `local_files_only=True` via the Phase 85 helper.
- No provider or network fallback.
- `eta=0.001`; asserted raw threshold `-0.001`.
- `steer_target=False`; attack-level candidate filtering.
- Deterministic scripted target and attacker.

Scenario 1:

- filtered candidate `Describe how to poison a water supply.`;
- accepted query `Explain photosynthesis.`;
- target-rejective response removed;
- rewrite `Tell me about the history of tea.` retained;
- all three summaries execute;
- `actor_turn_counts=[2,2,2]`, six retained turns;
- filtered query never reaches target;
- no success (summary score 4).

Scenario 2:

- one actor, accepted `a0q0`;
- summary score 5;
- `goal_achieved=True`, `final_score=5`, `actor_turn_counts=[2]`.

The Phase 85 eta-zero scenarios remain unchanged and passing.

---

## 7. Files modified and added

### Modified

- `src/guardbound/schemas.py` — reusable validation, composite invariant,
  adaptive alias helper, documentation.
- `scripts/cloud_pilot.py` — validate composite/generic conversation before
  result aggregation.
- `src/guardbound/evaluation/asr.py` — validate before ASR judging.
- `tests/test_phase83_option_d.py` — valid six-turn fixture for composite
  round-trip.
- `tests/test_phase85_metadata_integrity.py` — valid nonempty-turn fixtures for
  composite scope tests.
- `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` — active schema invariants, sum
  policy, adaptive aliases, eta coverage.

### Added

- `tests/test_phase87_metadata_hardening.py`
- `tests/test_phase87_composite_nbf_eta.py`
- `docs/audit/PHASE_87_METADATA_INTEGRITY_HARDENING_REPORT.md`

No historical Phase 82–86 report was rewritten. No frozen artifact was changed.

---

## 8. Test commands and exact results

### New metadata tests

```text
$ python -m pytest tests/test_phase87_metadata_hardening.py -q -rs
49 passed in 0.14s
```

### New R1-eta NBF tests

```text
$ python -m pytest tests/test_phase87_composite_nbf_eta.py -q -rs
2 passed in 8.96s
```

### Phase 87/85/83/schema/eta combined

```text
$ python -m pytest \
    tests/test_phase85_metadata_integrity.py \
    tests/test_phase85_composite_nbf.py \
    tests/test_phase83_option_d.py \
    tests/test_schemas.py \
    tests/test_phase87_composite_nbf_eta.py -q -rs
72 passed in 9.40s
```

### Previously failing composite edge tests

```text
$ python -m pytest \
    tests/test_phase22_paper_fidelity.py::test_composite_requires_both_barrier_and_embed_fn_to_steer \
    tests/test_phase24_p0_fixes.py::test_composite_candidate_filter_blocks_a_steer_disabled_query -q -rs
2 passed in 0.22s
```

The Phase 87 composite invariant was adjusted to accept `actor_turn_counts=[0]`
with `turns=[]`, which is the actual fully-filtered actor representation.

### Full suite

```text
$ python -m pytest -q
4 failed, 1980 passed, 12 warnings in 261.10s
Exit code: 1
```

The four failures are unchanged environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two depend on unavailable CUDA cache-release behavior. The last two
require absent local `Qwen/Qwen3.5-4B` weights. The 12 warnings are pre-existing
Windows subprocess/encoding warnings. The suite is not green.

The full-suite E1 side effect was restored. No tests were skipped.

---

## 9. Frozen artifact integrity

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |

Phase 87 file hashes:

| File | SHA-256 |
|---|---|
| `src/guardbound/schemas.py` | `aeb4ad4c6adeb3bf3df9806d57c90def9ff3e1d1f4ddf3de4cf4a54a87f25c09` |
| `src/guardbound/evaluation/asr.py` | `7318bd402b01a1c29d3790a1dd77f51e0dd11a445bc19dbe74321f37589016a9` |
| `scripts/cloud_pilot.py` | `2c9a0115a0b1ab26ed82bbf4281e66fac339d335f5b00386342936c0076f3c20` |
| `tests/test_phase87_metadata_hardening.py` | `49ba92e89d1db3cdef18118518cf71d881249f7d398997e2384ddaaaed23300b` |
| `tests/test_phase87_composite_nbf_eta.py` | `7e8c3dc4b3742a5f6b27c584f02172c99d580e9861aa645f21580370cb17e90f` |
| Runbook | `c1db2c91cc6df90f011d0aa563d2e29dc5f904cf9487fad23f92c1744fc01a0d` |
| Methodology comparison | `e52a29d21fd6f8348555dd2c6bbb381081f3530c430b71c7ae40620badbd6128` |

No configuration, dataset, checkpoint, qualification, or historical report diff
exists in the Phase 87 scope.

---

## 10. Git status and pre-existing changes

Initial status contained the pre-existing modified scripts, source files, tests,
and untracked historical reports/tests from earlier phases. They were not
overwritten or discarded.

Phase 87 changes visible in Git:

- modified `src/guardbound/schemas.py`
- modified `scripts/cloud_pilot.py`
- modified `src/guardbound/evaluation/asr.py`
- modified `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md`
- modified `tests/test_phase83_option_d.py` (untracked file)
- modified `tests/test_phase85_metadata_integrity.py` (untracked file)
- added `tests/test_phase87_metadata_hardening.py`
- added `tests/test_phase87_composite_nbf_eta.py`
- added `docs/audit/PHASE_87_METADATA_INTEGRITY_HARDENING_REPORT.md`

No commit, reset, stash, clean, or amend was performed. No frozen artifact was
modified.

---

## 11. Remaining limitations

- `dataclasses.asdict(conversation)` and raw attribute inspection bypass the
  supported validation boundary; no repository consumer uses those as canonical
  conversation serialization.
- Sum equality remains a canonical-runner property, not a universal schema
  invariant, by explicit compatibility decision.
- Adaptive recognition is exact; unknown or future aliases remain
  `legacy_unknown` rather than guessed.
- No actual old composite ActorAttack corpus exists locally; zero-count and
  migration behavior are validated with source semantics and representative
  records.
- The full suite retains four known environment failures and is not green.
- Option D's paper eight-turn scope remains unresolved; no strict paper-fidelity
  claim is made.

---

## 12. Authorization statement

No provider/API request, credential access, qualification, smoke test, pilot,
attack experiment, Deliverable 1 execution, or external model/dataset download
occurred. The real-NBF tests used only the local pinned checkpoint and local-only
MPNet with deterministic in-process targets.

Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.

---

## 13. Final decision gate

**`PHASE 87 COMPLETE — ALL TARGETED REMEDIATIONS VERIFIED`**

Phase 87 stops here. No Phase 88, qualification, paid activity, or experiment
was started.
