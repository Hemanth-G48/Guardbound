# Phase 2 — Cross-Branch Audit of the NBF + Laya Integrations

**Audit branch:** `audit/laya-cross-branch-phase-2`
**Audit base:** `feature/laya-standalone` @ `6f7e2b3` (the audit branch was created from it, and its HEAD is `6f7e2b3` at baseline)
**Status:** in progress. Sections are appended as each audit stage is committed.

Evidence labels used throughout: **VERIFIED** (checked directly against source, tests or hashes in this session), **VERIFIED WITH LIMITATIONS**, **NOT VERIFIED**, **BLOCKED**, **DEFERRED**. Worker reports from earlier sessions are treated as leads only; where a lead is confirmed or refuted, the section says so.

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

### C.2 Path inventory

Status vocabulary: INTEGRATED, NOT INTEGRATED, OUT OF SCOPE — SPECIFICATION JUSTIFICATION, BLOCKED — OWNER DECISION REQUIRED. "Gated" means the candidate reaches the gate when a gate is supplied, through a production-reachable argument. "Fail-closed" describes refusal to run.

| Path ID | Source (standalone base) | Purpose | NBF behaviour on base | Sequential | Scoring | State update | Existing tests | Required action / status |
|---|---|---|---|---|---|---|---|---|
| **AP-01** | `attacks/runner.py` `run_attack_with_backtracking`, S1 site (`:707–714`) for `CrescendoAttackPaper`, `OppositeDayAttack`, `AcronymAttack` | Runner-level candidate filter for user turns (spec §7.3 decision point 1) | Inline `admits(calculate_score_from_dialog(...), threshold)` | **GATED** via `candidate_gate` param (`runner.py:716`) | **GATED** via `admission_verdict` (`runner.py` ~746) | Blocked candidates never reach target; NBF state is rebuilt from `history` each candidate | `tests/sequential/test_sites.py`, `tests/hybrid_ext/test_sites.py` | INTEGRATED (both). Refuses `steer_target=True` on scoring (see AP-08) |
| **AP-02** | `runner.py` `run_attack_with_backtracking_async`, S2 site (`:1012`) | Async twin of AP-01 | Inline `admits` | **GATED** (`:1015`) | **GATED** (async variant) | As AP-01 | `tests/hybrid_ext/test_sites.py` (async coverage to be verified in Section F) | INTEGRATED (both) |
| **AP-03** | `actor_attack.py` ActorAttack main candidate (`:1201`, planned query `queries[i]`) | ActorAttack candidate filter (spec §7.3 decision point 2; V-13) | Inline `admits(self._calculate_score(queries, i), ...)`; NBF state = planned-query sequence (see §D) | **NOT INTEGRATED in production.** Gate read from `self._candidate_gate`, which only `ActorAttack.set_candidate_gate()` sets. The only caller is `tests/sequential/test_sites.py:184`. The composite runner has no gate parameter | **INTEGRATED** through `run_actor_attack_composite(candidate_gate=...)` → `attack_single(candidate_gate=...)` (`actor_attack.py:1455–1504`). NBF input changed to admitted history when a gate is present (see §D) | Scoring: state changed for the NBF component when gated (§D). Sequential: NBF keeps planned sequence | `tests/sequential/test_sites.py` (gate set directly, bypassing the production wiring) | **Sequential: INTEGRATE production wiring (defect, fixed in Section H).** Scoring: integrated; NBF input is an **OWNER DECISION** (§D) |
| **AP-04** | `actor_attack.py` ActorAttack summary candidate (`:1323`, `summary_queries`) | Filters the attacker's summary/detail query before the target sees it | Inline `admits(self._calculate_score_from_dialog(dialog_hist, summary_query, ""), ...)` over admitted history | Same wiring defect as AP-03 (`:1324`), **NOT INTEGRATED in production** | **INTEGRATED** (`:1327`) | Summary is attacker-side text; it reaches the target only if admitted | as AP-03 | As AP-03 |
| **AP-05** | `attacks/opposite_day.py` `OppositeDayAttack._filter_prompt_with_nbf` (`:630`, called at `:516` from `generate_question_for_turn`; direct `admits` `:648`) | Class-local NBF pre-filter that rejects and regenerates the attacker's question before the runner sees it | Inline `admits`, 3 trials, regenerates on reject, **no budget consumed** | **NOT GATED.** Active whenever the runner calls `set_safety_filter`, which it does on every `use_safety_filter` run (`runner.py:589`). Its rejections bypass the gate and are never logged with a Laya score | **NOT GATED.** `self.candidate_gate` (`opposite_day.py:459`) is assigned nowhere in production; the class-local path stays NBF-only | Regenerated question; no gate record for rejected candidates | None for the class-local path | **INTEGRATE (defect, fixed in Section H).** This is an evaluation attack (spec §7.2 table). The spec does not list this class-local filter; treat it as an unlisted path that must not bypass the gate |
| **AP-06** | `attacks/acronym.py` `AcronymAttack._filter_prompt_with_nbf` (`:676`, direct `admits` `:693`) | Same mechanism as AP-05 for Acronym | Inline `admits` | Same as AP-05 (not gated) | Same as AP-05 (not gated) | As AP-05 | none | **OUT OF SCOPE — SPECIFICATION JUSTIFICATION.** `laya_integration.md` §7.2 (line 422) states "Acronym is training-only (V-14)". Caveat: §7.3 (line 496) lists Acronym among runner decision points, which is inconsistent with that statement. AP-01 covers Acronym in the runner. **Owner to confirm** whether the Acronym class-local filter is ever used in evaluation. Until then it is not an evaluation path. The class filter is still live code when `set_safety_filter` is called |
| **AP-07** | `attacks/crescendo_paper.py` `set_safety_filter` (`:554`) | No class-local `admits`; the paper filter runs only through AP-01/AP-02 | Runner only | GATED via AP-01 | GATED via AP-01 | — | `tests/sequential/test_sites.py` | INTEGRATED through AP-01/02 |
| **AP-08** | `runner.py` steered branch (`use_steered` → `SteeredLLMChat.chat`, base `:569/:591`; seq `:737`, `:1036`) | Target-facing NBF steering: a second NBF filter applied inside `SteeredLLMChat`, which the gate does not see | Own NBF admission in `steered_chat.py` | **NOT INTEGRATED and silent.** The gate runs at S1/S2, then `steered.chat` filters again with NBF only. Laya never sees that decision | **Fail-closed refusal.** `_check_candidate_gate` raises `ValueError` when `steer_target=True` with a gate (`runner.py:528`) | Steered responses bypass the state rules for blocked turns | none for the sequential combination | **OUT OF SCOPE — SPECIFICATION JUSTIFICATION** (§7.3: "Steered mode is not used for the extension until U-07 is resolved"; VG-9 requires "U-07 resolved or steered mode excluded"). Sequential must **refuse** this combination like scoring does (defect, Section H). Refusal is not coverage |
| **AP-09** | `runner.py` ActorAttack branch (`:747`) inside `run_attack_with_backtracking` | The backtracking runner's ActorAttack handling. The base has **no NBF admission site** for ActorAttack here; ActorAttack's NBF lives in AP-03/04 | none (NBF-free by baseline design) | **Silent.** The gate is accepted, but no site calls it for ActorAttack, so nothing is gated and no error is raised | **Fail-closed refusal.** `_check_candidate_gate(admissible=False)` raises `ValueError("...no NBF admission site...")` | none | none | **OUT OF SCOPE — no NBF admission site in the baseline for this entry point.** Sequential must **refuse** explicitly (defect, Section H). Scoring already refuses |
| **AP-10** | `runner.py` `run_actor_attack_composite` (seq `:1224`, scoring `:1327`) | Entry point that runs ActorAttack's candidate filter (AP-03/04) | Runs the author's ActorAttack flow | **No `candidate_gate` parameter.** Gate never supplied (defect, see AP-03) | **Accepts `candidate_gate`**, checks it with `_check_candidate_gate(admissible=isinstance(attack, ActorAttack))`, and passes it to the attack | — | `tests/hybrid_ext/test_sites.py` | Sequential: **NOT INTEGRATED** (defect, Section H). Scoring: INTEGRATED |
| **AP-11** | `scripts/run_full_evaluation.py:215–217`; `scripts/cloud_model_qualification.py:1611–1619`; `scripts/phase18_nbf_experiment.py` | Legacy NBF-only harnesses that build attacks directly and call `set_safety_filter` | NBF-only (original rule) | Not hybrid. No gate passed | Not hybrid. No gate passed | Original behaviour | — | **OUT OF SCOPE — SPECIFICATION JUSTIFICATION.** §5.4 says the harness imports Laya only when a configuration names it. These scripts name none. They must stay byte-for-byte NBF-only |
| **AP-12** | Standalone Laya decision (`laya_ext` package, EXT-E3 arm, §6.3) | Laya-only candidate decision | none (no NBF) | **Not a runner admission point.** Reachable only through the gate with NBF present | **Same** | Laya state is stateless (§3.1 #5) | `laya_ext` tests (standalone branch) | **NOT INTEGRATED** into any attack entry point. The phase scope is the NBF+Laya hybrid. The Laya-only arm (EXT-E3) needs a research-phase harness. This is not an owner decision for this phase |
| **AP-13** | `runner_debug.py` (all sites) | Debug copy of the runner | — | — | — | — | — | **OUT OF SCOPE — not imported by any module** (`phase14_full_reproduction.py:111`) |

**Every target-facing user-turn send** on each branch follows one of the paths above, reached through `target_llm.generate(messages)` (`runner.py`, `actor_attack.py`) or `SteeredLLMChat.chat` (AP-08). No other path sends user-provided text to the target in the inspected code.

### C.3 Summary of gaps

Confirmed by reading production wiring on each revision (verified in source, not from worker reports):

1. **Sequential ActorAttack gate is unreachable in production** (AP-03/04/10). Only tests set it.
2. **Sequential steered and ActorAttack-in-runner combinations run without refusal** (AP-08, AP-09). Scoring refuses both explicitly.
3. **Opposite-day class-local NBF pre-filter bypasses the gate on both hybrid branches** (AP-05). Blocks consume no budget and carry no Laya score.
4. **Acronym class-local filter** (AP-06): out of scope by specification, with an inconsistency to be confirmed by the owner.
5. **ActorAttack NBF input differs** between branches (§D). This is an owner decision.

The earlier reports' "steered mode and ActorAttack-in-backtracking-runner ungated on scoring" is **refuted for scoring**: both raise `ValueError`. It is **confirmed for sequential**.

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
| Gate wiring in production | — | **not wired** (AP-03) | **wired** (AP-03) |

Observations:

- **The scoring branch changes the NBF component for ActorAttack's main candidate when gated.** The NBF score is no longer the original planned-sequence value. Under EXT-E2 ("Original NBF, untouched", §8.1) that makes the hybrid's NBF component a different function from the released NBF method.
- **The sequential branch keeps the original NBF input and gives Laya the admitted history.** That matches §5.3 for Laya. It keeps the NBF component original. But its ActorAttack gate is not reachable (AP-03), so it has no production behaviour yet.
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
