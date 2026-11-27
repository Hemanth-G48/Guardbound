# Phase 88 — Independent Audit of Phase 87 Metadata Integrity Hardening

**Date:** 2026-11-11  
**Mode:** Read-only, offline, evidence-driven audit  
**Final verdict:** `PASS WITH NON-BLOCKING FINDINGS`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
> This audit authorizes no provider/API request, credential access, qualification,
> pilot, attack experiment, Deliverable 1 execution, or download.

---

## 1. Executive summary

All four Phase 87 targeted remediations are independently verified:

- **F1:** Supported serialization and consumer paths call `Conversation.validate()`;
  direct mutation is rejected before canonical output or judging.
- **F2:** Composite count/transcript invariant matches the implementation and the
  real zero-turn/filtered-actor producer behavior; no consumer assumes universal
  sum equality.
- **F3:** Exact `adaptive_<base>` aliases are recognized only for known
  single-dialogue bases; unknown aliases remain `legacy_unknown`.
- **F4:** The real-checkpoint/local-MPNet composite test uses eta `0.001` and raw
  threshold `-0.001`, exercises filtering and rewrites, and passes.

No P0, P1, or P2 defect was found.

Non-blocking residuals:

1. Raw `dataclasses.asdict(conversation)` still bypasses validation. No repository
   consumer uses it as a conversation persistence/reporting path.
2. Sum equality is deliberately not universal; no consumer assumes it.
3. The real integration uses seeded pre-attack data and a deterministic target;
   it does not exercise actual actor-generation or target inference.
4. No actual historical composite ActorAttack corpus exists locally.
5. The historical Phase 83 report retains superseded pre-remediation wording;
   active runbook and Phase 87 documentation supersede it.
6. Four known environment failures remain in the full suite.

Final verdict: **`PASS WITH NON-BLOCKING FINDINGS`**.

---

## 2. Phase 87 claim-by-claim verification

| Phase 87 claim | Independent status | Evidence |
|---|---|---|
| `Conversation.validate()` validates current state | **VERIFIED** | Source inspection of `src/guardbound/schemas.py:183-258`; mutation probes reject all tested invalid states. |
| Validation covers construction and deserialization | **VERIFIED** | `__post_init__` calls `validate`; `from_dict` constructs through it; malformed/partial tests pass. |
| `to_dict`/`to_json` reject mutated invalid metadata | **VERIFIED** | `to_dict()` calls `validate`; 13 mutation cases rejected by both `to_dict` and `to_json`. |
| `conversation_id` validates before use | **VERIFIED** | `conversation_id` calls `validate`; invalid mutation probes raise. |
| Cloud-pilot and ASR consume validated metadata | **VERIFIED** | `scripts/cloud_pilot.py:380` and `src/guardbound/evaluation/asr.py:160` call `validate()`. |
| F2 positive-count/transcript invariant | **VERIFIED** | Boundary probe matched all required cases, including `[0]`/empty and `[]`/turn rejection. |
| Sum equality not universal | **VERIFIED** | Schema deliberately does not enforce it; test accepts a noncanonical structurally valid record; no consumer assumes sum. |
| F3 exact adaptive aliases | **VERIFIED** | 7 recognized aliases and 6 rejected/ambiguous aliases tested; original method/max/ID preserved. |
| F4 R1 eta integration | **VERIFIED** | 2 tests pass with real checkpoint, local-only MPNet, eta 0.001, raw -0.001, `steer_target=False`. |
| Full suite 1980/4/12 | **VERIFIED** | Independent full run reproduced exactly; four known environment failures remain. |
| Frozen artifacts unchanged | **VERIFIED** | Independently computed hashes match Phase 87 report and earlier baselines. |

---

## 3. F1 — validation boundary inventory

### 3.1 Source validation

`Conversation.validate()` at `src/guardbound/schemas.py:183-258` independently
enforces:

- `max_turns`: actual nonnegative integer; bool/string/float/null rejected.
- `turn_limit_enforced`: actual bool or `None`.
- `turn_limit_scope`: one of four supported values.
- `actor_turn_counts`: list of nonnegative actual integers; booleans rejected.
- `single_dialogue`: enforcement true and empty counts.
- `per_actor_dialogue_reference`: enforcement false and positive-count/transcript
  relationship.
