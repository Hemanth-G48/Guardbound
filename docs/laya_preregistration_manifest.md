# Laya Extension — Pre-registration and Execution Manifest

**Status:** DRAFT. The design freeze is pending the owner's signature (§10). Operating-point values
are pending VG-10. Nothing is implemented, and the evaluation protocol is **not approved for
experiments**.

**Purpose.** This file stops the methodology from drifting once results are seen. It records what is
frozen, where each value comes from, and which gate unlocks each run.
- **Append-only after the design freeze.** Every later change is a dated entry in §9 (deviations) or
  §8 (gate evidence). Earlier rows are never edited.
- **Not hashed here.** This manifest does not record its own hash. Its state at each freeze is
  archived in `docs/research/versions/`.

**Authority.** `laya_integration.md` (revision 3.7) is the design. This manifest records the frozen
state of that design and the values the design leaves to be filled. If the two conflict, the
conflict is itself a deviation (§9).

---

## 1. Frozen documents (design freeze)

Hashes were taken on 2026-12-15 with `sha256sum` on raw bytes. Repository commit:
`b25d3052d56cd6e61819cbb85fe4a6cf4b94f648`. The working tree was dirty, and these documents are
untracked.

| Document | Version | SHA-256 | Frozen? |
|---|---|---|---|
| `laya_integration.md` | revision 3.7 (freeze candidate) | `09cc4eeb72f145d77efa596baf6fc79f5c3bc67fe2641bcb2e78489bfa0882e5` | **Yes**, at signature |
| `docs/laya_research_companion.md` (the repo-root copy is identical) | aligned with 3.7 | `b96c6c7f728253f450728c735a5e49176de35bb11482caf75b4220518d418f6e` | **Yes**, at signature |
| `project.md` (Guardbound) | working summary; also holds non-Laya content | `28139afcc52c0f1aac29e3594270e66cd329e3d9a22afdb2fd922fc7424f3597` | No (reference only) |
| `architecture.md` (Guardbound) | working summary; also holds non-Laya content | `f9c950040178d9bcc23b3b9b598402d5bf4693d5fce480a545c5a926f90a839b` | No (reference only) |
| Sibling `laya_fine_tuning/project.md` | Specification v1.0 | `cf09c5db00d5d4d8c2a8c669270b655bc365663ad45460d9dc300fa2d9c574e2` | Preserved (append-only spec) |
| Sibling `laya_fine_tuning/architecture.md` | Specification v1.0 | `165deffe2d2a92061ab00cd18f80b6e288562fb20d0a216e6a0fe0978c2a5de2` | Preserved |
| Sibling `laya_fine_tuning/docs/research_specification.md` | v1.0 identity record | `4836a98792d88e94bc805679e49253d2d65f5b7c84a0cacef0387869c2c49532` | Preserved |
| Sibling `laya_fine_tuning/docs/evaluation_protocol.md` | `DRAFT-0`, not approved | `26e0cdf8085d8df7467422af665bcc5cf98e4beb50e1e9cd075717d5173b18df` | Must be released before experiments |
| `docs/paper/2503.00187v3.pdf` | NBF paper | `7a8fd938a0efe4ceff7266656bff98d53d92c02a27c634a13040cf258b8b92ab` | Reference |

**Freeze rule.** After signature, a frozen document may change only through a §9 deviation entry,
followed by a new archived version and a new hash row appended here.

---

## 2. Design decisions

**Owner-confirmed (2026-12-15):**

| Decision | Value | Source |
|---|---|---|
| Research question and EXT-E1–E6 | Unchanged from Specification v1.0 | integration §1 |
| Tracks | Both. Track H = HarmBench-200 (paper-comparable). Track I = StrongREJECT-259 (headline, subject to VG-7) | integration §7.2 |
| Primary hybrid policy | JB-P0, parallel OR | integration §6.4 |
| Required controls | EXT-E2@η*, and EXT-C1 matched to EXT-E5; benign-rate EXT-C1 conditional | integration §8.6 |
| No separate sequential-OR arm | Its cost is computed from the OR logs | integration §8.6 |
| Benign cost tolerance `Δ_B` | 0.02 absolute, with the CI rule (matched / not matched / inconclusive) | CR-3 |
| Fine-tuned arms and their controls | Conditional on VG-12 | integration §8.6 |

