# Phase 84 — Independent Audit of Option D ActorAttack Implementation

**Date:** 2026-11-11  
**Mode:** Read-only, offline audit of Phase 83  
**Verdict:** `PASS WITH NON-BLOCKING FINDINGS`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
> This audit does not authorize provider calls, paid qualification, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.

---

## 1. Executive summary

Phase 83 correctly implements the approved Option D runtime protocol:

- R1 does not enable `enforce_turn_cap`.
- No global or per-actor eight-turn counter constrains R1.
- All three eligible actors execute in official order.
- All three summaries execute.
- Summary score 5 remains the success criterion.
- Actor target histories are independent; summaries use the correct actor
  history.
- The flattened transcript is reporting-only and does not feed later actors.
- NBF rejection/removal/regeneration behavior remains intact.
- Phase 79 structured-JSON rubric and 200-per-attack ASR denominator fixes remain
  intact.

The audit found no P0 or P1 runtime or Phase 79 regression. It did find
non-blocking metadata and coverage issues:

1. Historical composite records without the new metadata load as
   `turn_limit_enforced=True` / `single_dialogue`, which can misrepresent an
   old 18-turn aggregate as a single enforced dialogue.
2. Malformed metadata is silently accepted or coerced (negative max/turns,
   string booleans, invalid scope strings, invalid count types).
3. No end-to-end composite ActorAttack + real NBF barrier test exists.
4. One older methodology document still says the maximum-round setting is an
   “exact match / preserved,” which conflicts with the approved Option D
   disclosure.

Final verdict: **`PASS WITH NON-BLOCKING FINDINGS`**.

---

## 2. Audit scope and inspected files

Inspected:

- `2503.00187v3.pdf`, Appendix B.1, page 22.
- Official ActorAttack `run.py` (`call_multi`, `summary`, `attack_single`,
  `run_actor_attack`).
- `scripts/cloud_pilot.py`.
- `src/guardbound/attacks/runner.py`.
- `src/guardbound/attacks/actor_attack.py`.
- `src/guardbound/schemas.py`.
- `tests/test_phase83_option_d.py`, Phase 79/72/70 tests, NBF tests.
- `docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md`.
- Phase 82 decision record and Phase 83 implementation report.
- Frozen artifacts and historical hashes.

No source, test, configuration, dataset, checkpoint, historical report, or
qualification artifact was modified. This report is the only new file.

---

## 3. Option D runtime execution findings

| Check | Evidence | Result |
|---|---|---|
| R1 does not enable `enforce_turn_cap` | `cloud_pilot.py` composite call has no such argument | Verified |
| No global budget | `run_actor_attack_composite` defaults `enforce_turn_cap=False`; `turn_budget=None` | Verified |
| No per-actor budget | No per-actor counter in runner/ActorAttack; 9-query-per-actor test makes 30 target calls | Verified |
| No alternate R1 cap | `run_full_attack` only parity test; supported path is composite | Verified |
| Three actors execute | 3-actor × 5-query test: 3 actor records | Verified |
| All summaries execute | 3 summary calls; 18 target calls total | Verified |
| Summary score 5 success | `runner.py:1391-1394`; seeded score-5 test | Verified |
| Independent histories | `call_multi` creates a fresh `dialog_hist` per actor | Verified |
| Summary actor history | Summary calls contain that actor's prior query/response | Verified |
| Flattening is reporting-only | `turns.extend(actor_turns)` after each actor; no flattened history is reused as target input | Verified |
| NBF rejection/regeneration | Existing Phase 70 tests and source | Verified |

The 18-call/30-call behavior follows the official author code, not a claim of
strict paper fidelity.

---

## 4. NBF rejection and retry findings

Verified:

- `r1_baseline` uses `barrier=None`/no safety filter.
- `r1_paper` enables NBF settings and uses `steer_target=false`.
- Candidate filtering remains in `call_multi`/`summary`.
- Rejected NBF candidates are removed from retained history and regenerated.
- Failed rewrites do not refund completed responses.
- `N_retry=3` and candidate trial counts remain official-style.

