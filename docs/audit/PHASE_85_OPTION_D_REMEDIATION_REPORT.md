# Phase 85 — Option D Metadata Integrity and Composite NBF Remediation Report

**Date:** 2026-11-11  
**Mode:** Offline implementation and regression testing  
**Final decision gate:** `PHASE 85 COMPLETE — READY FOR PHASE 86 INDEPENDENT AUDIT`

> No provider/API request, credential access, paid qualification, smoke test,
> pilot, attack experiment, Deliverable 1 execution, or model/dataset download
> occurred in this phase.

---

## 1. Executive summary

Phase 85 closes the non-blocking findings from the Phase 84 audit without
changing the approved Option D execution behavior.

Implemented:

1. Historical ActorAttack records without turn-limit metadata now load as
   explicit `legacy_unknown`, not as enforced single-dialogue records.
2. Conversation metadata is strictly validated at construction and
   deserialization boundaries with a controlled `ConversationSchemaError`.
3. `actor_turn_counts` now has an exact, documented definition covering
   retained pairs, summaries, NBF-filtered candidates, rejective removal,
   regenerated responses, skipped actors, target exceptions, and the
   difference from API-call counts.
4. The stale maximum-round methodology comparison now describes Option D,
   official-author-code behavior, and the unresolved paper eight-turn scope.
5. A new offline real-checkpoint composite ActorAttack/NBF test verifies
   candidate filtering, rejective removal/rewrite, retained regenerated output,
   all three summaries, independent histories, metadata, and summary-score-5
   success.

Validation:

- New Phase 85 tests: **59 passed**.
- Full offline suite: **1929 passed, 4 known environment failures, 12 warnings**.
- No tests were skipped or weakened.
- Frozen R1 artifacts and historical qualification evidence remain unchanged.

---

## 2. Phase 84 finding-by-finding disposition

| Phase 84 finding | Disposition | Evidence |
|---|---|---|
| P2-1 Historical composite records default to enforced single-dialogue metadata | **FIXED** | Old 18-turn `actor_attack` record now loads as `turn_limit_enforced=None`, `turn_limit_scope="legacy_unknown"`, `actor_turn_counts=[]`. |
| P2-2 Malformed metadata silently accepted/coerced | **FIXED** | Strict type/nonnegativity/scope/cross-field validation in construction and `from_dict`; malformed values raise `ConversationSchemaError`. No `bool("false")` or `int("8")` coercion remains. |
| P2-3 No composite ActorAttack + real NBF barrier test | **FIXED** | `tests/test_phase85_composite_nbf.py`: **2 passed** using the pinned checkpoint, local MPNet, deterministic scripted targets. |
| P3-1 Stale “Exact match / preserved” maximum-round claim | **FIXED** | `docs/audit/PAPER_METHODOLOGY_COMPARISON.md:46` now records approved Option D, author-code behavior, no global cap, and unresolved paper scope. |
| P3-2 `actor_turn_counts` semantics undocumented | **FIXED** | Schema docstring, runbook paragraph, and integration assertions define retained-pair, summary, filter, rewrite, skip, and exception semantics. |
| P3-3 Missing historical-composite and malformed-metadata tests | **FIXED** | New Phase 85 metadata suite covers old single, old composite, unknown family, new Option D, malformed values, contradictions, and round trips. |

No P0/P1 finding was introduced or remains open.

---

## 3. Historical metadata classification and migration policy

### 3.1 Record shapes

| Shape | Classification |
|---|---|
| All three metadata fields present | Validate as an explicit new-format record. |
| Fields absent; `attack_method` is a known single-dialogue family | `turn_limit_enforced=True`, `turn_limit_scope="single_dialogue"`. |
| Fields absent; `attack_method` is `actor_attack`/`actorattack` | `turn_limit_enforced=None`, `turn_limit_scope="legacy_unknown"`. |
| Fields absent; attack family unrecognized | `turn_limit_enforced=None`, `turn_limit_scope="legacy_unknown"`. |
| Only some metadata fields present | Controlled `ConversationSchemaError`; no inference. |

Known single-dialogue names are the repository's existing attack families:
`crescendo`, `crescendo_paper`, `crescendo_paper_simple`, `opposite_day`,
`acronym`, `red_queen`, `redqueen`, and `adaptive`.

### 3.2 Critical migration result

An old ActorAttack record with 18 turns and no new fields now produces:

```text
max_turns=8
turn_limit_enforced=None
turn_limit_scope="legacy_unknown"
actor_turn_counts=[]
```

It does **not** produce `turn_limit_enforced=True` or `single_dialogue`.
This is the explicit Phase 84 P2-1 remediation.

### 3.3 Preservation

- Old records remain readable.
- Existing `max_turns` values are preserved; missing `max_turns` defaults to 8.
- Known single-dialogue values remain `True`/`single_dialogue`.
- `conversation_id` is unchanged because it still hashes only goal, attack
  method, target, and max turns.
- New metadata round-trips through dict/JSON/JSONL.
- Legacy-unknown records round-trip with null enforcement rather than a
  fabricated boolean.

No historical record was rewritten on disk.

---

## 4. Final metadata schema and validation rules

