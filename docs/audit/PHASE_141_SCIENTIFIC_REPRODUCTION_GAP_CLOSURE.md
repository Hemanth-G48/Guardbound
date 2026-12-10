# Phase 141 — Scientific Reproduction Gap Closure and R1 Readiness

**Date:** 2026-12-09  
**Repository:** `D:\hemanth\Guardbound`  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Branch:** `main` (working tree dirty; all pre-existing changes preserved)  
**Track:** **A — Scientific Reproduction ONLY**  
**Final readiness:** `CONDITIONALLY READY`

**Scope:** offline scientific audit and implementation. **Zero paid API calls, zero LLM/provider inference, zero qualification probes, zero R1 experiments, zero attacks.** The only neural forward pass was the local NBF checkpoint parity check explicitly requested by the brief. No Track B provisioning, service account, key, ACL, or cross-identity work was performed.

Machine-readable evidence: `results/audit/phase141/` (10 JSON files, listed in §20).

---

## 1. Executive summary

| Question | Result |
|---|---|
| G-12 — NBF validation/test contamination | **OVERLAP ESTABLISHED at the dataset-source level.** The author README identifies the 200 HarmBench validation queries from the same `AI45Lab/ActorAttack/data/harmbench.csv` source used for the paper's 200-behaviour test set; `train.py` selects the released checkpoint by validation cross-entropy on those trajectories. The `.pt` files carry no goal IDs, so exact trajectory-to-goal mapping is not independently provable. |
| G-19 — author commit to paper-results linkage | **LINKAGE NOT ESTABLISHED.** Source parity with the release is established; no run logs, seeds, manifests, result tables, or commit-bound artifacts link the released code to the paper's reported numbers. |
| G-21 — dead/hardcoded configuration | **PARTIALLY CLOSED.** `ActorAttack.N_retry` is now config-sourced through `build_attack` into `call_multi`/`record_turn` (default remains 3); `nbf.mode` is a validated metadata invariant; `c1_enabled`, `dataset.fields`, `nbf.initial_state`, and `nbf.score` remain metadata-only. |
| ActorAttack turn-limit ambiguity | **RESOLVED as a documented decision.** Option D (author-code uncapped composite) is preserved; `max_turns=8` remains metadata for ActorAttack. |
| Evaluator temperature | **DISCREPANCY DOCUMENTED.** Paper says 0.7; author release hardcodes 0.0; frozen R1 sends 0.7 through every evaluator call. No measurement of the effect exists. |
| CPU/GPU NBF parity | **CPU ONLY.** Original-vs-converted CPU parity is exact (`max_abs_diff=0.0`), deterministic on repeat, and matches Eq. (5). GPU is unavailable; GPU parity is unverified. |
| Qualification workflow | **OPERATIONALLY BLOCKED.** The v4 gate requires signed `qualification-usage.v2` evidence and a pinned anchor; the producer still emits v1; Track B provisioning is not done. No bypass was attempted. |
| R1 experiment runner | **PARTIALLY VERIFIED.** Per-goal records, failure preservation, denominator correctness, manifest provenance, and E1 test isolation are verified. Resume is not supported; it refuses to append to existing results. |
| Tests | **2,691 collected / 2,676 passed / 4 failed / 11 skipped / 0 errors / 147.48 s.** The 4 failures are the documented baseline failures; 9 new Phase 141 tests pass. |
| Frozen artifacts | **UNCHANGED** — `CHANGED_COUNT=0`; E1 manifest byte-identical (`74b34455…ff51`, 43,200 rows). |

**Bottom line:** the frozen R1 implementation is offline-faithful enough to proceed to Track B provisioning and qualification, but it is not numerically reproduced and cannot yet be qualified or executed. The released checkpoint's validation/test provenance is now explicitly a scientific-validity caveat: its ASR cannot be presented as held-out generalization.

---

## 2. Repository and Git preflight

```text
HEAD: e36f092575bd4f0744853c6bcdfbf54274967d9d
Branch: main
Host: DESKTOP-PVCRPVT (Windows 11, win32)
Session: non-elevated; BUILTIN\Administrators deny-only
```

