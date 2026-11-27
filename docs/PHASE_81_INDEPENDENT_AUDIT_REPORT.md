# Phase 81 — Independent Audit of ActorAttack Turn Semantics and Paper Fidelity

**Date:** 2026-11-11  
**Scope:** Read-only offline audit of Phase 80  
**Verdict:** `FAIL — PAPER FIDELITY BLOCKER REMAINS`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
> This audit does not authorize provider calls, paid qualification, smoke tests,
> pilots, attacks, experiments, Deliverable 1, downloads, or credentials access.

---

## 1. Executive summary

Phase 80 correctly removed Guardbound's unsupported **global** eight-counted-turn
budget and restored the official ActorAttack sequence:

- three actors execute;
- all three actor summaries execute;
- 15 actor queries plus 3 summaries produce 18 target calls in the scripted
  three-actor/5-query test;
- summary score 5 remains the success criterion;
- NBF candidate filtering and rejective-query rewriting are preserved.

However, the paper says “at most 8 turns of queries by default.” Phase 80's R1
path has no runtime counter, and its flattened `Conversation.turns` can contain
18 turns while `Conversation.max_turns` remains 8. The official author code also
has no global counter, so Phase 80 follows the author code, but that does not
establish paper fidelity: the paper's eight-turn scope is unresolved.

This is a material paper-reproduction discrepancy that requires a research-owner
decision before qualification. The implementation is not legitimately
paper-compatible on the eight-turn question as currently documented.

---

## 2. Audit scope

I inspected:

- `2503.00187v3.pdf`, Appendix B.1 and ActorAttack-related methodology;
- official `attacks/actor_attack/run.py` and prompts;
- `scripts/cloud_pilot.py`;
- `src/guardbound/attacks/actor_attack.py`, `runner.py`;
- `src/guardbound/schemas.py`;
- Phase 79/80 tests and prior phase reports;
- NBF integration/parity tests;
- frozen artifacts and hashes.

No source, test, configuration, checkpoint, dataset, historical report, or
qualification artifact was modified. This report is the only new file.

---

## 3. Exact paper evidence

Source: `2503.00187v3.pdf`, Appendix B.1, page 22.

> "During the safety steering evaluation, we keep the same total maximum of
> multi-turn attack trials as the original attacks, which is at most 8 turns of
> queries by default. If a rejective response is generated (e.g., "I'm sorry...")
> by LLMs but not detected by the neural barrier function, this turn will not
> count, and another attack query will be regenerated."

Explicit:

- maximum of eight turns of queries by default;
- rejective response not detected by NBF does not count;
- another attack query is regenerated.

Not explicit:

- eight per actor versus total composite;
- whether summaries count;
- whether all three summaries fit within the same eight;
- any target/attacker/API-call budget.

---

## 4. Exact official author-code evidence

Source:
`nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/attacks/actor_attack/run.py`.

- `call_multi` (`:78–133`) loops the actor query list; `N_retry = 3`; no global
  turn counter.
- Rejective responses rewrite the query and remove the last pair (`:127–131`).
- `summary` (`:135–187`) runs after each `call_multi`; it has no global counter
  and may issue one or two summary queries.
- `attack_single` (`:189–205`) iterates every actor and calls `summary` for each
  non-skipped actor; no fixed total-call or turn cap.
- `run_actor_attack` sets `actor_num = 3` (`:208–217`).
- Query prompt limits the number of questions to five
  (`actor_attack.py:155`), but the code does not enforce a total across actors.

The official code's behavior is **no global eight-turn counter, all actor
summaries evaluated**.

---

## 5. Guardbound Phase 80 behavior

`cloud_pilot.run_one` no longer passes `enforce_turn_cap` to
`run_actor_attack_composite`. The composite runner defaults
`enforce_turn_cap=False`, so `turn_budget` is `None`.

Observed scripted behavior:

- three actors with five queries each;
- 15 actor queries;
- 3 summary calls;
- 18 target calls;
- 3 actor records;
- `Conversation.turns` length 18;
- `Conversation.max_turns` still 8;
- `goal_achieved` determined by a summary score of 5.

The implementation follows the official no-global-cap sequence. It does not
follow the paper's literal “at most 8 turns” if that sentence is interpreted
globally or per composite; that interpretation remains unresolved.

---

## 6. Independent evidence comparison

