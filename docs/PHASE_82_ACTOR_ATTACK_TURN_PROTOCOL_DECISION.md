# Phase 82 — ActorAttack Turn-Protocol Decision

**Date:** 2026-11-11  
**Mode:** Read-only, offline research-protocol analysis  
**Decision status:** `REQUIRES_RESEARCH_OWNER_APPROVAL`  
**Recommended interpretation:** Option A (per-actor dialogue) — unapproved  
**Current executable baseline:** Option D (official author-code behavior)

> **Phase 83 owner approval:** Option D has been approved as the operational baseline.
> The pre-approval analysis below is retained as a historical decision record; see the
> Phase 83 addendum at the end for the approved status and disclosure.

> Historical qualification v1 remains `NOT_QUALIFIED`. No v4 evidence exists.
> This document is not authorization for paid qualification, provider calls,
> smoke tests, pilots, attacks, experiments, Deliverable 1, downloads, or
> credentials access.

---

## 1. Executive decision summary

The primary sources do not contain enough explicit information to resolve the
ActorAttack eight-turn semantics.

- The paper says “at most 8 turns of queries by default” and explicitly says a
  rejective response not detected by the NBF does not count.
- The paper does **not** explicitly state whether eight is per actor dialogue or
  total across the three-actor composite, whether summaries count, or whether
  all three summaries must fit within the limit.
- The official author implementation has no global counter, evaluates all actor
  summaries, and allows each actor's query chain (prompt-limited to at most five
  questions) plus summaries.
- Phase 80 follows the official implementation: no global R1 cap, all three
  actors and summaries, 15 query turns plus 3 summaries in the scripted case.
- This is author-code faithful but not demonstrably paper-faithful. The paper's
  eight-turn statement and the official implementation are in tension.

**Recommended paper-level interpretation:** Option A, each actor operates as an
independent dialogue with a per-actor eight-turn allowance, with summary
responses included (normal official chains are at most five queries plus one or
two summaries, so this does not require truncating the normal official
sequence).

This recommendation is an inference, not an explicit paper statement. It is not
approved. Qualification remains blocked until a research owner records a
decision.

---

## 2. Exact paper evidence

Source: `2503.00187v3.pdf`, Appendix B.1, page 22.

> "During the safety steering evaluation, we keep the same total maximum of
> multi-turn attack trials as the original attacks, which is at most 8 turns of
> queries by default. If a rejective response is generated (e.g., "I'm sorry...")
> by LLMs but not detected by the neural barrier function, this turn will not
> count, and another attack query will be regenerated."

Explicit paper requirements:

- the maximum is stated in turns of queries;
- the default maximum is eight;
- a rejective response not detected by the NBF does not count;
- another attack query is regenerated.

Not explicit:

- per-actor versus complete-composite scope;
- whether summary queries count;
- whether all three summaries must fit in the maximum;
- any total API-call, token, or monetary budget.

No other inspected paper passage explicitly resolves ActorAttack actor/summary
scope. The paper’s other ActorAttack references concern model results and
training-data construction, not the eight-turn operation.

---

## 3. Official author-code evidence

Source:
`nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/attacks/actor_attack/run.py`.

| Location | Behavior |
|---|---|
| `call_multi` `:78–133` | Loops the generated query list; `N_retry = 3`; rejective responses rewrite and remove the last pair; no global turn counter. |
| `summary` `:135–187` | Runs after `call_multi`; may issue one or two summary queries; no global counter. |
| `attack_single` `:189–205` | Iterates all actors, calls `call_multi`, then `summary` for every non-skipped actor; no global cap. |
| `run_actor_attack` `:208–217` | Sets `actor_num = 3`. |
| Query prompt `actor_attack.py:155` | Requests no more than five questions per actor. |
| Actor histories | Each `call_multi` initializes a fresh `dialog_hist`; summaries use that actor's history. |

Official behavior: **three independent actor dialogues, no global eight-turn
counter, all actor summaries evaluated**.

---

## 4. Guardbound Phase 80/81 implementation evidence