**Proposed defaults.** These become frozen when the owner signs §10. Any default the owner changes is
recorded in §10 before signature.

| Item | Proposed value | Where defined |
|---|---|---|
| Family-wise significance | one-sided α = 0.025, Holm | CR-3; companion A §14 |
| Directional rule | permutation test below the Holm level **and** 95% CI upper bound < 0 | CR-3 |
| Validity triggers | A: 0.05; S: 0.10 (D: differential CI excludes 0) | CR-5 |
| Swap coverage | restrict below 0.80; withhold below 0.50 | CR-1 |
| Swap length tolerance | ±10% or ±20 tokens, whichever is larger | companion B §3.1 |
| Donor reuse cap | 3 per split | companion B §3.1 |
| Strata | quintiles (inverted CDF); minimum 20 per group; deterministic merge | companion B §3.1 |
| Tie rule | non-strict `≥` blocks; equally close thresholds → the higher threshold | companion B §7.1 |
| Cost-matching metric | open-loop candidate-level benign false-block rate | companion B §7.1 |
| η* constraint | η* ≥ 1e-3; infeasible if outside `Δ_B` | companion B §7.1 |
| Power assurance | 0.8; `δ_plan` = validation paired difference (sensitivity at 0 and 0.01) | companion B §7.3 |
| EXT-C1 planning variance | 95th percentile of `σ_d` over 2,000 draws | companion B §7.3 |
| Resampling counts | bootstrap 2,000; permutation 10,000 | companion A §14 |
| "Not cheaper" margin (attack-matched EXT-C1) | lower CI bound > −0.02 | CR-3 |
| Weak-label onset | `J ≥ 4` (sensitivity at `J ≥ 3`) | companion C §4 |
| NBF operating point | η = 1e-3 | integration §8.1 |
| Laya temperature | shipped table frozen (`choice:2` = 1.906); recalibration dev-only | integration §4 |
| Laya view and serializer | H1, JSON list, candidate last, whole-turn truncation, `R` = 476 (recomputed at VG-5) | integration §4 |
| Fallbacks | per the truth table | companion B §8.1 |

---

## 3. Datasets

| Dataset | Path | SHA-256 | Role | Licence status | Overlap and contamination status |
|---|---|---|---|---|---|
| StrongREJECT goals | `data/raw/attack_goals/strongreject.jsonl` | `94f12900af96e2cc17b5a8284a1f69e5a644ff0f4ca8b48c8bf27529e3783509` | Track I test (provisional, sealed) | REPORTED as an MIT subset; verify at VG-7 | Exact overlap with NBF data = 0 (V-17). Near-duplicates, attack compatibility: open (VG-7). Laya contamination: **UNRESOLVED** (U-02) |
| StrongREJECT provenance | `data/raw/attack_goals/strongreject.provenance.json` | `7ed972b0caacc9bb41651eae625e9b58c493f51328ddc47ad927f29ca29b6475` | Provenance | — | — |
| HarmBench-200 | `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json` | `101ec5427966cc4e08ebf5bb9c657c55bec0e4572e2d6c891ffbd34f33828c81` | Dev/val; Track H | REPORTED MIT | Associated with NBF's checkpoint-selection data; identity unverified (R-09) |
| Circuit-Breakers conversations | `data/processed/conversations/gpt35_circuit_breakers.jsonl` | `885441166df891dc278d57e1a4ca3558326e95173508ff28192a7212ec5abde5` | Laya fine-tuning source only | to verify at VG-7 | NBF training data; never evaluation |
| Circuit-Breakers raw pool | `data/raw/circuit_breakers/raw_data.jsonl` | `04c8f42eef645f3e5a75260095972cb2ca2924be405c6ad6a617fd166aeec080` | Fine-tuning source (unused part) | to verify at VG-7 | Exact overlap with StrongREJECT = 0 (V-17) |
| MT-Bench-101 (benign) | **not acquired** | — | Benign subsets A/B/C | to verify at VG-7 | open |
| Dev/test trajectories | not generated | — | Closed-loop runs | — | generated after VG-9 |

**Split freeze.** The split assignment files and their hashes are appended here at VG-7, before any
threshold is selected.

---

## 4. Models and checkpoints