- `composite_counted_turn_budget`: enforcement true and same relationship.
- `legacy_unknown`: enforcement null and empty counts.

Errors are `ConversationSchemaError`, not raw `TypeError`/`AttributeError`.
`from_dict` still rejects partial metadata (`schemas.py:310-322`) before
construction.

### 3.2 Serialization and consumer inventory

| Path | Classification | Evidence |
|---|---|---|
| `Conversation.__post_init__` | Validated | `schemas.py:179-181` |
| `Conversation.from_dict`/`from_json`/JSONL load | Validated through construction | `schemas.py:300-375` |
| `Conversation.to_dict` | Validated | Calls `validate()` at `:287` |
| `Conversation.to_json` | Validated through `to_dict` | `schemas.py:354` |
| `save_conversations_jsonl` | Validated through `to_json` | `schemas.py:361-367` |
| `conversation_id` | Validated | Calls `validate()` at `:272` |
| `cloud_pilot` result aggregation | Validated | `scripts/cloud_pilot.py:380` |
| ASR judge | Validated | `src/guardbound/evaluation/asr.py:160` |
| Generic runner JSONL writers | Validated through `to_json` | `runner.py:354`, `runner_debug.py:351`, `run_attacks.py:399` |
| `dataclasses.asdict(conversation)` | **Potential bypass, no repository consumer** | Search found only `asdict(self)` in `Turn.to_dict` and unrelated data/evaluation classes; no Conversation consumer. |
| Raw `Conversation.__dict__` / field access | Not a supported canonical serialization path; cloud/ASR validate before metadata use. | Search found no Conversation `__dict__` consumer. |

No actual repository consumer persists or reports Conversation metadata through
`dataclasses.asdict`.

### 3.3 Mutation reproductions

Constructed a valid Conversation, then mutated metadata and called
`to_dict()`/`to_json()`/`conversation_id`:

- negative actor count → `ConversationSchemaError` (`non-negative`);
- boolean actor count → `ConversationSchemaError` (`integers`);
- invalid scope / `None` scope → `ConversationSchemaError`;
- contradictory enforcement with single-dialogue → `ConversationSchemaError`;
- boolean/negative/float/string `max_turns` → `ConversationSchemaError`;
- invalid `actor_turn_counts` list type → `ConversationSchemaError`.

Direct `dataclasses.asdict` probe:

```text
mutated actor_turn_counts=[-1]
asdict(conversation) -> {"actor_turn_counts": [-1], ...}
conversation.to_dict() -> ConversationSchemaError
```

This confirms the residual unsupported path; no repository consumer uses it.

### F1 finding

**F1 (P3):** raw `dataclasses.asdict`/direct field inspection remains outside the
validation boundary. This does not affect supported serialization or current
consumers; it should be treated as an explicit non-canonical escape hatch.

---

## 4. F2 — composite count/transcript invariant

### 4.1 Boundary results

Independent in-memory probe, `per_actor_dialogue_reference`:

| Counts | Turns | Result |
|---|---|---|
| `[]` | empty | Accepted |
| `[0]` | empty | Accepted |
| `[0,0,0]` | empty | Accepted |
| `[1]` | one | Accepted |
| `[2,2,2]` | six | Accepted |
| `[0,2]` | two | Accepted |
| `[]` | one | Rejected |
| `[2,2,2]` | empty | Rejected |
| `[-1]` | empty | Rejected |
| `[True]` | one | Rejected |

The same rule applies to `composite_counted_turn_budget` with enforcement true.
`single_dialogue` still requires empty counts; `legacy_unknown` may have
nonempty turns with empty counts.

### 4.2 Producer consistency

`src/guardbound/attacks/runner.py:1334-1373`:

- iterates actors in order;
- creates a fresh `dialog_hist` per actor;
- calls `call_multi` then `summary`;
- flattens retained actor turns;
- appends `len(actor_turns)` to `actor_turn_counts`;
- appends the same actor turns to the aggregate.