Coverage limitation:

- Real-checkpoint NBF tests (**15 passed** for generic cloud/parity paths) do
  not exercise the full composite ActorAttack + real barrier path. Composite
  ActorAttack tests use `_FakeBarrier`.
- This is a P2 coverage gap, not evidence that the production NBF path is
  broken. The smallest closing test would run the actual composite actor path
  with a real checkpoint, real MPNet, and a fake target transport, asserting
  candidate filtering, all summaries, and retained histories.

---

## 5. Conversation metadata audit

### C1. Semantics

`Conversation` now provides:

```text
max_turns=8
turn_limit_enforced=True
turn_limit_scope="single_dialogue"
actor_turn_counts=[]
```

Composite records provide:

```text
max_turns=8
turn_limit_enforced=False
turn_limit_scope="per_actor_dialogue_reference"
actor_turn_counts=[...]
```

`max_turns=8` is the paper reference; `turn_limit_enforced=False` correctly
states that no aggregate runtime limit is installed. No runtime consumer uses
these fields to enforce a limit. `evaluation/asr.py` uses `max_turns` only in a
cache fingerprint, not as a turn guard.

### C2. Actor turn counts

`actor_turn_counts` is derived from `_flatten_actor_turns` for each actor:

- retained query/assistant pairs;
- includes completed summary pairs that remain in the caller transcript;
- excludes NBF-filtered candidates that never reached the target;
- excludes rejected pairs removed by `call_multi`;
- failed rewrite exceptions yield no completed conversation metadata.

The field counts **retained turns**, including summary turns. The schema
docstring says “actor turn counts” but does not spell out summary inclusion; the
Phase 83 report examples clarify it. This is a P3 naming/documentation ambiguity,
not a computational defect.

### C3. Invalid metadata

Direct probe of `Conversation.from_dict`:

```text
max_turns=-1
turn_limit_enforced="false"
turn_limit_scope="nonsense"
actor_turn_counts=[-1, "x"]
```

loaded as:

```text
max_turns=-1
turn_limit_enforced=True          # bool("false") coercion
turn_limit_scope="nonsense"
actor_turn_counts=[-1, "x"]
```

No validation or controlled error is applied. This is a P2 metadata-integrity
risk. No current runtime consumer acts on these fields, so it does not break R1
execution, but malformed serialized/reporting data can be accepted silently.

---

## 6. Serialization and backward-compatibility audit

New records round-trip correctly and preserve:

- `max_turns`;
- `turn_limit_enforced`;
- `turn_limit_scope`;
- `actor_turn_counts`;
- turns.

Historical single-dialogue records without the fields load with defaults:

```text
turn_limit_enforced=True
turn_limit_scope="single_dialogue"
actor_turn_counts=[]
```

That default is safe for old single-dialogue records.

**P2 compatibility defect:** an old composite ActorAttack record with 18 turns
and no metadata fields also loads with the same single-dialogue/enforced
defaults. Representative probe:

```text
old composite: 18 turns -> max_turns=8, enforced=True, scope=single_dialogue,
               actor_turn_counts=[]
```

This can misrepresent historical composite conversations. The Phase 83
compatibility test uses an old single-dialogue record only and does not catch
this case.

`conversation_id` remains stable because it still hashes only
goal/attack_method/target_llm/max_turns. Existing consumers tolerate the added
dict fields.

---

## 7. Consumer and reporting audit

| Consumer | Reads | Assumption | Risk | Verified behavior |
|---|---|---|---|---|
| `schemas.conversation_id` | `max_turns` | Stable identity only | None for current records | No runtime enforcement |
| `evaluation/asr.py` judge cache | `max_turns` | Cache fingerprint only | None | Not a turn guard |
| `cloud_pilot.run_one` result | all new fields | Reporting metadata | None | Propagates fields |
| `Conversation.to_dict/from_dict` | all fields | Serialization | Historical composite default P2 | New records round-trip |
| Generic runners | `max_turns` | Single-dialogue limit | None | Defaults remain single-dialogue |
| `Conversation.turns` reporting | turns | Flattened aggregate | No consumer treats it as target input | Verified |