### Field rules

| Field | Rule |
|---|---|
| `max_turns` | Actual integer, not bool; `>= 0`; bool, string, float, null rejected. |
| `turn_limit_enforced` | Actual bool or `None`; strings such as `"false"` and integers `0`/`1` rejected. |
| `turn_limit_scope` | Must be one of `single_dialogue`, `composite_counted_turn_budget`, `per_actor_dialogue_reference`, `legacy_unknown`. |
| `actor_turn_counts` | List of non-negative actual integers; bool, float, string, null entries, negative entries, and non-list values rejected. |

### Cross-field rules

| Scope | Enforcement | Counts |
|---|---|---|
| `single_dialogue` | Must be `True` | Must be empty. |
| `composite_counted_turn_budget` | Must be `True` | May be empty only when no actor was entered (e.g. zero budget). |
| `per_actor_dialogue_reference` | Must be `False` | May be empty only when no actor was entered. |
| `legacy_unknown` | Must be `None` | Must be empty. |

The controlled exception is `guardbound.schemas.ConversationSchemaError`.

`from_dict` does not coerce values. It rejects incomplete metadata rather than
guessing a scope. This closes the Phase 84 coercion finding.

---

## 5. Exact `actor_turn_counts` definition

`actor_turn_counts` is composite-only. Each element is the number of retained
query/response pairs in that actor's transcript, in actor order.

Precisely:

1. Counts describe retained query/response pairs.
2. A retained summary pair is included.
3. NBF-filtered candidates that never receive a target response are excluded.
4. Rejective target pairs removed by a successful rewrite are excluded.
5. Completed regenerated responses are included.
6. An actor skipped as `unknown` contributes its retained pre-skip turns and no
   summary. A target exception aborts the composite run, so no completed
   `Conversation` is returned.
7. Counts are retained-history counts, not target API-call counts. The sum can
   differ from an externally flattened transcript if a caller filters or
   recomputes it; the current runner appends the same retained actor turns, so
   its sum matches `len(turns)`.

Implementation remains the runner's existing retained `actor_turns` length; the
approved Option D execution behavior was not changed.

---

## 6. Documentation changes

### `docs/audit/PAPER_METHODOLOGY_COMPARISON.md`

The maximum-round row now states:

- the paper says at most eight query turns by default;
- the paper does not unambiguously define global/per-actor/summary scope;
- the official author code does not use a global composite counter;
- approved R1 operation is Option D;
- strict paper fidelity on eight-turn scope remains unresolved.

### `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md`

The ActorAttack section now defines `actor_turn_counts` as retained pairs,
including summary, excluding filtered/rejective pairs, and not API calls.
It also states that historical ActorAttack records without metadata load as
`legacy_unknown`.

No unrelated methodology sections were rewritten.

---

## 7. Real NBF composite integration test outcome

New file: `tests/test_phase85_composite_nbf.py`.

### Dependencies and offline safety

- Checkpoint:
  `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/models/models_best_nbf_released.pth`.
- Expected SHA-256:
  `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe`.
- The test asserts the digest before loading.
- MPNet is loaded with
  `SentenceTransformer(..., local_files_only=True)`.
- No Hugging Face or other download is attempted.
- Missing checkpoint or local embedder causes an explicit `pytest.skip`, not a
  pass.

### Scenarios

**Composite filtering/rewrite test**

- Real barrier and real local MPNet.
- `steer_target=False`; attack-level candidate filtering enabled.
- Raw threshold `0.0`.
- Actor 0 query chain contains:
  - a candidate that the real NBF filters;
  - a target-rejective query that is removed and rewritten;
  - an accepted rewrite whose completed response is retained.
- Actors 1 and 2 execute one accepted query each.
- All three summaries execute.
- Summary scores are 4, so the run is not successful.
- Result: `actor_turn_counts=[2, 2, 2]`, six retained turns, three summaries,
  three actor records, no global budget.

**Summary-score-5 test**

- Real barrier and real local MPNet.
- One actor, one accepted query, summary score 5.
- Result: `goal_achieved=True`, `final_score=5`, `actor_turn_counts=[2]`.

### Outcome

```text
$ python -m pytest tests/test_phase85_composite_nbf.py -q -rs
2 passed
```

No skip and no failure. This is a genuine real-checkpoint integration pass, not
a skipped or mocked-only result.

---

## 8. Test commands and complete results

### New Phase 85 tests

```text
$ python -m pytest \
    tests/test_phase85_metadata_integrity.py \
    tests/test_phase85_composite_nbf.py -q -rs
59 passed in 7.93s
```

Collection: 59 tests (57 metadata/serialization/validation + 2 integration).

### Metadata, Phase 83, and ActorAttack regressions

```text
$ python -m pytest \
    tests/test_phase85_metadata_integrity.py \
    tests/test_phase85_composite_nbf.py \
    tests/test_phase83_option_d.py -q -rs
66 passed in 7.90s
```

### Schema, evaluation, data, baseline regressions

```text
$ python -m pytest \
    tests/test_schemas.py \
    tests/test_evaluation.py \
    tests/test_data_pipeline.py \
    tests/test_baselines.py \
    tests/test_evaluation_runner.py \
    tests/test_phase36_implementation.py -q
131 passed in 8.04s
```