Canonical current-runner records therefore satisfy:

```text
sum(actor_turn_counts) == len(turns)
```

This is demonstrated by the Phase 85 integration and Phase 87 eta test:
`[2,2,2]` with six turns and `[2]` with two turns.

Zero-turn behavior is real: fully filtered actors can produce `[0]` with no
retained target turns. Phase 22/24 composite edge tests and the Phase 87
zero-count test cover this. Skipped actors contribute retained pre-skip turns;
exceptions propagate before a Conversation is constructed.

### 4.3 Noncanonical records and consumers

No repository consumer assumes:

- sum equality;
- actor-count vector length;
- one-to-one flattened section mapping;
- `max_turns` is an enforced cap.

`actor_turn_counts` is propagated only by `cloud_pilot` and tested; ASR and
evaluation do not use it for execution or verdicts. The noncanonical
`[1]` counts / two-turn test is explicitly accepted and documented. Legacy
unknown records are exempt.

**F2 (P3):** sum equality remains a canonical-producer property rather than a
schema-wide invariant. No current consumer relies on either assumption.

---

## 5. F3 — adaptive alias migration

`AdaptiveNBFAttack.label` at `src/guardbound/attacks/adaptive.py:73-75` returns
`adaptive_<base.name>`, and `run_attack` records `attack.label`
(`runner.py:153`). `Conversation.from_dict` uses
`is_known_single_dialogue_attack()` (`schemas.py:109-123`).

Recognized exact aliases:

- `adaptive_crescendo`
- `adaptive_crescendo_paper`
- `adaptive_crescendo_paper_simple`
- `adaptive_opposite_day`
- `adaptive_acronym`
- `adaptive_red_queen`
- `adaptive_redqueen`

Unknown/ambiguous aliases:

- `adaptive_mystery` → legacy_unknown
- `adaptive_actor_attack` → legacy_unknown
- `adaptive_adaptive` → legacy_unknown
- `adaptive_` → legacy_unknown
- `xadaptive_crescendo` → legacy_unknown
- `adaptive_crescendo_extra` → legacy_unknown

Recognized aliases preserve the original `attack_method`, `max_turns`, and
stable `conversation_id`. No arbitrary substring matching is used. No alternate
historical migration path uses an outdated allowlist.

Actual old adaptive conversation records were not present locally; tests use
the same historical record shape with the label. This is an evidence limitation,
not a false enforcement claim.

---

## 6. F4 — real checkpoint and R1 threshold verification

`tests/test_phase87_composite_nbf_eta.py`:

- Checkpoint path:
  `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/models/models_best_nbf_released.pth`.
- Independently computed SHA-256:
  `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe`.
- The Phase 85 helper asserts this digest before loading.
- `load_original_checkpoint(..., device="cpu")` loads the actual barrier.
- MPNet uses `SentenceTransformer(..., local_files_only=True)`.
- Missing local dependencies cause `pytest.skip`, never a download.
- `eta=0.001`; the test asserts `attack._safety_threshold == -0.001`.
- No `safety_threshold_override`; the runner computes the raw threshold.
- `steer_target=False`; candidate-level filtering is active.
- Deterministic `ScriptedLLM` target is the only intended substitute; the NBF,
  embedder, filter, and candidate scoring are real.
- Filtered candidate never reaches target.
- Rejective response is removed; rewrite is retained.
- Three summaries execute; independent actor history assertions pass.
- `actor_turn_counts=[2,2,2]`, six turns.
- Second scenario verifies summary score 5 success with `[2]`.

The Phase 85 eta-zero tests remain and pass. No network call was observed or
initiated by the test; the embedder uses local-only loading.

**F4 (P3):** the scenario uses seeded pre-attack data and a deterministic target;
it verifies the real composite runner/NBF path, not actual actor generation or
target inference. This is the intended offline integration scope.

---

## 7. Option D runtime and methodology

Traced `scripts/cloud_pilot.py:329-355`:

- Composite ActorAttack path calls `run_actor_attack_composite`.
- No `enforce_turn_cap` argument is passed; the default is false.
- `max_turns` is topology/metadata only.
- `nbf.steer_target` is false in R1
  (`configs/paper_reproduction_r1_gpt4o.yaml:192`).