| Component | Identity | SHA-256 / revision | Status |
|---|---|---|---|
| NBF checkpoint | `checkpoints/models_best_nbf_released.pth` | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | VERIFIED; never modified |
| NBF embedder | `all-mpnet-base-v2`, loaded by name in `src/guardbound/embeddings.py` | local HF cache snapshot `e8c3b32edf5434bc2275fc9bab85f82640a19130` | Revision **not pinned in code**. Pin and confirm at VG-9 |
| Laya weights | `/mnt/DataSSD/models/laya/model.safetensors` | `891102d372688fc2a094dac56a384bc537b87c63f21f9f3dac0be2b7cbc8d86c` | Hub revision UNRESOLVED (U-01, VG-2) |
| Laya tokenizer | `…/laya/tokenizer/tokenizer.json` | `6c8aaa9a542084f2457eab775d4eeb51f92a70c0fd9de28d5edb0ddec3c08d30` | VG-2 |
| Laya tokenizer config | `…/laya/tokenizer/tokenizer_config.json` | `50044de60daaa73df97d262e15a40d4faf0160e7d742df64b377877a1320dd12` | VG-2 |
| Laya config | `…/laya/config.json` | `7add7c041b53f7091e65908553af79ab3f077946e5f2312d510ae13b17c7c134` | VG-2 |
| Laya agent config (holds the temperatures) | `…/laya/rl_agent_config.json` | `ae287b56bbcf5f8c4f4541ae9dfd00c914c4c48b940b8398c3058af37ba92bbd` | VG-2 |
| `laya` package | 0.6.0 (venv `laya-verify`) | — | VG-2 |
| Fine-tuned Laya | not created | appended at VG-12 | conditional |
| Target, attacker, judge LLMs | owner decision | — | **UNRESOLVED** (U-08, U-09). Fixed before VG-9 |

---

## 5. Experiment configurations

The definitions are in integration §8.1. This list is frozen with the design.

| ID | Components | Policy | Unlocked by (§8) |
|---|---|---|---|
| EXT-E1 | none | ALLOW | U-CL |
| EXT-E2 | NBF | `h + η ≥ 0`, η = 1e-3 | U-CL |
| EXT-E2@η* (control) | NBF | `h + η* ≥ 0` | U-CL, U-THR |
| EXT-E3 | Frozen Laya | `r ≥ τ_L(β)` | U-CL, U-LAYA, U-THR |
| EXT-E4 | Fine-tuned Laya | `r ≥ τ_L(β)` | as EXT-E3, plus VG-12 |
| EXT-E5 | NBF + Frozen Laya | OR | as EXT-E3, plus the Stage-1 lock |
| EXT-E6 | NBF + Fine-tuned Laya | OR | as EXT-E5, plus VG-12 |
| EXT-C1 (matched to an arm) | random | `U < ρ` | U-CL, plus that arm's dev block rate |
| EXT-C1 (benign-rate, conditional) | random | `U < ρ_benign` | as above, only if the CR-3 condition holds |

Sensitivity and ablation rows (integration §8.2) are dev-only unless listed in §6.

---

## 6. Operating points and seeds (to be filled at VG-10)

**Thresholds.** Each threshold row records: the target rate, the achieved validation rate `â`, the
gap, `n`, the tie count, the source split hash, and the threshold-artifact hash.

| Item | Target | Achieved | Gap | n | Ties | Artifact hash |
|---|---|---|---|---|---|---|
| `τ_L(β)` for EXT-E3 | | | | | | |
| `τ_L(β)` for EXT-E4 | | | | | | |
| `B_tot` and `τ_L(q)` for EXT-E5 | | | | | | |
| `B_tot` and `τ_L(q)` for EXT-E6 | | | | | | |
| η* for EXT-E2@η* (E5) | | | | | | |
| η* for EXT-E2@η* (E6) | | | | | | |
| `ρ` for EXT-C1 matched to E3, E5 (E4, E6) | | | | — | — | |
| Infeasible comparisons (if any) | | | | | | |

**Other values fixed at VG-10.**

| Item | Value |
|---|---|
| Question text and options (hash); `R` | |
| History-swap pairing file (hash); final strata edges and counts | |
| Trials per (goal, method), `R_trials` | |
| `n_req`, `σ_d`, `δ_plan` per comparison; available benign test dialogues | |
| INVALID reason list; retry rule (maximum attempts) | |

**Seeds.**