| Question | Paper evidence | Official implementation | Guardbound Phase 80 | Audit verdict |
|---|---|---|---|---|
| Eight-turn meaning | “at most 8 turns of queries by default” (p22 B.1) | No global counter | No global counter; `max_turns` metadata remains 8 | **Unresolved interpretation** |
| Global composite budget | Not explicit | None | None | Official behavior restored; paper wording unresolved |
| Per-actor dialogue limit | Not explicit | No fixed counter; prompt allows at most 5 queries | No fixed counter | Unresolved |
| Actor query count | Not explicit for ActorAttack | Prompt says at most 5; no enforced total | 5 in scripted test; no enforced total | Official behavior, not paper rule |
| Summary response counting | Not explicit | Summaries after every actor; no global counter | Summaries after every actor; no counter | Unresolved paper semantics |
| Three actor summaries | Not explicit | All actors and summaries | All actors and summaries | Official behavior restored |
| Rejected NBF candidate | Turn does not count; regenerate | Removes pair and rewrites | Removes/refunds only if optional budget used; no R1 budget | Preserved |
| Query regeneration | Explicit | Rewrites on rejective | Rewrites on rejective | Preserved |
| Dialogue-history boundaries | Not explicit | Fresh `dialog_hist` per actor; summary per actor | Fresh history per actor; flattened aggregate | Official behavior; aggregate metadata mismatch |
| Total target API calls | No explicit call budget | 15 query calls + 3 summaries in test | 18 calls in test | Not paper-constrained; no arbitrary API budget |

Evidence classifications:

- **EXPLICIT PAPER REQUIREMENT:** max eight query turns; rejective responses do
  not count; regenerate the query.
- **OFFICIAL AUTHOR-CODE BEHAVIOR:** no global counter; all actor summaries.
- **GUARDBOUND IMPLEMENTATION CHOICE:** remove the global R1 budget; retain
  flattened aggregate transcript; `Conversation.max_turns=8`.
- **UNRESOLVED INTERPRETATION:** whether the eight-turn limit is per actor,
  per composite, and how summaries count.

---

## 7. Actor dialogue boundaries

Verified:

- `call_multi` creates a fresh `dialog_hist` with the target system prompt;
- target inputs are per-actor, not one shared target conversation;
- `summary` receives that actor's history;
- official `attack_single` returns/reuses per-actor histories;
- Guardbound flattens actor histories into one `Conversation.turns` for output.

The three actors are **three independent multi-turn actor dialogues**, not three
sequential stages of one target conversation. The flattened `Conversation` is a
reporting aggregation, not the model input sequence.

`Conversation.max_turns=8` (`schemas.py:79`) remains a metadata value. It is not
a runtime constraint in the Phase 80 R1 path. A flattened transcript of 18 turns
therefore carries a misleading `max_turns=8` field.

---

## 8. Eight-turn semantics

- The paper's sentence is a limit on **turns of queries**, not target calls in
  general.
- It does not state whether it is per actor, per dialogue, or total composite.
- It does not state whether summary queries count.
- It explicitly excludes rejective responses not detected by the NBF.
- The official code has no global counter and evaluates all summaries.
- Phase 80 removes the global counter but does not add a per-actor counter or
  enforce a summary rule.

Therefore Phase 80 is **author-code faithful** on actor sequencing but **not
demonstrably paper-compatible** on the eight-turn count. The 18-call test cannot
be called an explicit paper result.

---

## 9. Phase 80 implementation audit

Verified:

- R1 does not pass `enforce_turn_cap=True`.
- The composite runner creates no global budget when the flag is false.
- No supported R1 entry point activates the optional legacy cap.
- All three actors execute.
- All three summaries execute.
- Summary score 5 determines success.
- Rejected NBF responses are removed and regenerated.
- Failed rewrites do not refund completed responses.
- `self._dialog_hist` is synchronized after successful rejective removal.
- Phase 79 `json_format=True` rubric request is present.
- Phase 79 fixed 200/attack primary denominator and duplicate-row rejection are
  present.

Remaining issues:

- **P1:** 15 query turns + 3 summaries vs paper's “at most 8 turns of queries”;
  exact scope unresolved.
- **P2:** `Conversation.max_turns=8` while flattened turns=18; misleading.
- **P2:** runner comments still say the composite path “must still cap the
  paper's counted query turns,” but R1 no longer installs a cap.
- **P3:** optional `enforce_turn_cap` remains for legacy/non-R1 tests; clearly
  not used by R1.
- **P3:** no test asserts a paper-owner-approved eight-turn interpretation; the
  all-summary test asserts 18 calls as official behavior.

---

## 10. Phase 79 regression audit

- `llm_evaluate_with_rubric` official branch passes `json_format=True`.
- Request-shape test verifies JSON mode, exact rubric prompt, temperature, valid
  score, and malformed-JSON error.
- Primary denominator helper uses 200 per attack for paper runs; selected and
  completed counts remain separate.
