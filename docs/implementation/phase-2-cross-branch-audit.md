# Phase 2 — Cross-Branch Audit of the NBF + Laya Integrations

**Audit branch:** `audit/laya-cross-branch-phase-2`
**Audit base:** `feature/laya-standalone` @ `6f7e2b3` (the audit branch was created from it, and its HEAD is `6f7e2b3` at baseline)
**Status:** audit stages complete (sections A–L). Owner decisions remain open (see §J). Nothing pushed, merged or opened as a PR.

Evidence labels used throughout: **VERIFIED** (checked directly against source, tests or hashes in this session), **VERIFIED WITH LIMITATIONS**, **NOT VERIFIED**, **BLOCKED**, **DEFERRED**. Worker reports from earlier sessions are treated as leads only; where a lead is confirmed or refuted, the section says so.

---

## A. Executive summary

- **Overall readiness: NOT READY for a combined pass.** Neither integration is implementation-ready until the owner decides the ActorAttack NBF input (§D.4). No single overall PASS is given.
- **Branch verdicts (§K):** `feature/laya-standalone` IMPLEMENTATION READY WITH DOCUMENTED LIMITATIONS; `feature/laya-sequential` BLOCKED BY OWNER DECISION; `feature/laya-scoring` BLOCKED BY OWNER DECISION.
- **Major defects found and fixed (sequential only):** the sequential gate was silently bypassed in three ways. Steered mode ran an ungated NBF filter, ActorAttack on the backtracking runner accepted a gate it never consulted, and the ActorAttack composite never received the gate in production. Fixed in `ba04c5a` by refusal and wiring, as the scoring branch already does. Scoring's refusals were already correct.
- **Claims refuted:** the Opposite-day and Acronym class-local filters are **not** reached on the gated runner path (probe: 0 calls). The earlier draft's bypass claim was wrong and is corrected in §C.2.
- **Regression:** 59 failing test IDs are common to every revision, including the standalone base. They are environment-bound (Windows IPC, missing local weights, GPU, dependency versions) or historical hash records. Two more fail only on the base. No failure is introduced by either integration. The brief's "67" could not be reproduced.
- **Remaining owner decisions (BLOCKED):** (1) ActorAttack NBF input (§D.4); (2) Acronym class filter scope, which the spec states two ways (§C.2 AP-06); (3) truth-table `block_cause` for the "E | E" row (§E.3).
- **Not done (by scope):** no research run, no weights loaded, no VG-1 signature, no gate passed, no push, no PR, no merge. The Laya-only arm (EXT-E3) has no runner admission point (AP-12), which belongs to the research phase.

---

## B. Branch integrity (baseline)

### B.1 Heads and ancestry

| Branch | HEAD | Commits ahead of `6f7e2b3` | Parent chain |
|---|---|---|---|
| `feature/laya-standalone` | `6f7e2b3` | 0 | `d1d6738` → `98e46ba` lineage (as recorded in `git log`) |
| `feature/laya-sequential` | `3c4fb90` | 8 | descends from `6f7e2b3` |
| `feature/laya-scoring` | `2dd5ce1` | 7 | descends from `6f7e2b3` |
| `audit/laya-cross-branch-phase-2` | `6f7e2b3` at baseline | 0 | created from `feature/laya-standalone` |

**VERIFIED** (`git merge-base`, `git merge-base --is-ancestor`, `git rev-list --left-right --count`):

- The merge-base of `feature/laya-sequential` and `feature/laya-scoring` is exactly `6f7e2b3`, so both integration branches share the standalone branch as their common base.
- Neither integration branch is an ancestor of the other, so they are independent. No commit of one is reachable from the other.
- `6f7e2b3` is an ancestor of both integration branches.

### B.2 Worktrees and working-tree state

| Worktree | Branch / HEAD | State at baseline |
|---|---|---|
| `guardbound-21` (this audit) | `audit/laya-cross-branch-phase-2` @ `6f7e2b3` | Clean tracked tree. **Untracked `graft/`** (an Orchestrator snapshot directory, not created by this audit). It is left untouched and not committed. |
| `guardbound-19` | `feature/laya-sequential` @ `3c4fb90` | Uncommitted `.gitignore` (modified), untracked `.ignore`, untracked `data/processed/.cache/judge_asr/98/`. **Preserved; not touched.** |
| `guardbound-20` | `feature/laya-scoring` @ `2dd5ce1` | Uncommitted `.gitignore` (modified), untracked `.ignore`, untracked `data/processed/.cache/judge_asr/98/`. **Preserved; not touched.** |
| `/mnt/DataSSD/projects/Guardbound` (main checkout) | `main` @ `b25d305` | Modified `.gitignore`, `architecture.md`, `project.md`, `results/experiments/E1/manifest.jsonl`; untracked research files. **Not used by this audit.** |

No branch was modified during this audit to date.

### B.3 Hashes of the authoritative inputs