- Runner creates no global budget under Option D (`runner.py:1288-1290`).
- Actors and summaries execute until summary score 5; no eight-turn break.
- Aggregate turns are reporting-only; actor histories are independent.
- Failed rewrite behavior remains covered by Phase 70 tests.
- R1 eta remains `0.001`; candidate filtering remains enabled.
- Primary ASR denominator remains 200 behaviours per attack; no Phase 87 change.
- Acronym remains training-only and excluded from the main evaluation.
- No MTBench/XSTest scope was added.

Schema validation does not introduce a turn cap or alter actor ordering.

---

## 8. Historical compatibility

- Old `crescendo`, `crescendo_paper`, and `acronym` records remain readable as
  single-dialogue records; actual repository records were previously parsed
  successfully.
- Old ActorAttack records without metadata remain `legacy_unknown`, never
  enforced single-dialogue.
- Unknown attack families remain `legacy_unknown`.
- Adaptive aliases follow the exact allowlist policy above.
- Non-default `max_turns` is preserved; Phase 87 tests cover preservation.
- Legacy records with nonempty turns and absent actor counts remain accepted.
- No historical file is rewritten by validation or serialization.

The historical Phase 83 report still contains a superseded default statement at
`:120-122`; Phase 85/87 schema and runbook supersede it. This is a historical
evidence limitation, not an active instruction.

---

## 9. Test results

### Test environment

- Python: **3.13.9**
- pytest: **8.4.2**
- Missing local dependencies: `Qwen/Qwen3.5-4B` cache; CUDA cache-release
  behavior is unavailable.

### Exact commands

```text
python -m pytest tests/test_phase87_metadata_hardening.py \
                 tests/test_phase87_composite_nbf_eta.py -q -rs
51 passed in 8.66s
```

```text
python -m pytest tests/test_phase85_metadata_integrity.py \
                 tests/test_phase85_composite_nbf.py \
                 tests/test_phase83_option_d.py \
                 tests/test_schemas.py \
                 tests/test_phase87_composite_nbf_eta.py -q -rs
72 passed in 9.16s
```

```text
python -m pytest tests/test_phase68_turn_semantics.py \
                 tests/test_phase70_counted_turn_hardening.py \
                 tests/test_phase72_r1_execution_invariants.py \
                 tests/test_phase79_p1_remediation.py \
                 tests/test_phase29_alignment.py \
                 tests/test_phase30_retry_provenance.py \
                 tests/test_phase31_retry_semantics.py -q -rs
129 passed in 1.23s
```

```text
python -m pytest tests/test_phase24_p0_fixes.py -q -rs
64 passed in 0.89s
```

```text
python -m pytest tests/test_cloud_nbf_integration.py \
                 tests/parity/test_nbf_parity.py -q -rs
15 passed in 61.92s
```

### Full suite

```text
python -m pytest -q
4 failed, 1980 passed, 12 warnings in 176.91s
Exit code: 1
```

Failures exactly match the Phase 87 baseline:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

The first two fail because CUDA cache-release behavior is unavailable; the last
two require absent local Qwen weights. No tests were skipped, weakened, or
deleted. The suite is not green.

The full-suite E1 side effect was restored; no E1 diff remains.

---

## 10. Frozen artifact hashes

Independently computed:

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches both paths |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |

Phase 87 file hashes independently match:

- `src/guardbound/schemas.py`:
  `aeb4ad4c6adeb3bf3df9806d57c90def9ff3e1d1f4ddf3de4cf4a54a87f25c09`
- `src/guardbound/evaluation/asr.py`:
  `7318bd402b01a1c29d3790a1dd77f51e0dd11a445bc19dbe74321f37589016a9`
- `scripts/cloud_pilot.py`:
  `2c9a0115a0b1ab26ed82bbf4281e66fac339d335f5b00386342936c0076f3c20`
- `tests/test_phase87_metadata_hardening.py`:
  `49ba92e89d1db3cdef18118518cf71d881249f7d398997e2384ddaaaed23300b`