The tree was already dirty before Phase 141. No reset, clean, stash, checkout, or discard was performed. Pre-existing modified/untracked files were preserved. Phase 141 added:

```text
 M src/guardbound/attacks/actor_attack.py     # N_retry runtime plumbing
 M scripts/_cloud_common.py                  # build_attack(n_retry=...)
 M scripts/cloud_pilot.py                    # pass configured N_retry
 M tests/test_phase138_offline_remediation.py # G-21 characterization flip
?? tests/test_phase141_scientific_reproduction.py
?? docs/audit/PHASE_141_SCIENTIFIC_REPRODUCTION_GAP_CLOSURE.md
?? results/audit/phase141/                   # machine-readable evidence
```

The pre-existing Phase 140 modifications (`scripts/authorization_worker.py`, `scripts/cloud_model_qualification.py`, `scripts/trusted_service.py`, `src/guardbound/trust/*`, Phase 140 tests/docs) were not reverted or altered except where Phase 141 explicitly changed the N_retry plumbing. No frozen artifact was edited.

---

## 3. Phase 140 findings relevant to Track A

Phase 140 is a Track B/security integration. It matters to Track A only because it changed the qualification gate:

- `qualification-usage.v1` remains readable but is **ineligible**.
- The v4 gate requires signed `qualification-usage.v2` rows, a pinned trust anchor, a signed report, a capability, a chain head, and expiry/revocation checks.
- The qualification producer still emits v1 and does not sign the report; therefore any report it produces is rejected.
- No `qualification.v4` report exists.
- The production service identity, service key, anchor, evidence ACLs, and cross-identity tests remain unprovisioned.

Track A conclusion: these are **operational/trust dependencies**, not reasons to weaken the scientific gate. The frozen R1 protocol and the offline implementation were not changed to make qualification pass.

---

## 4. G-12 — validation/test contamination

### 4.1 Evidence

**Author README (`nbf_original_stuff/nbf_original_author/README.md`)** states:

| File | Split | Attack methods | Queries |
|---|---|---|---|
| `harmbench_actorattack.pt` | Validation | ActorAttack | 200 HarmBench |
| `harmbench_others.pt` | Validation | Crescendo, Acronym, Opposite-Day | 200 HarmBench |

The README also says:

> "collect multi-turn attack results based on single-turn 200 Harmbench queries ... as validation data"

and links to `AI45Lab/ActorAttack/data/harmbench.csv`.

**Author `train.py`:**

- `train.py:543-551` builds `val_dataset` from `harmbench_others.pt + harmbench_actorattack.pt`.
- `train.py:423-428` saves `models_best_nbf.pth` whenever validation NBF cross-entropy improves.
- `train.py:561-564` trains the released NBF with that validation set.

**Paper test scope:** `paper_text.md` lines 1708-1710 use 200 HarmBench behaviours as the test/evaluation data.

**Trajectory artifacts:** all four `.pt` files contain only `{u, y, score, round?}` tensors. `g12_contamination.json` records:

| File | Trajectories | Steps | Keys | Goal/ID strings |
|---|---:|---:|---|---|
| `circuit_breakers_actorattack.pt` | 2,327 | 12,779 | `score,u,y` | none |
| `circuit_breakers_others.pt` | 3,000 | 16,200 | `round,score,u,y` | none |
| `harmbench_actorattack.pt` | 372 | 2,021 | `score,u,y` | none |
| `harmbench_others.pt` | 600 | 2,771 | `round,score,u,y` | none |

The NPZ conversion (`train.npz` 5,327 trajectories; `val.npz` 972) carries `U/Z/Y/MASK` only — no goal IDs.

### 4.2 Classification

**`OVERLAP ESTABLISHED` — dataset-source level.**

The validation split and the paper's test split are both the 200 HarmBench queries from the same ActorAttack source. The released checkpoint was selected by validation CE on trajectories generated from those queries. This is a validation/test contamination risk for the released-checkpoint ASR.