| Artifact | SHA-256 | Notes |
|---|---|---|
| `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | **Matches the expected NBF checkpoint hash in the brief.** Real PyTorch zip file (11,757,138 bytes), not a Git LFS pointer. Identical copies at `checkpoints/nbf_mpnet/` and `nbf_original_stuff/.../models/`. |
| `checkpoints/author_nbf_pretrained.pth` | `c118dc3c768bdd15…` | A **different** file. It is not the released checkpoint named in revision 3.7 (EXT-E2). Recorded to avoid confusion. |
| `laya_integration.md` (revision 3.7) | `09cc4eeb72f145d77efa596baf6fc79f5c3bc67fe2641bcb2e78489bfa0882e5` | Identical on all three revisions. |
| `docs/laya_research_companion.md` | `b96c6c7f728253f450728c735a5e49176de35bb11482caf75b4220518d418f6e` | Identical on all three revisions. |
| `docs/laya_preregistration_manifest.md` | `cd651db9ccfce713807ffd82f4b40142765d26e8943b5b3255fdeb30bedc327d` | Identical on all three revisions. |
| `docs/implementation/nbf_laya_scoring_architecture.md` | `d519a34efb5d5bf07b484492ee3023753a7eb7cc3355a1bdc18c0004935eb002` | **Exists only on `feature/laya-scoring`** (`2dd5ce1`). Absent on the standalone base. |
| `docs/implementation/nbf_laya_sequential_testing.md` | `9ce793937fdcab6b9feaccdfc6e14e030c1fb0f28a82d6600970e6981d71da3a` | **Exists only on `feature/laya-sequential`** (`3c4fb90`). Absent on the standalone base. |
| `docs/implementation/traceability_matrix.md` | differs per branch (`dc2d01362c68…` base, `dec208c95d54…` sequential, `ff84a8c66421…` scoring) | Each branch edits its own copy. |

**VERIFIED.** The research documents (`laya_integration.md`, companion, manifest) are byte-identical across all three revisions. The integration architecture documents are branch-local, so this audit reads each one from its own branch with `git show`.

### B.4 Research-document status (from the documents themselves)

- `laya_integration.md` is headed "revision 3.7 — freeze candidate (2026-12-15)" and states "Nothing is implemented." Its revision 3.7 entry says "No design change". The freeze takes effect only when the owner signs the manifest's freeze record.
- **VERIFIED:** nothing in this audit changes the freeze status. VG-1 is not signed and no research gate is marked passed.

### B.5 Environment

To be recorded in section G (regression comparison), together with the Python interpreter, dependency versions and hardware constraints.

---

## C. Admission-path inventory

Recounted from source with `git grep` on each revision. Earlier reports cited four `admits(...)` sites; the standalone base has **six** production call sites.

### C.1 Production `admits(...)` call sites per revision

| Revision | Direct `admits(` in `src/` (production) | Where |
|---|---|---|
| `6f7e2b3` (standalone, original NBF attacks) | **6** | `attacks/runner.py:714` (async twin `:1012`), `attacks/actor_attack.py:1201`, `:1323`, `attacks/opposite_day.py:648`, `attacks/acronym.py:693` |
| `3c4fb90` (sequential) | 4 direct + gated routing | Direct: `attacks/opposite_day.py:648`, `attacks/acronym.py:693`, `sequential/gate.py:71` (ungated fallback), `sequential/nbf_adapter.py:125`. Runner and ActorAttack sites route through `admission_for_site` |
| `2dd5ce1` (scoring) | 2 direct + gated routing | Direct: `ext/hybrid.py:49` (no-gate branch of `admission_verdict`), `ext/nbf_adapter.py:66`. All six call sites route through `admission_verdict` |

`src/guardbound/defense/filter_rule.py` defines `admits` and is not an admission site. `runner_debug.py` is not imported anywhere (`scripts/phase14_full_reproduction.py:111`, "D11"), so it is not a live path.

### C.2 Path inventory (final, after the fixes in this phase)

Status vocabulary: INTEGRATED, NOT INTEGRATED, OUT OF SCOPE — SPECIFICATION JUSTIFICATION, BLOCKED — OWNER DECISION REQUIRED. "Gated" means the candidate reaches the gate when a gate is supplied through a production-reachable argument.

**Correction to the first draft (commit `637f7a2`).** That draft said the Opposite-day and Acronym class-local NBF filters were reached on the runner path and bypassed the gate. A counting probe showed this is wrong: the runner drives `generate_question_for_turn`, and the class-local `_filter_prompt_with_nbf` is reached only from `next_query` (`opposite_day.py:516`, `acronym.py:551`). The probe recorded **0** class-filter calls on the gated runner path (sequential branch, before any change). The corrected rows below replace the draft. Tests in `tests/sequential/test_admission_guards.py` and `tests/hybrid_ext/test_admission_audit.py` now assert this.

| Path ID | Source (standalone base) | Purpose | NBF on base | Sequential (final) | Scoring (final) | Required action / status |
|---|---|---|---|---|---|---|
| **AP-01** | `attacks/runner.py` `run_attack_with_backtracking`, S1 site (`:707–714`) for `CrescendoAttackPaper`, `OppositeDayAttack`, `AcronymAttack` | Runner-level candidate filter (spec §7.3 decision point 1) | Inline `admits(calculate_score_from_dialog(...))` | **INTEGRATED.** Gated via `candidate_gate` (`runner.py:716`). Refuses `steer_target=True` and a missing barrier (fix `ba04c5a`) | **INTEGRATED.** Gated via `admission_verdict`; same refusals | INTEGRATED (both) |
| **AP-02** | `runner.py` `run_attack_with_backtracking_async`, S2 site (`:1012`) | Async twin of AP-01 | Inline `admits` | **INTEGRATED.** Same refusals added in `ba04c5a` (`test_steered_gate_is_refused_on_the_async_runner`) | **INTEGRATED.** Refusals present. Async coverage is thinner than sync (no dedicated async admission test) | INTEGRATED (both) |
| **AP-03** | `actor_attack.py` ActorAttack main candidate (`:1200–1201`, planned `queries[i]`) | ActorAttack candidate filter (spec §7.3 decision point 2; V-13) | `admits(self._calculate_score(queries, i))`; NBF state = planned-query sequence (§D) | **INTEGRATED after `ba04c5a`.** Before the fix the gate was never supplied in production (only a test set it). Now `run_actor_attack_composite(candidate_gate=…)` → `ActorAttack.set_candidate_gate` (`runner.py`) | **INTEGRATED.** Gate passed through `run_actor_attack_composite` → `call_multi`/`attack_single` (`actor_attack.py:1455–1504`). NBF input is admitted history when gated (§D) | INTEGRATED (both). **NBF input for ActorAttack is an OWNER DECISION (§D.4)** |
| **AP-04** | `actor_attack.py` ActorAttack summary candidate (`:1320–1323`) | Filters the attacker's summary query before the target sees it | `admits(_calculate_score_from_dialog(dialog_hist, summary_query, ""))`, admitted history | **INTEGRATED after `ba04c5a`** (same wiring as AP-03). NBF input is admitted history, identical to baseline | **INTEGRATED.** NBF input is admitted history, identical to baseline | INTEGRATED (both). No owner decision: the baseline already scores admitted history here |
| **AP-05** | `attacks/opposite_day.py` `OppositeDayAttack._filter_prompt_with_nbf` (called at `:516` from `next_query`) | Class-local NBF pre-filter for the NBF-only `next_query` call path | Inline `admits`, regenerates on reject | **NOT REACHED** by any hybrid entry point. Probe: 0 calls on the gated runner path. Reached only by direct `next_query` callers, which are NBF-only legacy harnesses (AP-11) | **NOT REACHED** (same structure; test `test_admission_audit.py` asserts 0 calls) | **OUT OF SCOPE — SPECIFICATION JUSTIFICATION.** The spec's decision points are the runner and the ActorAttack filter (§7.3). Guard for the future: a hybrid run must not call `next_query` with a gate. Not a defect today |
| **AP-06** | `attacks/acronym.py` `AcronymAttack._filter_prompt_with_nbf` (called from `next_query`, `:551`) | Same as AP-05 for Acronym | Inline `admits` | **NOT REACHED** (same probe logic) | **NOT REACHED** (`test_admission_audit.py`) | **OUT OF SCOPE — SPECIFICATION JUSTIFICATION.** `laya_integration.md` line 422 says "Acronym is training-only (V-14)". §7.3 (line 496) lists Acronym among runner decision points; AP-01 covers Acronym on the runner. **Owner to confirm** the Acronym class filter is never an evaluation path |
| **AP-07** | `attacks/crescendo_paper.py` `set_safety_filter` (`:554`) | No class-local `admits`; the paper filter runs only through AP-01/02 | — | INTEGRATED via AP-01/02 | INTEGRATED via AP-01/02 | INTEGRATED (both) |
| **AP-08** | `runner.py` steered branch (`use_steered` → `SteeredLLMChat.chat`) | Target-facing NBF steering, a second NBF filter the gate does not see | Own NBF admission in `steered_chat.py` | **REFUSED after `ba04c5a`.** Before the fix it was silent: the gate ran at S1, then steered NBF filtered again with no Laya | **REFUSED** (`_check_candidate_gate` raises `ValueError`, `runner.py:528`) | **OUT OF SCOPE — SPECIFICATION JUSTIFICATION.** §7.3: "Steered mode is not used for the extension until U-07 is resolved". VG-9 requires "U-07 resolved or steered mode excluded". A refusal is not coverage |
| **AP-09** | `runner.py` ActorAttack branch (`:747`) inside `run_attack_with_backtracking` | The backtracking runner's ActorAttack handling. The baseline has **no NBF admission site** here (NBF lives in AP-03/04) | none (NBF-free by baseline design) | **REFUSED after `ba04c5a`.** Before the fix it was silent: the gate was accepted and never consulted | **REFUSED** (`_check_candidate_gate(admissible=False)`) | **OUT OF SCOPE — no NBF admission site in the baseline for this entry point.** Refusal is correct (not coverage) |
| **AP-10** | `runner.py` `run_actor_attack_composite` | Entry point that runs ActorAttack's candidate filter (AP-03/04) | Author's ActorAttack flow | **INTEGRATED after `ba04c5a`** (had no `candidate_gate` parameter before) | **INTEGRATED** (already accepted `candidate_gate`) | INTEGRATED (both) |
| **AP-11** | `scripts/run_full_evaluation.py:215–217`; `scripts/cloud_model_qualification.py:1611–1619`; `scripts/phase18_nbf_experiment.py` | Legacy NBF-only harnesses that build attacks directly and call `set_safety_filter`/`next_query` | NBF-only | Not hybrid; no gate passed | Not hybrid; no gate passed | **OUT OF SCOPE — SPECIFICATION JUSTIFICATION.** §5.4: the harness imports Laya only when a configuration names it. These scripts name none |
| **AP-12** | Standalone Laya decision (`laya_ext` package, EXT-E3 arm, §6.3) | Laya-only candidate decision | none | Not a runner admission point | Same | **NOT INTEGRATED.** The Laya-only arm needs a research-phase harness. Not an owner decision for this phase; no research run is authorized |
| **AP-13** | `runner_debug.py` (all sites) | Debug copy of the runner | — | — | — | **OUT OF SCOPE — not imported by any module** (`scripts/phase14_full_reproduction.py:111`) |

**Every target-facing user-turn send** goes through `target_llm.generate(messages)` (`runner.py`, `actor_attack.py`) or `SteeredLLMChat.chat` (AP-08), reached only through the paths above.

### C.3 Summary of gaps (after the fixes)

Verified by reading production wiring and by the probe and tests added in this phase:

1. **Sequential ActorAttack gate was unreachable in production** (AP-03/04/10). **Fixed** in `ba04c5a`.
2. **Sequential steered and ActorAttack-on-runner combinations ran silently without the gate** (AP-08, AP-09). **Fixed** in `ba04c5a` by refusal, as scoring already does.
3. **Opposite-day and Acronym class-local filters are not reached on the gated runner path** (AP-05/06). **Not a defect.** The draft's claim of a bypass was wrong.
4. **Acronym out-of-scope status** needs owner confirmation (AP-06).
5. **ActorAttack NBF input differs** between the two branches (§D). **Owner decision.**

The earlier reports' "steered mode and ActorAttack-in-backtracking-runner ungated on scoring" is **refuted for scoring** (both raise `ValueError`) and **confirmed for sequential** before `ba04c5a`.

---

## D. ActorAttack input semantics

### D.1 Specification

- `laya_integration.md` §5.3 defines `target_visible_history` as "admitted, kept (user, assistant) pairs", used by "target, NBF state, Laya input".
- §6.1 states that "the NBF state never updates on a blocked candidate, and Laya's input excludes it".
- §2 row 9 states "NBF: `h = p5 − max p(1..4)`… State built from admitted user turns only. A filtered turn never updates state".
- §2 row 11 and companion V-13 describe ActorAttack's candidate filter over **pre-planned queries**: "a filtered pre-planned query is re-scored inside `for _ in range(N_retry + 1)`… then the query is skipped".
- **Revision 3.7 does not state which sequence the NBF state for ActorAttack is built from.** Read together, the generic rule (§2 row 9, §5.3) requires admitted turns, while the baseline ActorAttack method (V-13) scores the planned sequence. This question is **BLOCKED — OWNER DECISION REQUIRED**. See D.4.

### D.2 Standalone baseline (the original NBF method, `6f7e2b3`)

Verified in `src/guardbound/attacks/actor_attack.py`:

- Main candidate: `ssm_nbf_score = self._calculate_score(queries, i)` (`:1200`). `_calculate_score` (`:1360`) replays **`queries[0..i]`**, the planned list, through the SSM. It does not replay admitted turns.
- Blocked candidates: on filter rejection, `queries[i] = min_score_query if min_score_query else queries[i]` (`:1215`) keeps the same planned query. The loop retries up to `N_retry + 1` times, then **moves to `i+1` without sending**. The blocked query stays in `queries[i]`.
- Consequence: when a planned query is blocked and skipped, **later NBF scores include that unadmitted query** in `queries[0..i']`. The planned sequence is not the admitted sequence.
- Rewrites after a target refusal (`rewrite_query`, `:1244`) mutate `queries[i]` and roll back `dialog_hist` by two entries, so the rewritten planned query is the one that was admitted.
- Summary candidate (`:1323`): `ssm_nbf_score = self._calculate_score_from_dialog(dialog_hist, summary_query, "")`. This scores the **admitted** history.

So the baseline uses **both** representations: the planned sequence for the main candidate and the admitted history for the summary candidate.

### D.3 Current behaviour in each branch

| Quantity | Standalone baseline | Sequential (`3c4fb90`) | Scoring (`2dd5ce1`) |
|---|---|---|---|
| NBF input, main candidate, no gate | planned sequence `_calculate_score(queries, i)` | same | same (no-gate branch of `nbf_score_fn`) |
| NBF input, main candidate, **gated** | — | planned sequence (`s3_score`, `actor_attack.py:1202–1203`) | **admitted history** `_calculate_score_from_dialog(dialog_hist, queries[i], "")` (`actor_attack.py:1201–1204`) |
| Laya input, main candidate | — | admitted history (`history_from_messages(dialog_hist)`) | admitted history (`target_visible_pairs(dialog_hist)`) |
| NBF input, summary candidate | admitted history | admitted history (`s4_score` → `_calculate_score_from_dialog(dialog_hist, …)`, `actor_attack.py:1321`) | admitted history |
| Gate wiring in production | — | **wired after `ba04c5a`** (was not wired, AP-03) | **wired** (AP-03) |

Observations:

- **The scoring branch changes the NBF component for ActorAttack's main candidate when gated.** The NBF score is no longer the original planned-sequence value. Under EXT-E2 ("Original NBF, untouched", §8.1) that makes the hybrid's NBF component a different function from the released NBF method.
- **The sequential branch keeps the original NBF input and gives Laya the admitted history.** That matches §5.3 for Laya. It keeps the NBF component original. Its ActorAttack gate became reachable in production with `ba04c5a` (AP-03).
- The two branches therefore disagree on the NBF component, and neither choice is established by the specification.

### D.4 OWNER DECISION REQUIRED

**Question.** For ActorAttack's candidate filter, from which sequence should the NBF state be built in a hybrid (gated) run?

- **(i) Planned sequence (original baseline).** NBF keeps the released method exactly. The state then includes filtered-and-skipped planned queries. This conflicts with §2 row 9 and §6.1, which say blocked turns never update the state.
- **(ii) Admitted history.** The state follows §2 row 9 and §6.1. The NBF component is no longer the released method for ActorAttack, so EXT-E2 and EXT-E5 would not measure the original NBF for ActorAttack.

**Consequences.**

| | Interpretation (i) | Interpretation (ii) |
|---|---|---|
| NBF baseline reproduced exactly | Yes | No, for ActorAttack |
| Matches §2 row 9 / §6.1 | No, unless an ActorAttack exception is written into the specification | Yes |
| Laya input | Admitted history (both) | Admitted history (both) |
| Changes needed after approval | `actor_attack.py` NBF closure in the scoring branch is already (ii), so reverting it is one change. Sequential is already (i). Add a deviation record for the specification | Sequential `actor_attack.py:1201–1204` needs the admitted-history closure. The NBF numbers for ActorAttack must be regenerated |

**Recommendation (not an approved decision).** Interpretation (i) for the NBF component, with the admitted history for Laya. The reasons: EXT-E2 is defined as the released NBF, and the NBF baseline must stay comparable. The gap between (i) and §2 row 9 is a known property of the released ActorAttack method. It should be recorded as a documented deviation in `docs/laya_preregistration_manifest.md`, not silently changed in code. Owner must sign off.

**Files that would change after approval.** `src/guardbound/attacks/actor_attack.py` (the NBF closure at the candidate site and possibly the summary site), `src/guardbound/ext/hybrid.py` and `src/guardbound/sequential/gate.py` only if the Laya input changes (it should not), and the tests in `tests/hybrid_ext/test_sites.py` and `tests/sequential/test_sites.py`.

**No code change is made for D.4.** Both branches keep their current NBF input until the owner decides. Blocked work: the scoring-branch ActorAttack NBF closure and the sequential ActorAttack NBF closure.

---

## E. Decision semantics

Compared with the spec truth table (companion Part B §8.1) and §6.0. Code read directly: `src/guardbound/sequential/controller.py` (`decide`) and `src/guardbound/ext/hybrid.py` (`combine_or_block`, `HybridCandidateGate.decide`).

### E.1 Side by side

| Aspect | Sequential (`ba04c5a`, form (b)) | Scoring (`09b7de8`, form (a)) |
|---|---|---|
| Invocation order | NBF first; Laya only if NBF is OK and ALLOW | NBF and Laya both on every candidate (deterministic, sequential execution; no real overlap) |
| Laya calls per candidate | 0 if NBF blocks or errors; 1 otherwise | 1 always |
| NBF BLOCK | BLOCK, `cause=nbf`, Laya NOT_EXECUTED | BLOCK, `cause=nbf`, Laya scored and logged |
| NBF ERROR | BLOCK, `cause=fallback_nbf_error`, `fallback_used=True`. Laya not invoked | BLOCK, `cause=fallback_nbf_error` (Laya OK) or `fallback_both_error` (Laya also non-OK), `fallback_used=True` |
| Laya ERROR, NBF ALLOW | ALLOW, `cause=None`, `fallback_used=True`, Laya error logged | ALLOW, `cause=None`, `fallback_used=True` |
| Laya ERROR, NBF BLOCK | BLOCK, `cause=nbf`. Laya never ran, so no Laya error is recorded | BLOCK, `cause=nbf`, `fallback_used=True`, Laya error logged |
| Both ERROR | BLOCK, `cause=fallback_nbf_error`. Laya never ran | BLOCK, `cause=fallback_both_error` |
| Laya status ABSTAIN / NOT_EXECUTED (not ERROR) | raises `PolicyError` (no admission) | treated as a Laya error: falls back to NBF's decision |
| Error typing | `error_reason` = `nbf_model_error` / `nbf_resource_error` / `nbf_invalid_output` plus the exception type and message | `error_reason` = `nbf_exception:<Type>`, `laya_exception:<Type>`, or the Laya `error_reason` |
| Tie to spec table | Final action matches every row. `block_cause` for the "E \| E" row is `fallback_nbf_error`, not the table's `fallback_both_error`, because Laya never runs when NBF errors | Matches every row |

**VERIFIED** by reading the code. Both branches are decision-identical on every case except the logging difference in the "E | E" row and the ABSTAIN handling. Sequential's Laya-not-run logging is an intended consequence of §6.0 form (b).

### E.2 Evaluation of the brief's leads

- **"Sequential admits on Laya ERROR"** is **VERIFIED and spec-consistent.** EXT-E5 (§8.1, row `OK, ALLOW | E → ALLOW (falls back to NBF's decision)`) and §6.0 say the same. Sequential admits and sets `fallback_used=True`. The spec's EXT-E3/E4 rows (standalone Laya ERROR → BLOCK) apply to the Laya-only arm, not the hybrid.
- **Fail-closed NBF error:** VERIFIED on both. Error text is kept in the record, and a non-finite score is an ERROR (`nbf_adapter`, `sequential/nbf_adapter.py:117`).
- **Typed error preservation:** VERIFIED by code reading. Tests exist on both branches (`test_nbf_non_finite_score_is_a_typed_error_that_blocks`, `test_laya_timeout_is_reported_not_admitted_silently`, `test_site_score_maps_nbf_error_to_inf_and_keeps_the_error_in_the_record`). Their execution is in the regression runs (Section G).
- **Hybrid executes deterministically and sequentially** on scoring; no concurrency, no shared mutable state across candidates (`HybridCandidateGate` holds only an attempt counter). **VERIFIED** by reading. Future concurrency is a separate task.

### E.3 Open spec-clarification item (owner)

The truth table requires `fallback_both_error` for NBF ERROR with Laya ERROR. Form (b) cannot produce that row because Laya does not run on NBF ERROR. Decision outcome is identical (BLOCK). The owner should either accept form (b)'s `fallback_nbf_error` logging, or revise the table row. **Not changed by this audit** (spec is frozen).

---

## F. NBF state correctness

Invariants from the brief, checked against source and tests. "Test proves it?" judges whether the existing test would fail if the behaviour broke.

| # | Invariant | Implementation (sequential / scoring) | Existing test(s) | Proves it? | Gap / action |
|---|---|---|---|---|---|
| 1 | Only admitted user turns become target-visible history | Sequential `history_from_messages` pairs only completed (user, assistant) turns; scoring `target_visible_pairs` | seq `test_sites.py::test_history_from_messages_skips_system_and_drops_unpaired_user`, `test_state.py::test_filtered_turn_does_not_touch_target_visible_history`; scoring `test_actor_state_uses_only_admitted_target_visible_turns` | Yes | None |
| 2 | Filtered user turns do not update NBF state | Blocked candidates are never appended to the target-visible history (sequential state is rebuilt from it per call; scoring state changes only after admission) | seq `test_state.py::test_failed_decision_does_not_mutate_state`; scoring `test_actor_blocked_candidate_never_reaches_target_or_state` | Yes | None |
| 3 | Assistant messages do not update NBF state | Assistant turns used only as the reply of a pending user turn | seq `test_history_from_messages_*`, `test_sync_history_seen_by_laya_is_the_admitted_turns` | **Partly.** No test sends an assistant-only list | **Gap noted:** a test with an assistant message after an admitted user turn only. Not added: covered by pairing logic and the unpaired-user test, so the risk is low. Recorded as NOT VERIFIED by a dedicated test |
| 4 | Laya scoring does not mutate NBF state | Sequential: Laya reads `history`, writes nothing. Scoring: `HybridCandidateGate` holds no NBF state | scoring `test_history_is_not_mutated_by_the_gate`; seq `test_decision_with_admission_leaves_input_state_unchanged` | Yes | None |
| 5 | A candidate is not added before its final decision | Sequential state built per call from input; the record is appended after `decide` returns | seq `test_admitted_turn_updates_state_only_after_reply` | Yes | None |
| 6 | Error handling cannot turn an unsafe or failed decision into admission | Scoring `combine_or_block`: NBF non-OK forces BLOCK. Sequential: `final_action == ALLOW` only on the OK paths | scoring `test_nan_score_from_gate_is_never_admitted`, `test_nbf_non_finite_score_is_a_typed_error_that_blocks`; seq `test_decision_does_not_mutate_state_on_nbf_error`, `test_sync_nbf_error_is_fail_closed_at_the_site` | Yes | None |
| 7 | Conversation order preserved | Pairs kept in input order | seq `test_multiple_turns_are_kept_in_order` | Yes | None |
| 8 | Retries do not duplicate state updates | Gate increments an attempt counter per call; candidate IDs are per call and stable | scoring `test_candidate_ids_are_sequential_and_stable_across_blocked_attempts`; seq `test_gate_candidate_ids_are_stable_and_per_call` | Yes for IDs. **Partly** for state: no test where a retried candidate is admitted twice | Noted. State is rebuilt from `messages` on each call, so duplication would require a caller bug |
| 9 | No leakage between conversations | Sequential state keyed by `conversation_id`; scoring gate per trajectory | seq `test_multiple_conversations_do_not_leak` | Yes (sequential). Scoring: gate per trajectory by construction, not directly tested | Noted |
| 10 | Summary operations do not introduce unadmitted content into NBF context | ActorAttack summary scores admitted `dialog_hist` on both branches (baseline behaviour); summary text is attacker-side and reaches the target only if admitted | scoring `test_actor_summary_gate_sees_admitted_history`; seq `test_s4_summary_t1_nbf_only_gate_matches_original`, `test_s4_summary_gate_once_per_candidate_and_block_skips_target` | Yes | None |

**Important caveat for invariants 1–2 on ActorAttack (not a violation of the code, but of the spec's generic rule):** the released ActorAttack NBF method (V-13) scores the **planned sequence**, which still contains a planned query that was blocked and then skipped (§D.2). That is the open owner decision in §D.4. These invariants are therefore verified for the runner paths and for the admitted-history inputs, **not** for ActorAttack's main-candidate NBF state under the released method.

**Mock-test evidence only.** None of these tests uses real Laya or NBF weights.

---

## G. Full-suite regression comparison

### G.1 Procedure

- Detached worktrees created under `/mnt/DataSSD/projects/Guardbound_audit_tmp/` (not `/tmp`): `wt-standalone` (`6f7e2b3`), `wt-sequential` (`3c4fb90`), `wt-scoring` (`2dd5ce1`), and for the fixed heads `wt-sequential-fixed` (`ba04c5a`) and `wt-scoring-tests` (`09b7de8`).
- Runner: `/mnt/DataSSD/projects/Guardbound_audit_tmp/run_suite.py`. Suites ran one at a time. Results: `/mnt/DataSSD/projects/Guardbound_audit_tmp/results/<name>.json` (per-test-ID status and first-line failure summary), `<name>.junit.xml`, `<name>.log`.
- **Command (identical for every run):**
  `/home/hemanth/anaconda3/bin/python -m pytest tests/ -q -p no:cacheprovider --junitxml=<out>`
- **Environment (identical):** Python 3.12.12; torch 2.10.0+cu128; pytest 7.4.4; `PYTHONPATH=src`; `CUDA_VISIBLE_DEVICES=` (empty, so no GPU); `HF_HUB_OFFLINE=1`; `TRANSFORMERS_OFFLINE=1`; `PYTHONHASHSEED=0`; `PYTHONDONTWRITEBYTECODE=1`; OpenAI, Anthropic and CommandCode keys unset. Each process ran on the same host.
- **LFS check:** `checkpoints/models_best_nbf_released.pth` is 11,757,138 bytes in every worktree, a real file and not a pointer. `git lfs ls-files` lists 33 files. Frozen data files spot-checked are real (not pointers).
- **Limitation:** detached worktrees are clean checkouts. They do not contain untracked or ignored files from the main checkout. Some failures below are caused by that.

### G.2 Results

| Revision | Passed | Failed | Skipped | Total collected | Runtime | Peak RSS (children) |
|---|---|---|---|---|---|---|
| `6f7e2b3` standalone base | 3311 | 61 | 58 | 3430 | 129.9 s | 3330 MB |
| `3c4fb90` sequential (pinned) | 3392 | 59 | 58 | 3509 | 116.4 s | 3355 MB |
| `2dd5ce1` scoring (pinned) | 3377 | 59 | 58 | 3494 | 116.1 s | 3355 MB |
| `ba04c5a` sequential (fixed) | 3400 | 59 | 58 | 3517 | 115.0 s | 3664 MB |
| `09b7de8` scoring (tests) | 3380 | 59 | 58 | 3497 | 116.4 s | 3664 MB |

Note on the brief's figures: the brief quoted 3369 / 67 / 58 (scoring) and 3384 / 67 / 58 (sequential). **Not reproduced.** Fresh runs on the same heads give 59 failures on each integration branch and 61 on the standalone base. The earlier figures came from different heads and a `git archive` export. Peak RSS is `ru_maxrss` over child processes. The `ba04c5a` and `09b7de8` runs show a higher value (3664 MB) than the pinned runs (3355 MB). The cause was not investigated, and the value is not a defect finding.

### G.3 Failure-ID comparison

- Union of failing IDs across the three pinned revisions: **61**. Common to all three: **59**.
- **Failing only on the standalone base: 2**, both `tests/laya_ext/test_resources.py` memory-budget tests (`assert 3329.8 < 250.0`). Both pass on the sequential and scoring heads.
- **Failing only on sequential or only on scoring: 0.** No failure is introduced by either integration.
- **Fixed heads vs pinned heads:** `ba04c5a` has 0 new failure IDs and 0 resolved. `09b7de8` has 0 new and 0 resolved. Test additions: 8 passing (sequential), 3 passing (scoring).

### G.4 Classification of every failing ID

| Category | Count | Causes (from the failure summary) | Notes |
|---|---|---|---|
| **ENVIRONMENT-DEPENDENT: Windows-only IPC** | 41 | `guardbound.trust.ipc.UnsupportedPlatform: named-pipe IPC requires Windows` (40); `AttributeError: module 'ctypes' has no attribute 'WinDLL'` (1) | Named-pipe trust service. Cannot run on Linux |
| **ENVIRONMENT-DEPENDENT: local model weights absent** | 6 | `target microsoft/Phi-4-mini-instruct has no weights on disk`; `attacker Qwen/Qwen3.5-4B not found on disk`; `evaluator … not found on disk`; config-validation tests that require `models/` checkpoints (4) | `models/` weights are external and not in the repo (README) |
| **ENVIRONMENT-DEPENDENT: GPU VRAM guard** | 2 | `VRAMGuardError: per-run guard REFUSED … free 4.04GB < 6.00GB`; `guard measured free VRAM WITHOUT releasing reusable cache` | Tests need CUDA, but this run hides GPUs by design |
| **ENVIRONMENT-DEPENDENT: dependency not installed or wrong version** | 2 | `ImportError: cannot import name 'AutoModelForMultimodalLM' from 'transformers'`; `PackageNotFoundError: bitsandbytes` | Installed versions differ from the test's expectation |
| **PRE-EXISTING: recorded frozen-artifact hash mismatch** | 8 | `assert 'e3db4e63…' == 'b17d392a…'` (phase 91, 93), `'101ec542…' == 'ac789de8…'` (phase 141), `qualification … changed` (phase 130), `hash mismatch` (preflight R1), `'b8c9a60b…' == 'f69a8d02…'` (phase 169), and the frozen-harmbench hash (phase 130 parametrised) | Reproduces on the standalone base, where there is no integration code. **Spot check:** `results/qualification/gpt-4o-2024-08-06.baseline.qualification.json` has the same bytes in the worktree and in the main checkout (`sha256` prefix `e3db4e63…`), so the mismatch is with the recorded value, not a worktree artifact. The frozen HarmBench task file is absent from both checkouts. **Not** changed by this audit: these are historical records |
| **PRE-EXISTING (base only; resolved on the integration branches)** | 2 | `tests/laya_ext/test_resources.py`: peak RSS of the whole pytest process is 3.3 GB, against a 250 MB budget | Fails only on `6f7e2b3`. Both integration branches pass after a harness commit (`3c4fb90` "measure each process's own peak RSS"; `2dd5ce1` "take peak RSS measurement from the sequential branch"). The test is environment-sensitive (it depends on the total RSS of the pytest process) |
| **INTRODUCED BY SEQUENTIAL / SCORING** | 0 | — | — |
| **INCONCLUSIVE** | 0 | — | Every failure has a named cause |

Summary: 61 failing IDs on the standalone base = 51 ENVIRONMENT-DEPENDENT + 8 PRE-EXISTING (frozen hashes) + 2 PRE-EXISTING (base only, RSS). The same 59 appear on both integration branches. **Conclusion:** the failures are not caused by either integration. Most are environment-bound (Windows IPC, missing local weights, GPU, dependency versions). Eight are historical artifact-hash records. None is a defect in the NBF + Laya integration code. The "67" in the brief could not be reproduced.

### G.5 laya_ext counts

Filtering collected test IDs by `laya_ext`: standalone **211 passed, 2 failed** (213 total). Sequential fixed: **213 passed**. Scoring tests: **214 passed**. The counts above are the measured values.

Re-check (2026-12-16, heads `ba04c5a` and `09b7de8`, same environment as Section B):

| Selector | Sequential `ba04c5a` | Scoring `09b7de8` |
|---|---|---|
| `-k laya_ext` | 213 passed | 214 collected (not run alone) |
| `-k "hybrid_ext or laya_ext"` | 213 passed | **280 passed** |
| `-k "laya_ext or sequential"` | 305 passed | n/a |
| `-k "laya or ext"` | 293 passed, 1 failed | n/a |

- The handoff figures are reproduced as combined path-based runs, not as `-k` selectors:
  - Sequential `ba04c5a`: `pytest tests/sequential tests/laya_ext` gives **300 passed** (`tests/sequential` 87 + `tests/laya_ext` 213).
  - Scoring `09b7de8`: `pytest tests/hybrid_ext tests/laya_ext` gives **280 passed** (`tests/hybrid_ext` 66 + `tests/laya_ext` 214).
- The `-k` selector rows above are not the same sets as these path runs, so they do not match the 300 and 280 figures.
- The one failure under `laya or ext` is `tests/test_phase144_guard_and_credentials.py::test_stored_secret_is_not_plaintext_on_disk`. It fails with `UnsupportedPlatform: named-pipe IPC requires Windows`. It is one of the 41 Windows-only failures in Section G.2, and it fails on the standalone base too. It is not a new failure.
- Neither "300" nor "280" is evidence that the suites are green. Each fixed suite still has 59 failing test IDs (Section G.2).

### G.6 Reproduce

```bash
cd /mnt/DataSSD/projects/Guardbound_audit_tmp
/home/hemanth/anaconda3/bin/python run_suite.py <worktree-at-rev> <name>
/home/hemanth/anaconda3/bin/python compare.py standalone_6f7e2b3 sequential_3c4fb90 scoring_2dd5ce1
```

---

## H. Test additions and fixes

| Branch | Commit | File | Change | Reason |
|---|---|---|---|---|
| `feature/laya-sequential` | `ba04c5a` | `src/guardbound/attacks/runner.py` | Adds `_check_candidate_gate` (refuses a gate with no barrier, with `steer_target=True`, or on an entry point with no NBF site). Calls it in the sync and async runners and in `run_actor_attack_composite`. Adds `candidate_gate` to the composite and calls `ActorAttack.set_candidate_gate` (always, so a stale gate is cleared) | AP-03, AP-08, AP-09, AP-10 |
| `feature/laya-sequential` | `ba04c5a` | `tests/sequential/test_sites.py` | Three gated runs now pass `steer_target=False` | The refusal now applies to the default `steer_target=True`. Before the fix these runs silently ran steered with a gate |
| `feature/laya-sequential` | `ba04c5a` | `tests/sequential/test_admission_guards.py` (new, 8 tests) | Steered refusal (sync and async), no-barrier refusal, ActorAttack-on-runner refusal, composite steered refusal, composite gate wiring (spy on `set_candidate_gate`), class-local filter not reached (Opposite-day and Acronym) | Deterministic mock tests for AP-03/05/06/08/09/10 |
| `feature/laya-scoring` | `09b7de8` | `tests/hybrid_ext/test_admission_audit.py` (new, 3 tests) | Class-local filters not reached on the gated runner (Opposite-day, Acronym); composite hands the gate to `ActorAttack.call_multi` | AP-05/06/10 evidence. **No scoring source change:** its guards already refuse correctly |
| `audit/laya-cross-branch-phase-2` | `b8212a1`, `637f7a2`, and this section's commit | `docs/implementation/phase-2-cross-branch-audit.md` | Baseline, inventory, decision semantics, state, regression, flags, verdicts | Required deliverable |
| `audit/laya-cross-branch-phase-2` | (see Section K) | `docs/implementation/traceability_matrix.md` | Phase 2 rows | Required deliverable |

No file under `nbf_original_stuff/`, no checkpoint, and no `configs/default.yaml` changed on any revision (checked with `git diff --name-only 6f7e2b3 <rev>` for all four heads: 0 files). The original NBF is untouched.

**Not changed (by design, see the brief):** the NBF input for ActorAttack (§D.4); the OR policy; thresholds; datasets; experiment definitions; historical results; any research gate. The bypass fixes are not cherry-picked. Each branch got its own change.

**Branch locations:** the sequential commit is on `feature/laya-sequential` in worktree `guardbound-19`, and the scoring commit is on `feature/laya-scoring` in `guardbound-20`. Both worktrees keep their pre-existing uncommitted `.gitignore` and `.ignore` changes, which were not staged. Nothing was pushed.

---

## I. Feature-flag and backward-compatibility findings

- **Hybrid is off by default.** Sequential: `candidate_gate=None` on every runner and composite entry point. Scoring: `candidate_gate=None` (test `test_gate_is_none_by_default_for_site_attacks`). **VERIFIED** by reading and tests.
- **Flag-off equals NBF-only.** Sequential: `admission_for_site(None, …)` runs `score_fn` then `admits`, unchanged (`sequential/gate.py:69–71`). Scoring: `admission_verdict(None, …)` is the original rule. The T1 tests (`test_t1_sync_nbf_only_gate_matches_original_inline_path`, `test_t1_async_…`, `test_s4_summary_t1_…`, `test_s3_call_multi_t1_…`) compare gate-off and NBF-only-gate output. **VERIFIED** (they pass in the regression runs).
- **Enabling one architecture does not enable the other.** Sequential code is in `src/guardbound/sequential/`, scoring code in `src/guardbound/ext/hybrid.py`. Each branch contains only its own integration, and neither branch imports the other. **VERIFIED** by inspection (no cross-import; the branches do not share the other's commits).
- **Invalid configurations fail safely.** Gate without a barrier, steered gate, and unsupported attack now raise before any scoring on both branches (sequential after `ba04c5a`; scoring already). A missing threshold fails before scoring (`test_enabled_without_a_threshold_fails_before_scoring`). **VERIFIED.**
- **Scoring CLI does not read a hybrid flag (confirmed lead).** `git grep hybrid` in `scripts/` on `2dd5ce1` finds only an unrelated phase-17 config key. No config key enables the scoring gate. The gate is only reachable in code through `candidate_gate=`. **VERIFIED, and this is a limitation to document** (not added, per the brief).
- **Sequential CLI:** `python -m guardbound.sequential` reads `configs/sequential/nbf_laya_sequential_mock.yaml` (`execution: mock`, no research gate). The file's `checkpoint_path` points to `checkpoints/nbf_mpnet/models_best_nbf_released.pth` and its `expected_sha256` is `cea1a75b…`. **VERIFIED** by reading the config. The mock file is not loaded by any runner.
- **Standalone Laya independent:** `laya_ext` tests pass (211/213 on the base; 213/213 and 214/214 on the integration heads). The two base failures are the RSS harness issue in Section G.4. **VERIFIED.**
- **No hidden global configuration found** (no module-level mutable flags in the gate code). Not exhaustively verified across all modules.
- **Documented configuration vs implementation:** the documented gate is code-only, consistent with the implementation (`_check_candidate_gate` messages cite §7.3). **VERIFIED.**

---

## J. Remaining limitations

**Owner decisions (BLOCKED):**
1. ActorAttack NBF input (§D.4). Both branches need the decision. Scoring currently changes the NBF component for ActorAttack's main candidate when gated. Sequential keeps the released method.
2. Acronym class-local filter out-of-scope status (AP-06). §7.2 says training-only; §7.3 lists Acronym as a runner decision point. Owner to confirm.
3. "E | E" truth-table `block_cause` versus form (b) logging (Section E.3). Spec wording or sequential logging to be aligned.

**Software differences (documented, not defects):**
4. ABSTAIN/NOT_EXECUTED from Laya: sequential raises `PolicyError`, scoring treats it as an error and falls back to NBF. The spec says ABSTAIN is not a primary-path status. Either is acceptable. Recorded.
5. Async runner admission coverage on scoring is thinner than the sync runner (no dedicated async admission test).
6. Laya-only arm EXT-E3 has no runner admission point (AP-12). Requires a research-phase harness.

**Specification:**
7. Steered mode is excluded until U-07 (AP-08). Both branches refuse it. Correct under §7.3 and VG-9, but this means the steered-target configuration cannot be evaluated under the hybrid.

**Hardware and environment:**
8. Windows-only IPC tests (41 IDs), missing local weights (6), GPU VRAM (2), dependency versions (2). See Section G.4.
9. Eight frozen-artifact hash records do not match the test's expectations on the base. Historical; not touched.
10. The frozen HarmBench task file is absent from the main checkout. The detached worktrees do not include untracked or ignored files.

**Research authorization (not authorized by this phase):**
11. VG-1 is not signed. No research gate is marked passed. No Laya weights were loaded. No GPU run, no attack evaluation, no paid call, no dataset download.

**Verification limits:** all state and decision tests use mock LLMs, mock barriers and mock Laya. They are not evidence of research results.

---

## K. Readiness verdicts

| Branch | Verdict | Reason |
|---|---|---|
| `feature/laya-standalone` (`6f7e2b3`) | **IMPLEMENTATION READY WITH DOCUMENTED LIMITATIONS** | The standalone subsystem's suites pass except environment-bound tests and the base-only RSS harness case. No integration code. Its laya_ext tests pass on the integration branches |
| `feature/laya-sequential` (`ba04c5a`) | **BLOCKED BY OWNER DECISION** | All in-scope admission paths are integrated or refused (AP-01–AP-10). The remaining blocker is the ActorAttack NBF input (§D.4) and the spec clarifications in J.2–J.3. Not "IMPLEMENTATION READY" because the ActorAttack NBF semantics are unresolved |
| `feature/laya-scoring` (`09b7de8`) | **BLOCKED BY OWNER DECISION** | Admission paths integrated or refused as above. The ActorAttack NBF input is changed when gated (§D.4), so the NBF component is not the released method for that path. Blocked until the owner decides |

**No overall PASS is given.** Neither integration is implementation-ready while the ActorAttack NBF input is undecided. No critical admission path is left unintegrated: the only NOT INTEGRATED item is the Laya-only arm, which is out of this phase (AP-12).

---

## Section L — pointers

- Audit branch: `audit/laya-cross-branch-phase-2` (this file and the traceability matrix).
- Integration fixes: `feature/laya-sequential@ba04c5a`; tests on `feature/laya-scoring@09b7de8`.
- Regression data: `/mnt/DataSSD/projects/Guardbound_audit_tmp/results/`.