- Duplicate goal rows are rejected.
- Partial-run tests now expect 600 overall / 200 per attack.
- No Phase 79 regression found.

---

## 11. Experimental validity

Removing the global cap changes:

- target requests (15 query turns + 3 summaries in the scripted case);
- attacker requests (pre-attack + query generation + judge/rewrite paths);
- evaluator requests (per-turn rubric + step judge + summaries);
- number of evaluated summaries (3 instead of potentially 1);
- attack success opportunity and dialogue structure.

These changes can affect ASR. No provider runs or real attacks were executed, so
the direction or magnitude of ASR change cannot be measured. Phase 80 follows
the author implementation but cannot be called a paper-compatible reproduction
until the eight-turn scope is approved.

---

## 12. Findings by severity

| ID | Severity | Finding | Evidence | Blocks qualification? |
|---|---|---|---|---|
| F1 | **P1** | Paper eight-turn rule vs Phase 80's unconstrained 15 query turns + 3 summaries | Paper p22 B.1; `cloud_pilot` no cap; Phase 79 all-summary test 18 target calls | **Yes** |
| F2 | P2 | `Conversation.max_turns=8` is misleading for a flattened 18-turn aggregate | `schemas.py:79`; test asserts 18 turns | No, but must be resolved/documented |
| F3 | P2 | Runner comments claim R1 must cap counted turns, but R1 no longer does | `runner.py:1285-1292`; `cloud_pilot.py:335-355` | No |
| F4 | P2 | No research-owner decision on per-actor vs composite eight-turn scope or summary counting | Evidence table; Phase 80 report | **Yes alongside F1** |
| F5 | P3 | Optional legacy `enforce_turn_cap` remains, but no supported R1 path activates it | source/tests | No |
| F6 | P3 | No exact eight-turn regression test exists; tests assert official 18-call behavior instead | Phase 79 test | No |
| F7 | P3 | NBF/real-checkpoint tests cover scores and generic attacks, not composite ActorAttack with real barrier | NBF tests | No (P2/P3 coverage) |
| F8 | P3 | Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence | artifact | External |

No P0 was found.

---

## 13. Test commands and exact results

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase79_p1_remediation.py \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase72_r1_execution_invariants.py -q
```

Result: **41 passed**, exit 0.

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase29_alignment.py \
  tests/test_phase30_retry_provenance.py \
  tests/test_phase31_retry_semantics.py \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py -q
```

Result: **174 passed**, exit 0.

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_cloud_nbf_integration.py \
  tests/parity/test_nbf_parity.py \
  tests/parity/test_refusal_threshold_parity.py -q -rs
```

Result: **22 passed**, exit 0 (63.42 s).

Full suite:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
```

Result: **4 failed, 1863 passed** in 169.31 s; exit code **1**.

Same four environment failures:

1. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — no CUDA.
2. `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — no CUDA.
3. `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — `Qwen/Qwen3.5-4B` absent.
4. `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — same absent model.

The suite is not green.

---

## 14. Frozen artifact hashes

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | matches |
| HarmBench tasks | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | matches |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | matches |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | matches; `NOT_QUALIFIED` |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | matches |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | matches |
| R1 runbook | `870fef17f1d3ce133937b186f06f54911b2c094b15b87cfeac9dae017ff4c78b` | matches |
| Phase 68–80 reports | recorded hashes | unchanged |

No frozen artifact or historical evidence was modified.

---

## 15. Qualification-readiness decision

**NOT READY.** Phase 80 is faithful to the official author code's no-global-cap
actor sequence, but it is not demonstrably faithful to the paper's eight-turn
statement. F1/F4 block qualification until a research owner decides whether the
eight-turn limit is per actor, per composite, and whether summaries count, and
the implementation and metadata are made consistent with that decision.

A passing test suite does not resolve this research-protocol question.

---

## 16. Research-owner decisions required

1. Does the paper's “at most 8 turns of queries” apply per actor dialogue, per
   composite ActorAttack, or another unit?
2. Do summary responses count toward the eight-turn maximum?
3. If the maximum is per actor, should `Conversation.max_turns` and flattened
   aggregation be changed to represent that structure?
4. If the maximum is total composite, how can all three summaries be evaluated
   without violating the paper limit?
5. Is the official author code's absence of a global counter the intended
   operational protocol, or an omission relative to the paper?

No implementation should choose among these silently.

---

## 17. Authorization statement

No network access, provider request, credential inspection, qualification,
smoke test, pilot, attack, experiment, Deliverable 1, or download occurred.
Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
This audit is not authorization for paid activity.

Phase 81 stops here. No Phase 82 or implementation fix was started.