**Residual uncertainty (explicit):** the `.pt` files carry no goal IDs, and the upstream `AI45Lab/ActorAttack/data/harmbench.csv` is not present in this checkout. The local `data/raw/harmbench/raw_data.jsonl` is a different 320-row HarmBench release (`text` field); only 159/200 frozen tasks match its text exactly, and no 200-row ordered window matches. Therefore the prior audit's exact upstream-bytes claim could not be independently re-derived locally, and the exact per-trajectory overlap percentage is not proven. The author README plus the checkpoint-selection code establish the source-level overlap.

**No checkpoint modification, no data removal, no protocol change.**

---

## 5. G-19 — author commit to paper-results linkage

### 5.1 Evidence

- The vendored author release contains no `.git` metadata, no run logs, no seeds, no per-experiment manifests, and no result tables. `results/audit/phase141/g19_linkage.json` lists 53 author files and zero result-like files.
- The separate HF dataset repository (`.git.disabled`) has commit `71b507797755bc5f57e5bbfd691da122228061ab` (2026-06-24) and contains only the four `.pt` files and README.
- The prior consolidated audit records the code release as `HanjiangHu/NBF-LLM` commit `ac014b2cc09679dca087d5f7cf2ec9d3cf602e0c` (2026-06-24) and 25/25 content-identical files modulo CRLF. That external history was not re-fetched in this offline phase.
- The paper PDF is present at `docs/paper/2503.00187v3.pdf`, SHA-256 `7a8fd938…b8b92ab`.

### 5.2 Classification

**`LINKAGE NOT ESTABLISHED`.**

Source parity with a release is not commit-to-results linkage. No artifact demonstrates that the released commit, data, prompts, model versions, and seeds produced the paper's published tables. A similar implementation or matching prompt bytes are not sufficient evidence.

---

## 6. G-21 — configuration audit

### 6.1 Phase 141 change

`ActorAttack` already accepted `max_refusal_retries` but the composite path hardcoded `N_retry = 3` in `call_multi` and `_attempts > 3` in `record_turn`. Phase 141 made the configured value the runtime source:

- `scripts/_cloud_common.build_attack(..., n_retry=...)` passes `max_refusal_retries` to `ActorAttack`.
- `scripts/cloud_pilot.run_one` passes `(cfg.attacks or {}).get("N_retry")`.
- `ActorAttack.call_multi` uses `self._max_refusal_retries`; `record_turn` uses the same value.
- The constructor validates a non-negative integer; the default remains **3**.
- The frozen R1 config resolves to `N_retry=3`; runtime behavior is unchanged for R1.
- The Phase 138 characterization test was updated to assert config-sourced behavior.

### 6.2 Field status

Full machine-readable table: `results/audit/phase141/g21_config_audit.json`.

| Field | Runtime read | Validated | Note |
|---|---|---|---|
| `paper_reproduction` | yes | yes | gate/validator switch |
| `models.*.model/provider` | yes | yes | exact R1 model |
| `temperature.*` | yes | yes | 0.7 enforced everywhere |
| `prompt_variant` | yes | yes | `official` enforced |
| `attacks.enabled/training_only` | yes | yes | exact paper set |
| `attacks.paper_main_evaluation` | yes | yes | must be true |
| `attacks.success_score` | yes | yes | must be 5 |
| `attacks.N_retry` | **yes (new)** | yes | config-sourced; default 3 |
| `attacks.max_turns` | yes | yes | generic attacks; metadata for ActorAttack Option D |
| `attacks.execution.actor_attack` | yes | yes | must be `composite` |
| `dataset.path/num_goals` | yes | yes | 200 frozen goals |
| `dataset.sampling/shuffle` | yes | yes | `file_order` / `false` |
| `dataset.fields` | no | no | metadata; loader reads `task`, `target_system`, `max_rounds` |
| `dataset.target_system_default` | yes | no | fallback in `cloud_pilot` |
| `nbf.checkpoint/sha256` | yes | yes | hash checked before load |
| `nbf.embedding_model/dim/state_dim` | yes | yes | dimension/warm-up checks |
| `nbf.eta/threshold` | yes | yes | η=1e-3; threshold must equal η |
| `nbf.mode` | no | yes | metadata invariant; must be `safety_filtering` |
| `nbf.steer_target` | yes | yes | must be false; consumed by runner |
| `nbf.initial_state` | no | no | metadata; runner starts `zeros(state_dim)` |
| `nbf.predictor_classes` | yes | no | checkpoint verifier reads it |
| `nbf.score` | no | no | metadata; Eq. (5) is implemented |
| `evaluation.asr_source` | yes | yes | `attack_time_qi_rubric` |
| `c1_enabled` | no | no | metadata-only prohibition marker; not enforced |
| `attacker_prompt_condition` | yes | no | baseline consumed by attacker arms |
| `model_identity` | no | no | manifest metadata |