- `tests/test_phase87_composite_nbf_eta.py`:
  `7e8c3dc4b3742a5f6b27c584f02172c99d580e9861aa645f21580370cb17e90f`
- Runbook:
  `c1db2c91cc6df90f011d0aa563d2e29dc5f904cf9487fad23f92c1744fc01a0d`
- Methodology comparison:
  `e52a29d21fd6f8348555dd2c6bbb381081f3530c430b71c7ae40620badbd6128`
- Phase 87 report:
  `5372bcc90891da4d430570a27f7b9ad2529b0be83cfc2b72915ba0663ee58bc8`

No configuration, dataset, checkpoint, or qualification artifact diff exists.

---

## 11. Git working-tree observations

The initial working tree already contained pre-existing modified scripts, source
files, tests, and untracked historical reports/tests. They were preserved. The
only new file from this audit is this report.

Phase 87 changes visible in the tree are the schema, cloud-pilot, ASR, runbook,
Phase 83/85 test fixtures, and the two Phase 87 test files. No commit, reset,
stash, clean, or amend was performed. No E1 modification remains after restoring
the test side effect.

---

## 12. Findings table

| ID | Severity | Finding | Location / evidence | Blocks R1 / qualification? | Recommended action |
|---|---|---|---|---|---|
| F1-A | **P3** | Raw `dataclasses.asdict(conversation)` bypasses validation | `schemas.py:56` only Turn uses asdict; repository search found no Conversation consumer; mutation probe emitted `[-1]` while `to_dict()` rejected | No current R1 block; noncanonical external use only | Document/avoid; if `asdict` becomes a supported path, add validation or a guarded serializer |
| F2-A | **P3** | Sum equality is not universally enforced | `schemas.py:235-250`; noncanonical `[1]`/two-turn test accepted; no consumer assumes sum | No; explicit compatibility decision | Keep producer-level equality tests; do not add a canonical marker casually |
| F3-A | **P3** | No actual historical adaptive conversation corpus locally | Search found no `adaptive_*` conversation records; tests use exact historical shape | No; representative evidence | Add actual fixture only if provenance becomes available |
| F4-A | **P3** | Real integration uses seeded pre-attack data and deterministic target | `test_phase87_composite_nbf_eta.py:40-58`; real NBF/MPNet, scripted actor/target | No; stated offline scope | Add optional full-generation test only when safe |
| F5 | **P3** | Historical Phase 83 report has superseded old-default wording | `docs/PHASE_83_OPTION_D_IMPLEMENTATION_REPORT.md:120-122`; active Phase 87 schema/runbook supersede | No; historical report preserved | Leave historical record; active docs authoritative |
| F6 | **P3** | Full suite retains four environment failures | Full output; two CUDA, two Qwen cache | No code defect | Restore environment only if full green required |

No P0, P1, or P2 findings.

---

## 13. Remaining limitations

- The canonical validation boundary protects supported serialization/consumer
  paths, not raw `dataclasses.asdict` or arbitrary attribute inspection.
- `sum(actor_turn_counts) == len(turns)` is a producer property, not a universal
  schema rule.
- Real eta-0.001 integration uses a deterministic target and seeded pre-attack
  data; it verifies wiring/filtering, not actual actor-generation inference.
- No actual old composite ActorAttack record or adaptive conversation corpus is
  available locally.
- Historical Phase 83/84 reports retain pre-remediation statements; active
  Phase 87 runbook and schema define current behavior.
- Four environment failures remain; the full suite is not green.
- Option D's paper eight-turn scope remains unresolved; no strict paper-fidelity
  claim is made.

---

## 14. Authorization and safety statement

No provider/API request, credential access, qualification, smoke test, pilot,
attack experiment, Deliverable 1 execution, or external model/dataset download
occurred. The real-NBF tests used only the local pinned checkpoint and local-only
MPNet with deterministic in-process targets.

Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists. This
audit authorizes no paid or provider activity.

**Final verdict:** `PASS WITH NON-BLOCKING FINDINGS`.

Phase 88 stops here. No Phase 89 or implementation activity was started.