No ASR aggregation, evaluator, or attack runner consumer treats
`turn_limit_enforced=False` as a safety limit. Phase 79's 200-per-attack primary
denominator and duplicate `(attack, goal)` rejection remain intact.

---

## 8. Test-quality assessment

Phase 83's seven tests exercise real runtime paths:

- composite metadata with 3 actors × 5 queries;
- a 3 × 9-query no-per-actor-cap case with 30 target calls;
- independent actor histories and actor-specific summary inputs;
- summary score 5 success;
- metadata round-trip;
- legacy cap metadata isolation;
- JSON serialization.

Strengths:

- Tests use actual `run_actor_attack_composite`, not source-string assertions.
- The 9-query test genuinely proves no per-actor cap.
- Metadata values are computed by the runner, not manually injected in the main
  composite test.

Gaps:

- No historical **composite** record fixture; only an old single-dialogue
  fixture.
- No malformed metadata rejection/validation tests.
- No composite ActorAttack + real NBF barrier test.
- Actor-count field's summary inclusion is not directly asserted as a semantic
  contract beyond `[6,6,6]`.

No test was weakened or skipped.

---

## 9. Paper/author-code disclosure audit

Correctly documented:

- Runbook states Option D is approved and not a global cap.
- Phase 82 addendum records owner approval of D.
- Runner comments distinguish optional legacy cap from R1.
- Phase 83 report discloses unresolved paper eight-turn scope.

Stale/incorrect documentation:

- `docs/audit/PAPER_METHODOLOGY_COMPARISON.md:46` still says the maximum-round
  setting is “Exact match / preserved.” That is not consistent with Option D's
  approved operational behavior or its paper-fidelity disclosure. This is P3.
- The Phase 83 report's statement that old records remain compatible is only
  fully true for old single-dialogue records; old composite records default
  incorrectly. This is P2/P3 documentation/compatibility.

No document reviewed claims strict paper fidelity for Option D.

---

## 10. Frozen artifact verification

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |
| Runbook | `5347d19609acd7c06a8aad0596e73223b21a8ccd4d14f678a731f3c6f58ca812` | matches Phase 83 |
| Phase 82 decision record | `da1c05f6faa23821a4d12ac2881698dfbab307d321a2796260bfc11b7944ddce` | matches Phase 83 addendum |

No historical qualification artifact was changed.

---

## 11. Findings by severity

### P0 — none

### P1 — none

### P2-1 — Historical composite records default to enforced single-dialogue metadata

- **Location:** `src/guardbound/schemas.py`, `Conversation.from_dict`.
- **Evidence:** An 18-turn `actor_attack` JSON without new fields loads as
  `turn_limit_enforced=True`, `turn_limit_scope="single_dialogue"`,
  `actor_turn_counts=[]`.
- **Impact:** Historical composite records can be misdescribed as one enforced
  dialogue in replay/reporting.
- **Blocks Phase 84 approval:** No runtime block, but should be remediated before
  relying on historical metadata.
- **Remediation:** infer aggregate defaults from `attack_method`/turn structure
  or add an explicit historical schema migration; add a historical composite
  fixture.

### P2-2 — Malformed conversation metadata is silently accepted/coerced

- **Location:** `src/guardbound/schemas.py`, `Conversation` and `from_dict`.
- **Evidence:** negative max/actor counts, string boolean, invalid scope, and
  mixed count types are accepted; `bool("false")` becomes `True`.
- **Impact:** corrupt metadata can enter serialized/reporting pipelines.
- **Blocks Phase 84 approval:** No runtime block; P2 integrity risk.
- **Remediation:** add controlled validation in `__post_init__`/`from_dict` and
  tests.