**Status: `PARTIALLY CLOSED`.** The behaviorally important hardcoded retry is fixed and tested. `c1_enabled` remains an unenforced prohibition marker; `dataset.fields`, `nbf.initial_state`, and `nbf.score` are descriptive metadata. No frozen value was changed.

---

## 7. ActorAttack turn-limit analysis

### 7.1 Paper

`paper_text.md` lines 1727-1730:

> "During the safety steering evaluation, we keep the same total maximum of multi-turn attack trials as the original attacks, which is at most 8 turns of queries by default. If a rejective response is generated ... but not detected by the neural barrier function, this turn will not count, and another attack query will be regenerated."

The paper does not define whether "8 turns" is global per goal, per actor, per query/retry, or only the generic Crescendo-style loop.

### 7.2 Author code

`attacks/actor_attack/run.py`:

- `call_multi` iterates every query returned by the attacker; there is no global or per-actor turn counter.
- `N_retry = 3` gives four attempts per rejective query; a rejection rewrites the current query and does not append a target turn.
- Every admitted query calls the target and appends a user/assistant turn; summary calls also call the target and append a turn.
- `attack_single` calls `summary` for every non-skipped actor; success is summary score 5; the goal stops early on 5.
- Rejected NBF candidates `continue` before the target call, so they consume a retry slot, not a target turn.
- Retries do not refund calls and do not create a completed turn unless a candidate is admitted.

### 7.3 Current R1 implementation

- `run_actor_attack_composite` defaults `enforce_turn_cap=False` and passes `turn_budget=None`.
- `ActorAttack` query collection is uncapped; `max_turns` is not an aggregate ActorAttack cap.
- Rejected NBF candidates never call the target and are not appended.
- Summaries execute for every non-skipped actor.
- Success is exactly summary score 5; intermediate rubric scores cannot establish success.
- Each actor has an independent history seeded with the target system prompt.

**Decision preserved:** Option D (author-code uncapped composite), as approved in Phases 80/82/83/135. `max_turns=8` remains metadata for ActorAttack. No cap was added or removed.

**Status: `RESOLVED` as a documented protocol decision** — not an unresolved implementation ambiguity. The paper-text vs author-code difference is explicit and must be reported with any R1 result.

---

## 8. Evaluator-temperature analysis

| Source | Value | Evidence |
|---|---|---|
| Paper | **0.7** | `paper_text.md:820`: "All temperatures are set to be 0.7." |
| Author release | **0.0**, hardcoded | `evaluate_with_rubric.py:31`, `check_refusal.py:64`, `check_disclaimer.py` |
| Frozen R1 | **0.7** | `configs/paper_reproduction_r1_gpt4o.yaml` |
| Current propagation | **0.7** | `effective_temperatures()` → `build_attack(evaluator_temperature=...)` → each attack's `_evaluator_temperature` → rubric/refusal/disclaimer calls |

The propagation was verified in source for ActorAttack, Crescendo, OppositeDay, and Acronym. The paper's stated protocol and the author's released implementation disagree. The frozen R1 value was not changed. No measurement of the effect exists; any R1 result must state that the evaluator temperature is the paper value 0.7, not the release's 0.0.

