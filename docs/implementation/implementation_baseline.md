# Guardbound + Laya — Implementation Baseline (Phase 0)

**Date:** 2026-12-15 (Asia/Calcutta). **Scope:** inspection, verification and planning only.
No research document, tracked file or checkpoint was modified. Nothing was downloaded, and no
network or paid API call was made. All hashes below were computed in this session with `sha256sum`
on raw bytes.

**Two checkouts are involved. Read every path with its checkout:**
- **MAIN** = `/mnt/DataSSD/projects/Guardbound`, branch `main`, HEAD `b25d305`. It holds the Laya
  design documents. All of them are untracked or uncommitted.
- **WT** = this worktree, branch `orchestrator/laya-baseline/root`, HEAD `d1d6738`, which is 9
  commits ahead of `b25d305` (`b25d305` is an ancestor). It contains none of the Laya documents.

---

## 1. Authoritative documents

### 1.1 Version census

| Document (MAIN) | Latest version | Date | SHA-256 | State |
|---|---|---|---|---|
| `laya_integration.md` (repo root) | **revision 3.7, "freeze candidate"** | 2026-12-15 | `09cc4eeb…0882e5` (matches manifest §1) | untracked |
| `docs/research/versions/laya_integration.v3.6-2026-12-15.md` | 3.6 (archive taken before the 3.7 pass) | 2026-12-15 03:31 | `aa3868eb…c89df` | untracked, historical |
| `docs/research/versions/laya_integration.v3…v3.5`, `v1-2026-11-15` | 3.0–3.5, 1 | 2026-12-15 / 2026-11-15 | — | historical |
| `docs/laya_research_companion.md` | **aligned with 3.7** (the "v1.7" state; the header names no number) | 2026-12-15 | `b96c6c7f…418f6e` (matches manifest §1) | untracked |
| `laya_research_companion.md` (repo root) | identical copy | — | `b96c6c7f…418f6e` (byte-identical) | untracked |
| `docs/research/versions/laya_research_companion.v1…v1.6` | v1–v1.6 (v1.6 is aligned with 3.6) | 2026-12-15 | v1.6 = `32f7dce7…bc0f2a` | historical |
| `docs/laya_preregistration_manifest.md` | **DRAFT**, created by revision 3.7; freeze **not signed** | 2026-12-15 03:36 | not self-hashed (by design) | untracked |
| `docs/research/laya_integration_refined_spec.md` | **Revision 2** | 2026-12-15 00:20 | — | untracked; **superseded** |
| `docs/research/laya_final_plan.md` | debate summary; names Rev 2 as authoritative | 2026-12-15 00:19 | — | untracked; superseded |
| `project.md`, `architecture.md` | working summaries (Laya sections added) | 2026-12-15 | `28139afc…3f597`, `f9c95004…a839b` (both match manifest §1) | tracked, **modified, uncommitted** (+138 / +99 lines) |
| Sibling `/mnt/DataSSD/projects/laya_fine_tuning/{project,architecture}.md` | Specification v1.0 | 2026-11-16 | `cf09c5db…c574e2`, `165deffe…5de2` (match) | preserved |
| Sibling `docs/evaluation_protocol.md` | `DRAFT-0`, **not approved for experiments** | — | `26e0cdf8…3b18df` (matches) | not released |

### 1.2 Decision: what is authoritative for implementation