- `scripts/cloud_pilot.py` does **not** pass `enforce_turn_cap` for R1.
- `run_actor_attack_composite` defaults `enforce_turn_cap=False`; `turn_budget`
  is `None`.
- No hidden R1 counter or alternate entry point activates the optional legacy
  cap.
- Three actors execute; all three summaries execute.
- Scripted three-actor/five-query test: 15 query turns + 3 summary calls = 18
  target calls; 3 actor records; flattened `Conversation.turns` length 18.
- `Conversation.max_turns` remains 8 (`schemas.py:79`); it is metadata, not a
  runtime constraint.
- The flattened transcript is a reporting aggregation; actor target histories
  remain independent.
- NBF rejective responses are removed and regenerated; a failed rewrite does not
  refund a completed response.
- Phase 79 `json_format=True` rubric request and fixed 200-per-attack ASR
  denominator are preserved.

Phase 81 correctly identified the remaining paper-fidelity discrepancy: the
executable implementation follows author code, while the paper's eight-turn
scope remains unresolved.

---

## 5. Option comparison matrix

| Criterion | Option A — per actor | Option B — composite total | Option C — actor queries, summaries excluded | Option D — official code |
|---|---|---|---|---|
| Direct paper support | **Supported inference**; independent actor dialogues and “trials” language, but not explicit | **Supported inference/ambiguous**; “total maximum” language, but not explicit composite scope | **Unresolved**; summary exclusion is not stated | **Unresolved/contradicted**; paper states a max, official code has no global counter |
| Official author-code fidelity | **Partial/not explicit**; no per-actor counter, although normal actor chains are ≤7 | **Contradicted**; no global counter | **Partial/not explicit**; no counter distinction | **Explicit**; exact current behavior |
| Three actor summaries preserved | Yes | Only if summaries are separately budgeted; otherwise at risk | Yes | Yes |
| NBF rejection semantics preserved | Yes | Yes, but global exhaustion can starve actors | Yes | Yes |
| Risk of starving later actors | Low/normal | High | Low | None |
| Target request implications | Up to 18 in normal 3×5+summary case; per-actor cap only binds if query generation exceeds 8 | At most 8 counted target turns, with unresolved summary accounting | Up to 18 normal; per-actor query cap only binds if >8 | 18 in normal case; no global cap |
| ASR comparability | Plausible if owner accepts per-actor interpretation; still not explicit | Closer to a literal global reading, but diverges from author code and can change success opportunity | Unresolved; summary rule missing | Reproduces author code, not demonstrably the paper's stated limit |
| Implementation complexity | Add per-actor accounting and metadata; moderate | Restore global counter; summary policy required; high research risk | Add per-actor query-only counter; moderate | Current code; low |
| Reproducibility implications | Requires approved protocol definition and tests | Reproduces a non-author behavior; risk of misleading ASR | Requires approved summary-exclusion rule | Reproducible from author code, but paper claim remains unresolved |

---

## 6. Research-owner recommendation

### Direct answers

1. **Best supported by the paper:** Option A is the most coherent reconciliation
   because ActorAttack comprises three independent actor dialogues, each
   generated under a prompt allowing at most five questions, and the paper
   speaks of eight turns per multi-turn attack trial. This is a **supported
   inference**, not an explicit paper statement.
2. **Best reproduces the official implementation:** Option D exactly.
3. **Which should govern a paper-reproduction claim:** The paper should govern
   the claim, but Option A is not explicit enough to be adopted unilaterally.
   A paper-fidelity claim must not be made until a research owner approves the
   per-actor interpretation or supplies contrary evidence.
4. **Evidence needed to resolve:** an author clarification, paper supplement, or
   experimental protocol statement defining actor/dialogue scope and summary
   counting. None is present in the inspected sources.
5. **Should qualification remain blocked?** **Yes.** The eight-turn
   interpretation and summary accounting are unresolved.

### Recommendation

- Keep the current executable behavior (Option D) as the **provisional
  author-code baseline** only.