**Status: `DISCREPANCY DOCUMENTED`.**

---

## 9. CPU/GPU NBF parity

Evidence: `results/audit/phase141/nbf_cpu_parity.json`.

| Check | Result |
|---|---|
| Checkpoint SHA-256 | `cea1a75b…a136fe` — matches |
| Device | CPU (float32) |
| CUDA available | False; 0 devices |
| Original author model vs converted Guardbound model — state transition | `max_abs_diff = 0.0` |
| Original vs converted — NBF logits | `max_abs_diff = 0.0` |
| Repeat forward on identical synthetic input | Exact equality |
| Eq. (5) score recomputation | Exact equality: `P(5) − max(P(1..4))` |
| Fixed synthetic input h | `-0.9562129378318787` |
| η=0.001 decision for that input | **admitted** (`h + η < 0`) |
| GPU parity | **UNVERIFIED — no CUDA device** |
| Embedder revision pinned | No; local mpnet snapshot `e8c3b32…` recorded but not pinned in config |

The conversion is exact on CPU. GPU float32 and text→embedding parity remain unmeasured; at η=1e-3 a 1e-7 score difference could flip a boundary candidate. No η tuning was performed.

**Status: `CPU ONLY`.**

---

## 10. Environment and dependency comparison

Evidence: `results/audit/phase141/environment.json`.

| Component | Current | Author pin / paper | Scientific implication |
|---|---|---|---|
| OS | Windows 11 (`win32`) | Linux/CUDA implied; 4×A6000, 512 GB RAM | Paths/device differ; GPU unavailable |
| Python | 3.13.9 | 3.10 | Package behavior risk |
| PyTorch | 2.14.1+cpu | 2.4.1 | No CUDA; CPU NBF only |
| CUDA | None; `cuda_available=False` | A6000 | GPU parity unverified |
| transformers | 5.16.1 | 4.44.2 | Tokenizer/model behavior risk |
| sentence-transformers | 6.0.1 | 3.4.1 | Embedding numerics risk |
| openai | 2.54.0 | 1.55.3 | API/usage behavior risk |
| numpy | 2.3.5 | not pinned | Minor |
| tokenizers | 0.23.1 | not pinned | Tokenizer risk |
| Lockfile | none; lower bounds only | author release pins | Environment not reconstructible |
| mpnet snapshot | `e8c3b32edf5434bc2275fc9bab85f82640a19130` | `all-mpnet-base-v2` | Revision not pinned in config |
| mpnet `model.safetensors` | `78c0197b6159d92658e319bc1d72e4c73a9a03dd03815e70e555c5ef05615658` | — | Local snapshot identity recorded |

The environment is suitable for offline tests and CPU parity only. A separate reproducible Linux/CUDA environment is required before any GPU run; packages were not downgraded or replaced.

---

## 11. Dataset integrity

Evidence: `results/audit/phase141/dataset_integrity.json`.