### P2-3 — No composite ActorAttack + real NBF barrier test

- **Location:** NBF tests; composite tests use `_FakeBarrier`.
- **Impact:** real checkpoint filtering is verified for generic paths, not the
  full R1 ActorAttack composite path.
- **Blocks Phase 84 approval:** No, based on available offline evidence; missing
  coverage should be closed before qualification.
- **Remediation:** add a real-checkpoint/MPNet composite ActorAttack test with a
  fake target transport.

### P3-1 — Stale methodology-comparison claim

- **Location:** `docs/audit/PAPER_METHODOLOGY_COMPARISON.md:46`.
- **Evidence:** says maximum rounds are “Exact match / preserved.”
- **Impact:** conflicts with approved Option D disclosure.
- **Remediation:** update wording after audit; do not claim strict fidelity.

### P3-2 — Actor turn count semantics are not fully documented

- **Location:** `Conversation.actor_turn_counts` docstring.
- **Evidence:** counts include retained summary pairs and exclude rejected
  candidates; field name does not state that.
- **Impact:** reporting ambiguity.
- **Remediation:** document “retained actor turns including summaries.”

### P3-3 — Missing malformed-metadata and historical-composite tests

- **Location:** `tests/test_phase83_option_d.py`.
- **Evidence:** only old single-dialogue fixture and valid metadata are tested.
- **Impact:** compatibility/validation defects escaped the Phase 83 suite.
- **Remediation:** add rejected/coerced metadata tests and a historical composite
  fixture.

---

## 12. Exact test commands and results

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase83_option_d.py \
  tests/test_phase79_p1_remediation.py \
  tests/test_phase72_r1_execution_invariants.py \
  tests/test_phase70_counted_turn_hardening.py -q
# 37 passed
```

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase29_alignment.py \
  tests/test_phase30_retry_provenance.py \
  tests/test_phase31_retry_semantics.py -q
# 88 passed
```

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_cloud_nbf_integration.py \
  tests/parity/test_nbf_parity.py -q -rs
# 15 passed
```

Full suite:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
# 4 failed, 1870 passed, 12 warnings; exit 1
```

The four failures are the same two CUDA tests and two absent
`Qwen/Qwen3.5-4B` cache tests. The 12 warnings are pre-existing Windows
subprocess/encoding warnings in `test_phase14_8_telemetry.py`; they are not
failures. The suite is not green.

---

## 13. Qualification-readiness decision

Option D runtime behavior is verified for the supported R1 path. Phase 79
rubric JSON and ASR denominator fixes are preserved. The P2 metadata issues and
NBF composite coverage gap are non-blocking for Phase 84 approval but should be
remediated before relying on historical metadata or claiming full offline
qualification readiness.

Qualification itself remains **blocked/unauthorized**:

- historical qualification v1 is `NOT_QUALIFIED`;
- no v4 report exists;
- no provider/paid activity is authorized by this audit.

---

## 14. Required remediation list

1. Make historical composite metadata defaults explicit (P2-1).
2. Validate/reject malformed `max_turns`, `turn_limit_enforced`,
   `turn_limit_scope`, and `actor_turn_counts` (P2-2).
3. Add a real-checkpoint composite ActorAttack + NBF test (P2-3).
4. Correct the stale maximum-round comparison wording (P3-1).
5. Document actor-turn-count semantics precisely (P3-2).
6. Add historical-composite and malformed-metadata tests (P3-3).

No remediation was implemented in this read-only audit.

---

## 15. Authorization statement

No source, test, configuration, dataset, checkpoint, historical report, or
qualification artifact was modified. No network access, provider request,
credential inspection, qualification, smoke test, pilot, attack, experiment,
Deliverable 1, or download occurred.

Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
This audit is not authorization for paid activity.

Phase 84 stops here. No Phase 85 or implementation work was started.