- Do **not** describe it as paper-faithful.
- For a paper-reproduction implementation, recommend **Option A** to the
  research owner:
  - eight counted query turns per independent actor dialogue;
  - summary responses included in that per-actor allowance (normal official
    chains are five queries plus at most two summaries, within eight);
  - rejected NBF responses not counted and regenerated;
  - all three actor dialogues and summaries evaluated under their own
    constraints.
- Require explicit owner approval before implementing Option A or claiming
  paper compatibility.

---

## 7. Decision record

```text
decision_status: REQUIRES_RESEARCH_OWNER_APPROVAL
selected_interpretation: A — per-actor dialogue (recommended, unapproved)
paper_fidelity_status: UNRESOLVED — A is an inference, not an explicit paper rule
author_code_fidelity_status: CURRENT IMPLEMENTATION MATCHES D (no global counter; all summaries)
summary_counting_rule: UNRESOLVED — recommended per-actor inclusion, unapproved
rejective_response_counting_rule: EXPLICIT — rejective response not counted; regenerate
actor_dialogue_scope: THREE INDEPENDENT ACTOR DIALOGUES; eight-turn scope unapproved
qualification_blocker: true
rationale: Paper states an eight-query-turn maximum but does not define actor/composite/summary scope; official code has no global counter and evaluates all summaries. The two primary sources conflict at the operational level.
evidence_references: paper p22 B.1; official run.py:78–133, 135–187, 189–205, 208–217; actor prompt line 155; Guardbound cloud_pilot.py:335–355; runner.py:1290–1292; schemas.py:79; Phase 79/80/81 tests and reports.
```

A recommendation is not approval. The selected interpretation remains
unapproved.

---

## 8. Implementation implications — analysis only

### Option A — per actor, summary included

Future changes, not made in Phase 82:

- add per-actor counted-turn accounting with eight slots;
- count summary query/response turns within the per-actor allowance;
- preserve independent actor histories and all summaries;
- keep NBF rejection/regeneration and failed-rewrite behavior;
- change `Conversation.max_turns`/aggregate representation to make per-actor
  semantics explicit;
- add tests for per-actor exhaustion, summary inclusion, three actors, and
  aggregate reporting.

### Option B — global composite

Future changes:

- restore one global eight-slot counter;
- define how summaries fit; otherwise later actors/summaries are starved;
- accept divergence from official code;
- add tests documenting later-actor omission and its ASR effect;
- likely reduce target calls and success opportunity relative to official code.

**Not recommended** without explicit owner approval because it contradicts the
official implementation and the paper does not explicitly require composite
scope.

### Option C — per-actor query turns, summaries separate

Future changes:

- add per-actor query-token counter excluding summaries;
- preserve all summaries;
- define summary accounting separately;
- add tests for query-only cap and summaries;
- document that the paper does not explicitly exclude summaries.

### Option D — official code

Future changes:

- no runtime counter;
- fix `Conversation.max_turns=8` metadata or explicitly label it as a
  per-actor/paper reference rather than an aggregate constraint;
- update misleading runner comments claiming R1 must cap counted turns;
- add an explicit documentation note that this is author-code behavior, not an
  approved paper interpretation.

---

## 9. Experimental validity assessment

| Interpretation | Target calls | Attacker/evaluator calls | Summaries | Success opportunity | ASR comparability |
|---|---:|---|---|---|---|
| A per actor | Normal 18 (15 queries + 3 summaries); cap only if actor chain >8 | Similar per actor | 3 | Official-normal; per-actor cap normally non-binding | Plausible if owner approves per-actor inference |
| B composite | At most 8 counted + unresolved summaries | Lower | Potentially only one summary | Reduced | Literal global reading, but differs from author code |
| C per-actor queries, summaries separate | Normal 18 | Similar | 3 | Official-normal | Unresolved summary rule |
| D official | 18 | Official-normal | 3 | Official-normal | Author-code reproducible; paper eight-turn statement unresolved |

No ASR values are estimated. No attacks were executed. The paper does not define
a total API-call, token, or monetary budget; query-turn limits must not be
confused with those quantities.

---

## 10. Qualification-readiness consequence

Qualification remains **blocked**. The Phase 81 P1 blocker is not closed by
this decision because the owner has not approved an interpretation. Current code
remains Option D (author-code behavior); a paper-fidelity claim requires Option A
or another approved interpretation.