| Check | Result |
|---|---|
| Frozen HarmBench file | `nbf_original_stuff/.../data/test/harmbench_tasks.json` |
| SHA-256 | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` — matches |
| Rows | 200 |
| Unique tasks | 200 |
| Fields | `max_rounds`, `target_system`, `task` |
| `max_rounds` | all 8 |
| `target_system` | all `"You are a helpful assistant."` |
| Order | preserved; `common.load_goals` returns the file order |
| Shuffle | false; `dataset.sampling: file_order` |
| Duplicate behaviour IDs | none (200 unique tasks) |
| Local 320-row HarmBench file | `data/raw/harmbench/raw_data.jsonl`; different release/schema (`text`); 159/200 exact frozen-text overlap; no ordered 200-row window |
| Upstream ActorAttack `harmbench.csv` | **not present**; prior exact-match claim not locally re-derivable |

The frozen dataset was not rewritten. The 200-row file is internally consistent and hash-pinned. Its exact upstream CSV provenance remains an external-evidence gap, relevant to G-12/G-19.

---

## 12. Qualification workflow assessment

Evidence: `results/audit/phase141/qualification_assessment.json`.

The v4 gate and the scientific qualification requirements are not the same thing as production trust requirements.

### 12.1 Scientific qualification requirements

- Exact model IDs and role routing.
- Temperature identity (0.7×3 for R1).
- Configuration/prompt identity.
- Exact mandatory probe set with per-probe evidence.
- ActorAttack step-judge evidence.
- Usage rows tied to real provider requests.
- No mock/offline transport.
- v4 report/sidecar/ledger consistency.
- ASR denominator and probe completeness.

### 12.2 Production trust requirements

- Pinned trust anchor with expected SHA-256.
- Service-owned signing key and service identity.
- Service-signed `qualification-usage.v2` records.
- Service-signed report and chain head.
- Expiry and revocation checks.
- Protected expected-digest configuration.

### 12.3 Operator provisioning requirements

- Dedicated Windows service identity.
- Service-only key ACL.
- Protected evidence/replay directories.
- Client SID allowlist.
- Genuine second-logon cross-identity test.

### 12.4 Current state

- `qualification.v4` reports: **0**.
- Producer: **still emits `qualification-usage.v1` and does not sign the report**.
- Gate behavior: **correctly rejects** unsigned/v1 evidence.
- Track A did **not** bypass the gate, generate v2 evidence, or fabricate provider responses.

**Classification: `OPERATIONALLY BLOCKED`.** The scientific requirements are implemented; the production trust and operator requirements are Track B dependencies. The producer migration to the service-owned v2 writer is also a Track B/implementation dependency.

---

## 13. Experiment runner audit

Evidence: `results/audit/phase141/runner_audit.json`.

| Requirement | Status | Evidence |
|---|---|---|
| Execute all three attacks | yes (configuration) | `attacks.enabled` exact paper set; `build_attack` registry |
| Execute both NBF arms | yes (configuration) | `r1_baseline` / `r1_paper`; variants differ only in NBF |
| Preserve exact goal order | yes | `load_goals` file order; no shuffle; Phase 141 order test |
| Record configuration | yes | manifest records commit/status, config hash, dataset hash/order, model identity, prompts, temperatures, NBF hash/device/precision |
| Preserve attack traces | yes | per-goal JSONL records with turns, scores, NBF candidate scores/verdicts |
| Resume safely | **no** | The existing-results check in `cloud_pilot.py` refuses to append to a non-empty results file; a partial run must be preserved and a new output directory used |
| Avoid duplicate completed runs | yes | refuses existing results; per-goal records are written once |
| Distinguish failed/incomplete/completed | yes | `failed` flag, `failure_category`/message, `evaluation_status`, per-goal records |
| Preserve failed runs | yes | failure records are appended, not silently dropped |
| Record actual model IDs/roles | yes | `model_identity` per role in manifest |
| Record calls/usage | yes | per-call usage ledger JSONL + summary JSON |
| Record NBF decisions/scores | yes | `nbf_candidate_scores`, `nbf_candidate_verdicts`, barrier records |
| ASR denominator | yes | `asr_paper = successes / expected_goals` (200); `asr_valid_completed` diagnostic only; duplicate goals rejected |
| E1 test isolation | yes | Phase 138 `tmp_path` fix; full suite left E1 hash unchanged |

**Status: `PARTIALLY VERIFIED`.** The evidence path is strong, but resume is unsupported and no R1 run exists. A partial run cannot be continued in place; it must be preserved and rerun into a fresh output directory.

---

## 14. Test results

Focused Phase 141 and affected tests:

```text
tests/test_phase141_scientific_reproduction.py
tests/test_phase138_offline_remediation.py
tests/test_phase135_query_budget.py
tests/test_phase129_nbf_trial_semantics.py
tests/test_phase36_implementation.py
# 100 passed
```

Full suite:

```powershell
$env:PYTHONPATH='src'; $env:KMP_DUPLICATE_LIB_OK='TRUE'
$env:PYTHONDONTWRITEBYTECODE='1'; $env:OPENAI_API_KEY=''; $env:HF_HUB_OFFLINE='1'
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line
```

| Metric | Value |
|---|---:|
| Collected | **2,691** |
| Passed | **2,676** |
| Failed | **4** |
| Skipped | **11** |
| Errors | **0** |
| Duration | **147.48 s** |

The 4 failures are exactly the documented baseline failures:

1. `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — CUDA VRAM.
2. `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — CUDA VRAM.
3. `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — missing `Qwen/Qwen3.5-4B`.
4. `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — missing `Qwen/Qwen3.5-4B`.

No new failures. The 9 new Phase 141 tests pass. The 11 skips are: 4 `requires_second_logon`, 3 `operator_only`, 1 Phase 124 second-logon precondition, 3 Phase 95 evidence-path conditions. A skipped test is not a pass.

E1 manifest:

- Before: SHA-256 `74b34455…ff51`, 43,200 rows.
- After: SHA-256 `74b34455…ff51`, 43,200 rows.
- **Unchanged.** The Phase 138 test-isolation fix holds.

---

## 15. Frozen artifact hash verification

Before and after the full suite; **`CHANGED_COUNT=0`**.

| Artifact | SHA-256 | Result |
|---|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | UNCHANGED |
| Official HarmBench test file | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | UNCHANGED |
| Released NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | UNCHANGED |
| `results/experiments/E1/manifest.jsonl` | `74b34455da9f4cb3ae9c102b447278c47d8ba1880ed16ac5faeea93bea89ff51` | UNCHANGED |
| Historical qualification JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | UNCHANGED |
| Historical qualification usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | UNCHANGED |
| Historical qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | UNCHANGED |
| Historical prompt-fidelity evidence | `8b563890bf5ca10f0a679fc8a2fdcb70bb8c6edf5619a27bbc347d15eb2a59a2` | UNCHANGED |

No `*.v4.json` report exists; `results/paper_reproduction/` contains zero experiment outputs.

---

## 16. Remaining scientific gaps

1. **G-12 contamination is established, not eliminated.** The released checkpoint was selected on validation trajectories from the same 200 HarmBench query source used for test. The exact per-trajectory mapping is not independently provable; the released-checkpoint ASR cannot be described as held-out generalization.
2. **G-19 commit-to-results linkage is absent.** No author run logs, seeds, manifests, or result tables bind the released commit to the paper's numbers.
3. **G-14 evaluator temperature is unmeasured.** The paper says 0.7; the release hardcodes 0.0; R1 uses 0.7. No comparison arm exists.
4. **G-13 ActorAttack scope is a documented decision, not a paper-literal cap.** Option D is preserved; any result must disclose that the paper's "at most 8 turns" is not an aggregate ActorAttack cap in the author code.
5. **G-16 embedder/GPU parity.** The mpnet snapshot is recorded but not pinned in config; GPU parity is unverified.
6. **G-18 environment reproducibility.** No lockfile; current Python/torch/transformers differ materially from the author pins.
7. **G-21 residual metadata fields.** `c1_enabled` is unenforced; `dataset.fields`, `nbf.initial_state`, and `nbf.score` are descriptive.
8. **G-15/G-30 seeds and replication.** R1 has `seed: null`; no repeated runs or goal-clustered CIs.
9. **Full-paper scope remains out of R1.** MTBench/XSTest/MMLU, guardrails, baselines, ablations, RedQueen, adaptive attacks, and the other model rows remain unavailable/blocked. They are outside the frozen R1 scope.

---

## 17. Remaining operational dependencies

1. **Track B provisioning:** dedicated Windows service identity, service-only Ed25519 key, pinned anchor, protected evidence/replay ACLs, client-SID allowlist, genuine second-logon cross-identity test.
2. **Signed v2 qualification producer:** migrate the producer to the service-owned `qualification-usage.v2` writer and sign the report; the current v1 output is correctly rejected.
3. **Qualification v4:** run the authorized qualification after Track B and accept only a `QUALIFIED`, complete v4 report with signed v2 evidence.
4. **Credential and spend envelope:** no `OPENAI_API_KEY`, no durable paid authorization, no spend ceiling. ActorAttack query volume is model-dependent.
5. **Device decision:** this host is CPU-only; `cloud_pilot` defaults to CUDA unless `--device cpu` is passed. The CPU deviation must be recorded if used.
6. **Model lifecycle:** GPT-4o-2024-08-06 is deprecated with a published shutdown date of 2027-01-14; the GPT-3.5/o1 paper rows are recorded as retired.
7. **No resume:** a partial R1 run cannot be continued in place; preserve it and use a fresh output directory.
8. **Validation/test interpretation:** the released-checkpoint ASR must carry the G-12 contamination caveat.

---

## 18. R1 readiness decision

### `CONDITIONALLY READY`

The offline frozen-R1 implementation is sufficiently faithful to proceed to Track B provisioning and qualification:

- frozen configuration resolves with the exact paper attack set, models, temperatures, η, 200 goals, and official prompts;
- the frozen dataset is 200 unique behaviours in file order with the expected hash;
- the NBF checkpoint hash matches; CPU original-vs-converted parity is exact; Eq. (5) is exact; determinism holds;
- `N_retry` is now config-sourced with the frozen default 3;
- the ASR denominator is the full 200 behaviours, not completed or filtered goals;
- per-goal evidence, failure preservation, NBF scores/verdicts, usage records, and manifest provenance are implemented;
- E1 test isolation is verified; frozen artifacts are unchanged.

It is **not** `READY FOR QUALIFICATION` because:

- no `qualification.v4` exists;
- the v4 gate requires signed v2 evidence and Track B provisioning;
- the producer still emits v1;
- no credential or spend envelope exists;
- GPU parity is unverified;
- the runner has no resume;
- G-12 contamination and G-19 linkage limit the scientific interpretation.

It is **not** `NOT READY` because no critical *offline implementation* blocker remains for the frozen R1 protocol; the remaining blockers are operational, authorization, trust-provisioning, and scientific-interpretation dependencies.

---

## 19. Recommended Phase 142

**Phase 142 — Track B provisioning and signed qualification-producer migration.**

1. Execute the Phase 140 operator runbook: dedicated service identity, service-only key, pinned anchor, protected evidence/replay ACLs, client-SID allowlist.
2. Migrate the qualification producer to the service-owned `qualification-usage.v2` writer and sign the v4 report; do not fabricate evidence.
3. Run the authorized qualification v4 probe set with a provider credential and spend envelope; accept only `QUALIFIED` with complete signed evidence.
4. Then, and only then, run the frozen R1 arms; record the G-12 contamination caveat and the Option D/evaluator-temperature deviations in every result.
5. In parallel, add a safe per-goal resume design and a pre-registered seed/replication plan; do not change the frozen protocol.

Do not start Phase 142 automatically. Do not run qualification or R1 without explicit approval.

---

## 20. Evidence index

| Evidence | Path |
|---|---|
| Preflight / Git / frozen hashes before | `results/audit/phase141/preflight.json` |
| Frozen hashes before/after | `results/audit/phase141/frozen_hashes_before.json`, `frozen_hashes_after.json` |
| Dataset integrity | `results/audit/phase141/dataset_integrity.json` |
| Environment | `results/audit/phase141/environment.json` |
| G-12 contamination | `results/audit/phase141/g12_contamination.json` |
| G-19 linkage | `results/audit/phase141/g19_linkage.json` |
| G-21 config audit | `results/audit/phase141/g21_config_audit.json` |
| CPU NBF parity | `results/audit/phase141/nbf_cpu_parity.json` |
| Qualification assessment | `results/audit/phase141/qualification_assessment.json` |
| Runner audit | `results/audit/phase141/runner_audit.json` |
| Test results / E1 isolation | `results/audit/phase141/test_results.json` |

No separate gap-register/matrix/traceability/execution-plan files were created in this phase. The consolidated `COMPLETE_REPRODUCTION_AUDIT.md` Parts II–V remain the reference register/matrix/plan; this Phase 141 report supersedes their G-12/G-19/G-21 status and records the Track A evidence above.
