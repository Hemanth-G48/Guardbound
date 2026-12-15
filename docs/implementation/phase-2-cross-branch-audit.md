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