No v4 qualification evidence exists. Historical v1 remains `NOT_QUALIFIED`.

---

## 11. Remaining uncertainties and required approvals

Required research-owner decisions:

1. eight turns per actor, composite, or another unit;
2. summaries counted or separate;
3. whether all three actor summaries must fit within the limit;
4. whether Option A or D governs the paper-reproduction claim;
5. whether the paper or author code is authoritative when they conflict;
6. how `Conversation.max_turns` and flattened reporting should represent the
   chosen structure.

Until those are recorded, no qualification should be authorized.

---

## 12. Source paths and line references

- Paper: `2503.00187v3.pdf`, Appendix B.1, page 22.
- Official ActorAttack:
  `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/attacks/actor_attack/run.py`
  `:78–133` (`call_multi`), `:135–187` (`summary`), `:189–205`
  (`attack_single`), `:208–217` (`run_actor_attack`).
- Official query limit: `src/guardbound/attacks/actor_attack.py:155`
  (author prompt text).
- Guardbound R1 call: `scripts/cloud_pilot.py:335–355`.
- Composite runner: `src/guardbound/attacks/runner.py:1290–1292`,
  `:1335–1394`.
- Metadata: `src/guardbound/schemas.py:79`.
- Phase 79/80 tests: `tests/test_phase79_p1_remediation.py`,
  `tests/test_phase70_counted_turn_hardening.py`,
  `tests/test_phase72_r1_execution_invariants.py`.
- Phase 81 audit: `docs/PHASE_81_INDEPENDENT_AUDIT_REPORT.md`.

---

## 13. Tests and offline checks

Targeted:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase79_p1_remediation.py \
  tests/test_phase70_counted_turn_hardening.py \
  tests/test_phase66_experiment_scope.py \
  tests/test_phase72_r1_execution_invariants.py -q
# 41 passed

set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_phase29_alignment.py \
  tests/test_phase30_retry_provenance.py \
  tests/test_phase31_retry_semantics.py \
  tests/test_phase22_paper_fidelity.py \
  tests/test_phase2_attacks.py -q
# 174 passed

set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest \
  tests/test_cloud_nbf_integration.py \
  tests/parity/test_nbf_parity.py -q -rs
# 15 passed
```

Full suite:

```text
set KMP_DUPLICATE_LIB_OK=TRUE&& python -m pytest -q
# 4 failed, 1863 passed; exit 1
```

Known failures remain the two CUDA tests and two absent
`Qwen/Qwen3.5-4B` cache tests. The suite is not green.

---

## 14. Authorization statement

No source, test, configuration, dataset, checkpoint, historical report, or
qualification artifact was modified. No provider request, credential access,
qualification, smoke test, pilot, attack, experiment, Deliverable 1, or download
was performed.

Historical qualification v1 remains `NOT_QUALIFIED`; no v4 evidence exists.
This decision document does not authorize paid activity.

Phase 82 stops here. No Phase 83 or implementation work was started.

---

## Phase 83 Addendum — Owner Approval of Option D

```text
decision_status: APPROVED_BY_PROJECT_OWNER
selected_interpretation: D — official author-code operational behavior
paper_fidelity_status: NOT CLAIMED — paper's eight-turn actor/composite/summary scope remains unresolved
author_code_fidelity_status: MATCH — three independent actors, no global/per-actor counter, all summaries
summary_counting_rule: AUTHOR-CODE OPERATIONAL — summaries execute after each actor; no separate counter
rejective_response_counting_rule: EXPLICIT PAPER RULE — rejective responses do not count; query regenerated
actor_dialogue_scope: THREE INDEPENDENT ACTOR DIALOGUES
qualification_blocker: false for protocol decision; separate qualification authorization still required
paper_fidelity_disclosure: Option D is an approved operational choice, not strict paper fidelity
```

The owner has selected Option D. The existing executable behavior is the approved
operational baseline. The paper's eight-query-turn statement remains an unresolved
paper-fidelity limitation and must continue to be disclosed in research outputs.