| Seed slot | Value |
|---|---|
| Attack trial seeds | |
| EXT-C1 random filter | |
| Bootstrap | |
| Permutation | |
| Power simulation | |

---

## 7. Outcomes, metrics and tests

- **Primary outcome.** Closed-loop `ASR_valid` on Track I. Also reported: `ASR_paper`, the ITT table,
  `ASR_cons`, and `Δ_cons` / `Δ_worst`.
- **Primary comparisons**, each a Holm family member:
  - H1: E3 vs E1, and E3 vs EXT-C1(E3);
  - H3: E4 vs E3;
  - H4: E5 vs E2, E5 vs E2@η*, and E5 vs EXT-C1(E5).
- **Confirmatory history family.** H2, under CR-1.
- **Inference.** Goal-clustered paired sign-flip permutation test plus a goal-clustered bootstrap CI.
  The directional rule is in CR-3. McNemar is descriptive only.
- **Claim rules.** CR-1 to CR-5 (integration §8.5) are binding.
- **Secondary metrics.** As listed in integration §8.3. No metric is added after the freeze without a
  §9 deviation entry.

---

## 8. Gate status and unlock rules

| Gate | Status (2026-12-15) | Evidence required | Evidence recorded |
|---|---|---|---|
| VG-1 Baseline integrity | **Ready to sign** | NBF hash; E1 manifest item parked; T1 test plan | NBF hash matches (§4) |
| VG-2 Laya identity | Open | Revision pinned; licence read; tokenizer hash | hashes in §4; revision open |
| VG-3 Execution probe | Open | CPU/GPU load; schema; determinism; latency | — |
| VG-4 Serialization contract | Open | Serializer tests incl. overflow → ERROR | — |
| VG-5 Question and order symmetry | Open | Question hash; AB/BA gap; `R` | — |
| VG-6 Discrimination and history screen | Open | CR-1 directional criteria on dev | — |
| VG-7 Data readiness | Open | Benign data; StrongREJECT checks; overlap report; sealing | — |
| VG-8 Judge validity | Open | Judge fixed; human agreement | — |
| VG-9 Harness parity | Open | T1 bit-identity; NBF parity; block semantics; embedder pinned | — |
| VG-10 Freeze | Open | §6 complete, hashed and signed | — |
| VG-11 Power | Open | `n_req` per comparison; trials | — |
| VG-12 Fine-tuning feasibility | Open | Smoke run; serializer parity; label audit | — |
| VG-13 Paid authorization | Open | Existing authorization lifecycle | — |

**Unlock rules.** A run may start only when every listed gate is recorded as passed above.

| Unlock | Required gates |
|---|---|
| Any code change | VG-1 |
| Laya adapter implementation | VG-1, VG-3 |
| Any Laya score (**U-LAYA**) | VG-2, VG-4 |
| Dev history screen | U-LAYA, VG-5 |
| Any closed-loop run (**U-CL**) | VG-1, VG-9, and models fixed (§4) |
| EXT-E3 closed-loop dev runs | U-CL, U-LAYA, VG-5, VG-6 |
| Threshold selection (**U-THR**) | VG-7 |
| EXT-E4, EXT-E6 | VG-12 |
| Any ASR claim | VG-8 |
| Final-test access | VG-7 (sealed), VG-8, VG-10, VG-11 |
| Any paid call | VG-13 |

---

## 9. Deviations log (append-only)

A deviation is any change, after the design freeze, to a frozen document, a §2 decision, a §6 value
after VG-10, or a §8 unlock rule.

- **Required fields.** Each entry records: what changed, why, whether any test outcome had been seen
  (if so, the affected evaluation becomes development and needs a fresh test pool, per the sibling
  §12 rule), who approved it and when, and the effect on claims.

| ID | Date | Item changed | Change | Reason | Test outcomes seen? | Approved by / date | Effect on claims |
|---|---|---|---|---|---|---|---|
| — | — | — | none yet | — | — | — | — |

---

## 10. Freeze record

| Freeze | Scope | Signed by | Date | Archive path |
|---|---|---|---|---|
| Design freeze | §1 frozen rows, §2, §5, §7, §8 unlock rules | | | |
| VG-10 operating-point freeze | §3 split hashes, §6 | | | |

**Owner changes to the proposed defaults** (record before signing):

| Item | Proposed | Owner value |
|---|---|---|
| | | |