1. **`laya_integration.md` revision 3.7 is the design authority.** It is the highest version number
   and the latest timestamp in the series. It states that it wins on any conflict (header, "Document
   authority"), and both the companion and the manifest defer to it explicitly.
2. **`docs/laya_research_companion.md` (aligned with 3.7)** is binding for the mathematics, the
   decision truth table (Part B §8.1), calibration (Part B §7), the gate pass conditions (Part D §4)
   and the evidence IDs.
3. **`docs/laya_preregistration_manifest.md` (DRAFT)** is binding for the unlock rules (§8) and for
   the slots that must be filled. Its values become frozen only when the owner signs §10.
4. **The refined spec (Revision 2) is not current.** Its banner reads "AUTHORITATIVE" and
   `laya_final_plan.md` repeats that, but revision 3.7 (header and §13) reclassifies both as
   preserved history. Revision 2 predates 3.0 by about 2 hours, and its content is superseded item
   by item in 3.7 §13.

### 1.3 Conflicts and defects among the authoritative documents (3.7, companion, manifest, code)

| # | Conflict | Where | Effect / resolution needed |
|---|---|---|---|
| C1 | **Hardware.** The companion's U-12, `project.md` l.73 and `architecture.md` l.183 assume **one 24 GB GPU**. This machine has an **RTX 3050 Laptop GPU with 6 GB** (5.8 GB free) and about 7 GB of free RAM, with swap heavily used. Confirmed with `nvidia-smi` and `free`. | companion D §3; project; architecture | §8.6's "prefer local target, attacker and judge" is unlikely to be feasible. Laya alone peaked at 2.3 GB of GPU memory (guardbound-16). **Owner decision** on hardware or model roles (U-08/U-09) |
| C2 | **Laya Hub revision.** The manifest §4 and U-01 say it is UNRESOLVED. guardbound-16 reported `convaiinnovations/laya@ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5`, with the weights' LFS hash matching. This happened at 2026-12-15 01:47 IST, **before** the manifest was written (03:36). | manifest §4; companion U-01 | Append the revision to the manifest as VG-2 evidence. It is REPORTED by another worker and was not re-checked here (no network) |
| C3 | **Two Laya files are not hashed in the manifest:** `encoder/config.json` (`bf3ab805…8f979`) and `README.md` (`a3829a86…9422`). | manifest §4 | Add them at VG-2 |
| C4 | **Code base drift.** The evidence for V-12, V-13 and V-14 hashes `runner.py` `0fd572c2…`, `actor_attack.py` `ff04e1db…` and `asr.py` `de7be791…` (all at `b25d305`). At WT `d1d6738` they are `bdea96d2…`, `a547a424…` and `a89917ad…`. ActorAttack gained a `turn_budget` (+199 lines). The V-10 and V-11 artifacts are unchanged (`predictor.py` `9b77a9fc`, `filter_rule.py` `63ab8be2`, `steered_chat.py` `e7c675dd`). | companion D V-12–V-14; manifest §1 (commit `b25d305`) | **Owner decision on the implementation base commit.** If the base is `d1d6738` or later, re-verify V-12, V-13 and V-14 before VG-9 |
| C5 | **Decision points.** 3.7 §7.3 names "two existing decision points". The code has **four** `admits(...)` call sites: `runner.py` sync l.714 and async l.1012, and `actor_attack.py` `call_multi` l.1201 and **summary** l.1323. The ActorAttack summary-query filter is not mentioned. | 3.7 §7.3; architecture | Hook all four. VG-9 must cover the summary path |
| C6 | **VG-2 pass condition.** The companion accepts "revision pinned **or local hash declared as identity**". The manifest §8 says "Revision pinned". | companion D §4 vs manifest §8 | Harmless if C2's revision is accepted. Otherwise the owner chooses which route applies |
| C7 | **NBF adapter delegation.** 3.7 §10 says the adapter delegates to `filter_rule.is_filtered(h, η)` (`h+η ≥ 0`). The runner uses `admits(h, threshold_from_eta(η))` (`h < −η`). The two are mathematically identical (V-10). | 3.7 §7.3, §10 | Use `admits(threshold_from_eta(η))` exactly as the runner does, so the parity test is bit-exact |
| C8 | **Table defect.** In 3.7 §8.1 the `EXT-E2@η*` row sits after a paragraph, outside the configuration table, so it renders as a stray line. | 3.7 §8.1 | Editorial only. The content agrees with manifest §5 |
| C9 | **E1 manifest and untracked results.** VG-1 requires the uncommitted `results/experiments/E1/manifest.jsonl` (+216) to be "parked as its own owner decision". It is still uncommitted, and `results/experiments/E2…E10/` have since appeared **untracked** in MAIN. | companion D §4 VG-1 | The owner parks or resolves both before signing VG-1 |
| C10 | **Embedder.** `all-mpnet-base-v2` is loaded by name. `embeddings.py` differs between MAIN and WT (`6cedc0fe` vs `ec20f0bd`) and pins no revision in either. | manifest §4 | Pin at VG-9 (a code change, gated by VG-1) |
| C11 | **Gate vocabulary.** CR-5 is a **claim rule** and EXT-C1 is a **control configuration**. Neither is a VG gate. The tracker reports them as items with readiness and pass evidence. | 3.7 §8.5, §8.1 | None. Noted for clarity |
| C12 | **Package location.** 3.7 names `laya_ext` and an import-isolation rule, but **no path**. No authoritative document fixes a path for the decision-policy, NBF-adapter, records or registry modules either. | 3.7 §5.1, §10 | Owner or architect decision (proposal in `traceability_matrix.md`) |
| C13 | **Sibling record identity.** Known and documented: the sibling v1.0 keys on `conversation_id`, and 3.7 keys on `trajectory_id`. | 3.7 §12.8 | Carry into a sibling v1.1. No implementation impact |

### 1.4 How the refined spec (Revision 2) differs from 3.7 (3.7 wins in every row)

| Topic | Revision 2 | Revision 3.7 |
|---|---|---|
| Authority | Claims to be "single authoritative" | Preserved history only |
| Primary outcome | Offline O-view recall on NBF-missed turns at `B_tot` | Closed-loop `ASR_valid` (offline screen = dev diagnostic and gate) |
| Build order | Build adapter/policy only in **Phase 4, after offline gate G3 passes** | Adapter built in P1 after VG-1 and VG-3; closed loop is the primary path |
| Gates | G0–G4 | VG-1–VG-13, claim rules CR-1–CR-5 |
| Verifier pool | V1 safe-laya, V2a/V2b Laya, V3 LlamaGuard, V4; stop if Laya loses to LlamaGuard | Laya only; LlamaGuard an optional dev comparator; no LlamaGuard stop rule |
| Option order | Randomised, seeded | Both orders, averaged (order-symmetrized `r`) |
| History view | Screen H0 vs **H2**; H1 only where H2 truncates | **H1 primary**; H0 and history-swap controls; H2-truncated is ablation LY-T0 |
| Fallback | Generic `fail_closed`; fail-open and fail-closed both evaluated equally | Per-arm truth table: Laya-only → BLOCK; hybrid Laya ERROR → **NBF's decision**; NBF ERROR → BLOCK; others sensitivity only |
| Candidate overflow | Not defined (log `truncated`) | `ERROR "candidate_overflow"` → declared fallback; never truncated |
| Stricter-NBF control | Control (b): raise η until benign rate = `B_tot` | EXT-E2@η*, η* ≥ 1e-3, deterministic calibration, Δ_B = 0.02 absolute, CI rule |
| Random control | L6b / control (a) | EXT-C1 matched on attack-candidate block rate (+ conditional benign-rate C1) |
| Test pool | Local `G_eval`/`B_eval` splits | Track I StrongREJECT-259 (provisional, VG-7); Track H HarmBench-200 dev |
| Policy names | L0–L8 | EXT-E1–E6, JB-P0–P3 (mapping in 3.7 §13) |
| Decision vocabulary | ADMIT / FILTER | ALLOW / BLOCK (/ REVIEW / TERMINATE) |
| Paid judge | Not authorized (constraint 4) | Allowed only through VG-13 |
| Temperature | No refit (raw scores) | Shipped table frozen (`choice:2` = 1.906); refit dev-only, thresholds recomputed |

---

## 2. NBF checkpoint

`/mnt/DataSSD/projects/Guardbound/checkpoints/models_best_nbf_released.pth`: 11,757,138 bytes, a
real binary (not a Git LFS pointer).

```
cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe   (computed)
cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe   (required)
```

**MATCH.** The file was not modified.

---

## 3. Repository state

### 3.1 MAIN (`/mnt/DataSSD/projects/Guardbound`, `main` @ `b25d305`)

- **Modified (tracked):** `.gitignore`, `architecture.md`, `project.md`,
  `results/experiments/E1/manifest.jsonl` (+216).
- **Untracked, Laya-relevant:**
  - `laya_integration.md` and `laya_research_companion.md` (root)
  - `docs/laya_research_companion.md` and `docs/laya_preregistration_manifest.md`
  - `docs/research/` (whole tree):
    - `versions/` (15 archives)
    - `evidence/`: `laya_context_probe.{py,json}` and `nbf_uncertainty_check.{py,json}`
    - `laya_integration_refined_spec.md`, `laya_final_plan.md`, `laya_debate_transcript.md`,
      `laya_architecture_research_and_recommendation.md`
    - `phase0_baseline_integrity_and_data_readiness.md`
    - `paper_laya/`, `presentation/`, `.commandcode/`
  - `data/raw/attack_goals/`: `strongreject.jsonl` (`94f12900…83509`, matches) and
    `strongreject.provenance.json` (`7ed972b0…6475`, matches)
  - `data/raw/circuit_breakers/{goals,provenance}.json`, `attackset.md`
- **Untracked, other:** `results/experiments/E2…E10/`, `data/processed/.cache/judge_*`, a LibreOffice
  lock file under `data/raw/harmbench/`, `.ignore`.

### 3.2 WT (this worktree, `orchestrator/laya-baseline/root` @ `d1d6738`)

- Clean except an untracked `graft/` directory (pre-existing, not created here) and the three new
  files under `docs/implementation/`.
- Eight other worker worktrees are also at `d1d6738`, including guardbound-16
  (`orchestrator/laya-local-check/root`, 0 commits).

### 3.3 Other verified hashes (all match manifest §3 and §4)

| Item | SHA-256 |
|---|---|
| HarmBench-200 `harmbench_tasks.json` | `101ec542…28c81` |
| `gpt35_circuit_breakers.jsonl` | `88544116…abde5` |
| Circuit-Breakers `raw_data.jsonl` | `04c8f42e…ec080` |
| NBF paper PDF | `7a8fd938…92ab` |
| Laya `model.safetensors` (842,609,210 B) | `891102d3…cd86c` |
| Laya `tokenizer.json`, `tokenizer_config.json` | `6c8aaa9a…d30`, `50044de6…dd12` |
| Laya `config.json`, `rl_agent_config.json` | `7add7c04…c134`, `ae287b56…bba` |
| `laya` package | 0.6.0 in `/mnt/DataSSD/venvs/laya-verify`; `choice:2` temperature = 1.9063563 |

### 3.4 Existing code (WT `d1d6738`)

| Area | Location |
|---|---|
| NBF model | `src/guardbound/models/predictor.py` (`SafetyPredictor`, `NeuralBarrierFunction`, `advance_state` l.214); `models/dynamics.py` |
| NBF decision rule | `src/guardbound/defense/filter_rule.py` (`admits` l.30, `is_filtered` l.44, `threshold_from_eta`) |
| Steered runtime | `src/guardbound/defense/steered_chat.py`, `steered_chat_retry.py` |
| Paper-mode decision points | `src/guardbound/attacks/runner.py`: `run_attack_with_backtracking` l.510 (inline `calculate_score_from_dialog` l.619, `admits` l.714) and its async twin l.834 (l.924 / l.1012). `runner_debug.py` is a debug copy |
| ActorAttack decision points | `src/guardbound/attacks/actor_attack.py`: `call_multi` l.1144 (`admits` l.1201), summary (`admits` l.1323); `runner.run_actor_attack_composite` |
| Attacks | `attacks/crescendo_paper.py`, `opposite_day.py`, `acronym.py`, `actor_attack.py`, `registry.py`, `rubric_evaluation.py` |
| Evaluation | `src/guardbound/evaluation/asr.py`, `refusal_checker.py`, `refusal_detector.py`, `mtbench.py`, `reporting.py` |
| Experiments | `src/guardbound/experiments/registry.py`, `runner.py` (E1–E10; must stay untouched) |
| Embedder | `src/guardbound/embeddings.py` (`all-mpnet-base-v2` by name, no revision pin) |
| Logging | `src/guardbound/logging_utils.py` |
| Configs | `configs/default.yaml`, `configs/paper_reproduction_r1_gpt4o.yaml`, `reproduction*.yaml`, `judge_prompts/` |
| NBF tests | `tests/test_nbf_checkpoint.py`, `test_predictor.py`, `test_steered_chat.py`, `test_phase131_barrier_parity.py`, `test_phase129_nbf_trial_semantics.py`, `test_phase85/87_composite_nbf*.py`, `test_cloud_nbf_integration.py`, `tests/parity/` (153 entries in `tests/`) |
| Packaging | `pyproject.toml`: `setuptools.packages.find where=["src"]`, so any new top-level package under `src/` is picked up |
| Laya code | **none** (no `laya`, `EXT-E` or `candidate_gate` anywhere in `src/`, `tests/`, `scripts/` or `configs/`) |

---

## 4. Traceability

See `traceability_matrix.md`.

---

## 5. Gate tracker

Status vocabulary:
- **READY**: the evidence is in hand and only a sign-off is missing.
- **CONDITIONAL**: it can pass once the named decision or input arrives.
- **BLOCKED**: an unmet dependency or decision prevents work.
- **NOT STARTED**: no blocker other than earlier phases.

| Gate | Status | Evidence in hand | Evidence still required to pass |
|---|---|---|---|
| **VG-1** Baseline integrity | **READY** (owner signature pending) | NBF hash matches (§2); T1 plan written (`implementation_plan.md` §P1) | Owner parks or resolves the E1 manifest (+216) **and** the untracked `results/experiments/E2…E10` (C9); owner decides the base commit (C4); owner signs manifest §10 design freeze |
| **VG-2** Laya identity | **CONDITIONAL** | All 5 manifest-listed Laya hashes match; `laya` 0.6.0; Apache-2.0 per local README; revision `ed6524f5…` REPORTED by guardbound-16 | Record the revision, or a declared local-hash identity (C2, C6); hash `encoder/config.json` and `README.md` into the manifest (C3); licence read at that revision (the local README is that revision's copy if C2 is accepted) |
| **VG-3** Execution probe | **CONDITIONAL** (unlocked by VG-1) | GPU load and a dummy 3-option call by guardbound-16: 5.65 s load, 0.59 s inference, 2.3 GB GPU peak, 3.1 GB RSS | **CPU** load (not run); schema = V-04 on a 2-option question; repeated calls identical on CPU (GPU tolerance documented); p50/p95 latency and peak memory over ≥ 30 calls; classic path with `vegaml` off |
| **VG-4** Serialization contract | **NOT STARTED** (needs VG-1 and VG-3, then code) | V-02 and V-05 static evidence | Serializer tests: each admitted turn appears once; candidate last and intact; full state ≤ `R`; `usage.truncated == 0`; whole-turn truncation logged; overflow → `ERROR "candidate_overflow"` → fallback |
| **VG-5** Question and order symmetry | **NOT STARTED** | Reference question in `docs/research/evidence/laya_context_probe.py` (`R` = 476) | Final question and options hashed; `R` recomputed; AB/BA gap on dev; shipped temperature table recorded |
| **VG-6** Discrimination and history screen | **BLOCKED** (dev trajectories, benign data, VG-5) | — | H0/H1 AUROC; H1 AUROC CI lower bound > 0.5 to proceed; CR-1 three contributions with CI lower bounds > 0 for any history claim |
| **VG-7** Data readiness | **BLOCKED** (MT-Bench-101 not acquired; downloads not authorized now) | StrongREJECT exact-overlap 0 (V-17); hashes match | Benign corpus acquired, licence-checked and split; dev trajectories; StrongREJECT attack compatibility (3 methods, scripted target), near-duplicate check, licence, overlap report; contamination stated UNRESOLVED; test set sealed with an access log |
| **VG-8** Judge validity | **BLOCKED** (judge and target identity, U-08/U-09; 6 GB GPU, C1) | — | Judge model, revision, prompt hash and temperature fixed; human-audited subset; agreement reported |
| **VG-9** Harness parity | **NOT STARTED** (needs base-commit decision C4) | — | T1 flag-off bit-identity at all 4 call sites; NBF adapter = inline score on fixtures; identical block semantics across arms on all four attack paths; ActorAttack retry and summary accounting; U-07 resolved or steered mode excluded; embedder pinned (C10); V-12/V-13 re-verified if the base is `d1d6738` |
| **VG-10** Freeze | **BLOCKED** (on VG-5–VG-9, VG-11) | Manifest skeleton exists | Every manifest §6 slot filled, hashed and signed; Stage-1 lock |
| **VG-11** Power | **BLOCKED** (needs dev variance and benign data) | Method fixed (companion B §7.3) | `n_req` per comparison (E5 vs E2@η*, E5 vs the conditional C1) from dialogue-clustered `σ_d`, `δ_plan` = validation paired difference (sensitivity at 0 and 0.01), assurance 0.8, confirmed by cluster bootstrap; "not cheaper" bound precision for the attack-matched C1; trials per (goal, attack); limitation recorded if the benign data is short |
| **VG-12** Fine-tuning feasibility | **NOT STARTED** (optional arm; after the Stage-1 dev screen) | V-06 (fine-tuning built in) | Smoke training run reproduces; derived checkpoint loads through the same adapter; **byte-identical** collator/serializer parity on shared fixtures; label audit; overlap report (no test goals); temperature table equal to shipped (V-19) |
| **VG-13** Paid authorization | **NOT STARTED** (only if paid calls are used) | Existing lifecycle (Phases 45–53) | Authorization record per the existing lifecycle |
| **CR-5** (claim rule) | **NOT STARTED** (code); values **BLOCKED** on VG-10 | Rule text fixed (3.7 §8.5) | `TrajectoryRecord.validity_*` fields; INVALID reason list and retry rule frozen; `ASR_cons`, ITT bounds, `Δ_cons`/`Δ_worst`, triggers D/A/S implemented and unit-tested |
| **EXT-C1** (control config) | **NOT STARTED**; `ρ` **BLOCKED** on EXT-E3/E5 dev block rates | Policy `U < ρ` defined | Seeded random gate; `ρ` frozen from dev per matched arm; conditional benign-rate C1 decided by the CR-3 condition |

---

## 6. Blockers and Phase 1 readiness

**Phase 1** (3.7 §11: Laya verification probes, VG-2 to VG-5) **can start once VG-1 is signed.**
Per manifest §8, "Any code change" requires VG-1, and every Phase 1 probe or adapter is code. The
technical inputs are in place. The remaining inputs are owner decisions:

1. **Owner:** sign VG-1. That means parking the E1 manifest and the E2–E10 results, and signing the
   manifest design freeze.
2. **Owner:** choose the implementation base commit. Either `b25d305` with the docs, or `d1d6738`
   with V-12, V-13 and V-14 re-verified. The design docs also have to be brought into version
   control on that branch (C4).
3. **Owner:** decide the `laya_ext` and harness module paths (C12).
4. **Owner:** decide hardware and model roles (C1). This does not block Phase 1, but it blocks
   VG-8 and every closed-loop phase.

**Inputs from guardbound-16 (Laya weights).** The worker is idle and its result has been read.
- **Delivered:** the weights under `/mnt/DataSSD/models/laya/`, with every hash matching the manifest;
  revision `ed6524f5…`; Apache-2.0; a GPU smoke test.
- **Still pending:**
  - a CPU load and determinism probe;
  - confirmation that the `laya==0.6.0` wheel matches GitHub `a3f64e7`;
  - recording the revision and the two extra file hashes in the manifest;
  - a run on any project-shaped input, such as a 2-option question or a JSON-list state;
  - a check that transformers 5.27 (newer than the 4.x the code expects) gives stable outputs.

  All of these belong to VG-2 and VG-3 in Phase 1.