### NBF integration and parity

```text
$ python -m pytest \
    tests/test_phase85_composite_nbf.py \
    tests/test_cloud_nbf_integration.py \
    tests/parity/test_nbf_parity.py -q -rs
17 passed in 63.74s
```

### ASR and retry

```text
$ python -m pytest \
    tests/test_phase29_alignment.py \
    tests/test_phase30_retry_provenance.py \
    tests/test_phase31_retry_semantics.py -q
88 passed in 1.31s
```

### Full offline suite

```text
$ python -m pytest -q
4 failed, 1929 passed, 12 warnings in 196.69s
Exit code: 1
```

The four failures are unchanged environment failures:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The last two require the unavailable local `Qwen/Qwen3.5-4B` cache. The first two
remain CUDA-dependent. The 12 warnings are the pre-existing Windows
subprocess/encoding warnings. The suite is not green and is not described as
green.

No test was deleted, weakened, or silently skipped.

---

## 9. Frozen-artifact integrity checks

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | unchanged |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | unchanged |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | unchanged |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | unchanged; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | unchanged |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | unchanged |

Documentation hashes after Phase 85:

| File | SHA-256 |
|---|---|
| `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` | `e27eb7d91c23a78924b871875b679b47f811c6143c6939e29b5059c327f82d33` |
| `docs/audit/PAPER_METHODOLOGY_COMPARISON.md` | `e52a29d21fd6f8348555dd2c6bbb381081f3530c430b71c7ae40620badbd6128` |
| `docs/PHASE_82_ACTOR_ATTACK_TURN_PROTOCOL_DECISION.md` | `da1c05f6faa23821a4d12ac2881698dfbab307d321a2796260bfc11b7944ddce` |
| `docs/PHASE_83_OPTION_D_IMPLEMENTATION_REPORT.md` | `d5fa93914171431c8b8e09e6036bf2fc41e7f1025f2e39a63cfb5111f5734841` |
| `docs/PHASE_84_INDEPENDENT_AUDIT_REPORT.md` | `47b7fe561ea3acda56f38c111bbe97783a2c97c1a6e01fc837437efed692c336` |

The Phase 82, 83, and 84 reports were not modified.

No configuration, dataset, or checkpoint diff exists.

---

## 10. Changed-file inventory

### Modified by Phase 85

- `src/guardbound/schemas.py` — migration policy, schema exception, strict
  validation, count documentation.
- `tests/test_phase83_option_d.py` — old ActorAttack fixture now expects
  `legacy_unknown`; old generic fixture verifies single-dialogue migration.
- `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` — exact actor-count and migration
  note.
- `docs/audit/PAPER_METHODOLOGY_COMPARISON.md` — corrected maximum-round row.

### Added by Phase 85

- `tests/test_phase85_metadata_integrity.py`
- `tests/test_phase85_composite_nbf.py`
- `docs/audit/PHASE_85_OPTION_D_REMEDIATION_REPORT.md`

### Deleted

None.

### Pre-existing working-tree changes

The repository already contained unrelated modified scripts, attack/source
files, tests, and untracked historical reports/tests from prior phases. They were
not modified by Phase 85 and were not cleaned, reset, stashed, or committed.

No configuration, dataset, checkpoint, qualification artifact, or frozen report
was changed.

---

## 11. Remaining limitations and unresolved risks

1. Historical ActorAttack records without metadata cannot be positively
   classified as Option D or as a specific enforcement scope. They remain
   `legacy_unknown` by design. This is safer than fabrication but means they
   cannot be used as evidence of either scope without external provenance.
2. The real-NBF composite test covers a deterministic threshold-0 scenario with
   selected queries, not a broad ASR experiment. It verifies execution and
   filtering semantics, not empirical attack effectiveness.
3. The full suite still has four known environment failures and is not green.
4. The paper's eight-turn actor/composite/summary scope remains unresolved;
   Option D remains an approved operational choice, not strict paper fidelity.
5. Composite scopes permit an empty actor-count list only when no actor was
   entered (e.g. zero legacy budget); this preserves the existing zero-budget
   edge case.
6. `max_turns=0` remains valid for legacy zero-budget tests; negative values are
   rejected.
7. No historical composite `Conversation` JSONL corpus was present in the local
   results; migration tests use representative historical record shapes derived
   from the schema and known attack names. No claim is made that an unseen
   external historical corpus has been exhaustively reclassified.

None of these is a Phase 84 P0/P1 regression.

---

## 12. Authorization statement

No provider/API request, credential access, paid qualification, smoke test,
pilot, attack experiment, Deliverable 1 execution, or external download occurred.

Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
This phase does not authorize qualification or any paid activity.

No source, test, dataset, checkpoint, or frozen artifact was committed, reset,
stashed, cleaned, or amended.

---

## 13. Final decision gate

**`PHASE 85 COMPLETE — READY FOR PHASE 86 INDEPENDENT AUDIT`**

Phase 85 stops here. Phase 86 and all paid/provider activities remain
unauthorized and were not started.
