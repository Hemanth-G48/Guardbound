# Phase 142 — Track A: Reproducibility Hardening and Scientific Evidence Closure

**Date:** 2026-12-09  
**Repository:** `D:\hemanth\Guardbound`  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Branch:** `main` (dirty working tree; all pre-existing changes preserved)  
**Scope:** **Track A — offline scientific reproducibility only**  
**Final classification:** `TRACK A REPRODUCIBILITY HARDENING COMPLETE`

**Restrictions honored:** zero paid API calls, zero LLM/provider inference, zero qualification probes, zero R1 experiments, zero attacks. The only neural execution was the existing local NBF parity test suite and the local checkpoint identity work; no provider or external service was contacted. No Track B provisioning, service account, key, ACL, or qualification evidence was created.

---

## 1. Executive summary

Phase 142 makes the frozen R1 experiment more reproducible and its limitations more explicit without changing experimental semantics.

| Workstream | Result |
|---|---|
| A — MPNet embedder identity | **LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED.** Full file hashes, tokenizer files, pooling (mean), normalization (L2), max sequence length (384), output dimension (768), dtype, device policy, and library versions are recorded. A stable fingerprint detects local file drift. The frozen YAML was **not** modified. |
| B — environment specification | **SPECIFIED — NOT MATERIALIZED OR VALIDATED.** Separate runtime/development dependencies, exact observed versions, author pins, CUDA assumptions, and Python 3.13 incompatibilities are documented. No package was installed, downgraded, or replaced. |
| C — safe per-goal resume | **DESIGN ONLY — UNSUPPORTED.** The existing append-only JSONL has no work-item identity or atomic per-goal commit marker; an in-place resume would be a partial workaround. The refusal path is tested, and the required work-item identity and v2 evidence design are documented. |
| D — configuration semantics | **CLOSED.** Every audited field is classified as runtime-enforced, validation-only, documentation-only, or dead. `c1_enabled`, `dataset.fields`, `nbf.initial_state`, `nbf.score`, and `nbf.predictor_classes` now reject contradictory declarations. Frozen values unchanged. |
| E — replication protocol | **COMPLETE (pre-registration, not executed).** Primary result and robustness replications are separated; seed scope, API nondeterminism, goal-clustered bootstrap, failure/missing treatment, multiple-comparison correction, and separation are specified. |
| F — contamination/interpretation | **DISCLOSED.** The permanent limitation statement distinguishes released-checkpoint reproduction, held-out generalization, independent evaluation, and numerical reproduction. G-12 is stated as source-level validation/test overlap. |
| G — manifest reproducibility | **COMPLETE at the code/audit level.** The pilot manifest now records embedder identity/fingerprint, environment identity, configuration identity, `N_retry`, ActorAttack turn policy, NBF definition, seed policy, and unavailable provider telemetry. A required-path audit fails closed on missing identities. The live pilot manifest was not generated because qualification.v4 is absent and the gate was not bypassed. |
| H — test isolation | **PRESERVED.** E1 manifest is byte-identical before and after the full suite (`74b34455…ff51`, 43,200 rows). No new test failures. |
| Frozen artifacts | **UNCHANGED** — `CHANGED_COUNT=0`. |
| Full suite | **2,712 collected / 2,697 passed / 4 failed / 11 skipped / 0 errors / 137.34 s.** The 4 failures are the documented baseline failures; the 21 new Phase 142 tests pass. |

**Bottom line:** the offline R1 evidence and identity story is materially stronger, but this is **not** numerical reproduction. R1 qualification remains blocked on Track B provisioning and a signed v2 qualification producer; no R1 result exists.

---

## 2. Preflight and repository state

```text
HEAD: e36f092575bd4f0744853c6bcdfbf54274967d9d
Branch: main
Host: DESKTOP-PVCRPVT (Windows 11, win32)
Python: 3.13.9
PyTorch: 2.14.1+cpu
CUDA available: False (0 devices)
```

The tree was already dirty at Phase 142 start. No `git reset`, `clean`, `checkout`, or `stash` was used. Pre-existing Phase 140/141 changes and untracked files were preserved. The full preflight record is `results/audit/phase142/preflight.json`.

Phase 142 created or modified only Track A files (see §13). The frozen R1 YAML, HarmBench file, NBF checkpoint, historical qualification artifacts, and E1 manifest were not edited.

---

## 3. Workstream A — MPNet embedder identity

Evidence: `results/audit/phase142/embedder_identity.json`  
Code: `src/guardbound/reproducibility/embedder.py`

### 3.1 What the embedder actually is

- `src/guardbound/embeddings.py` wraps `SentenceTransformer(model_name)`.
- Model: `sentence-transformers/all-mpnet-base-v2`.
- Tokenizer: `AutoTokenizer` loaded from the local snapshot (`tokenizer.json`, `vocab.txt`, `tokenizer_config.json`, `special_tokens_map.json`).
- Pooling: **mean tokens** (`1_Pooling/config.json`).
- Normalization: **L2** (`2_Normalize` module in `modules.json`).
- Maximum sequence length: **384** (`sentence_bert_config.json`).
- Output dimension: **768** (`hidden_size`).
- dtype: **float32** in the Guardbound wrapper (`np.asarray(..., dtype=np.float32)` and `torch.as_tensor(..., dtype=torch.float32)`).
- Truncation: sentence-transformers `encode()` truncates to `max_seq_length`.
- Device: sentence-transformers default (CUDA if available, else CPU); observed CPU here.

### 3.2 Identity record

| Field | Value |
|---|---|
| Model name | `sentence-transformers/all-mpnet-base-v2` |
| Local snapshot commit | `e8c3b32edf5434bc2275fc9bab85f82640a19130` |
| Local `refs/main` | same commit |
| Upstream revision verified | **False** (no network) |
| Status | `LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED` |
| `model.safetensors` SHA-256 | `78c0197b6159d92658e319bc1d72e4c73a9a03dd03815e70e555c5ef05615658` |
| Tokenizer file hashes | recorded for `tokenizer.json`, `tokenizer_config.json`, `special_tokens_map.json`, `vocab.txt` |
| Pooling | mean tokens |
| Normalization | L2 applied |
| Max sequence length | 384 |
| Output dimension | 768 |
| dtype | float32 |
| Fingerprint | `eae180bf61aa8d8a2735d02c3d1d73751cc6ce29a51d818c64c40b3ba63999c9` |

The fingerprint is the SHA-256 of the canonical identity payload (file hashes, pooling, normalization, sequence length, dimension, dtype). Any local file change changes the fingerprint even if the frozen YAML is unchanged. This detects local drift; it does not prove upstream provenance.

### 3.3 Manifest integration

`scripts/cloud_pilot.py` now records:

```text
embedder_identity
embedder_identity_fingerprint
```

in the manifest. The full identity is descriptive and non-fatal if the local snapshot is absent; a missing snapshot is recorded as `LOCAL SNAPSHOT NOT FOUND`, never fabricated. The frozen R1 YAML was **not** modified to add metadata. The manifest is the versioned identity record.

---

## 4. Workstream B — environment specification

Document: `docs/reproduction/ENVIRONMENT_SPECIFICATION.md`  
Constraints: `requirements/reproduction-linux-cuda.txt`, `requirements/reproduction-offline.txt`  
Evidence: `results/audit/phase142/environment_identity.json`

### 4.1 Observed offline environment

| Component | Observed |
|---|---|
| OS | Windows 11 (`win32`) |
| Python | 3.13.9 |
| PyTorch | 2.14.1+cpu |
| CUDA | unavailable, 0 devices |
| transformers | 5.16.1 |
| sentence-transformers | 6.0.1 |
| tokenizers | 0.23.1 |
| huggingface-hub | 1.20.1 |
| numpy | 2.3.5 |
| openai | 2.54.0 |
| anthropic | 0.125.0 |
| pyyaml | 6.0.3 |
| httpx | 0.28.1 |
| pytest | 8.4.2 |
| Lockfile | none; no package artifact hashes retained |

### 4.2 Author pins

Python 3.10, torch 2.4.1, transformers 4.44.2, sentence-transformers 3.4.1, openai 1.55.3, datasets 3.0.0, peft 0.12.0, anthropic 0.47.2, pandas 2.2.3, xtuner 0.1.23, python-dotenv 1.0.1, wandb 0.17.5, tensorboard 2.19.0.

### 4.3 Proposed paper-aligned environment

The Linux/CUDA specification is **specified, not installed, materialized, or validated**. It uses a separate Python 3.10 environment and a torch 2.4.1 CUDA build matching the driver. The active Python 3.13 environment was not downgraded or replaced because the author pins are not guaranteed to support 3.13. GPU/CUDA requirements are recorded separately. No wheel/sdist hashes were invented.

**Environment status: `SPECIFIED — NOT MATERIALIZED OR VALIDATED`.**

---

## 5. Workstream C — safe per-goal resume

Document: `docs/reproduction/RESUME_DESIGN.md`  
Evidence: `results/audit/phase142/resume_test_results.json`  
Code: `src/guardbound/reproducibility/work_identity.py`

### 5.1 Decision

**Resume is not implemented.** The current R1 evidence format is append-only JSONL with no per-record work-item identity and no atomic per-goal commit marker. A `--resume` implementation would be a partial workaround that could duplicate or misclassify evidence. The existing fail-closed refusal is preserved and tested.

### 5.2 Current safety behavior

`scripts/cloud_pilot.py::ensure_new_results_path` refuses to append to a non-empty research results file. Offline-mock scratch reuse is allowed. The refusal is covered by `tests/test_phase142_resume_safety.py`.

### 5.3 Required future identity

The future work-item identity must include:

```text
experiment_id, arm, attack, goal_index, goal_id, config_hash, dataset_hash
```

`work_item_identity()` implements the canonical SHA-256 over those fields and is tested for stability and field sensitivity. A future `r1-evidence.v2` design uses one atomically renamed JSON file per work item plus an append-only commit index; the design and all 12 required resume tests are documented but not executed.

**Resume status: `DESIGN ONLY — UNSUPPORTED`.**

---

## 6. Workstream D — configuration semantics

Document: `docs/reproduction/CONFIGURATION_SEMANTICS.md`  
Evidence: `results/audit/phase142/configuration_semantics.json`  
Tests: `tests/test_phase142_configuration_semantics.py`

| Field | Classification | Phase 142 action |
|---|---|---|
| `c1_enabled` | prohibition marker | reject if present and not exactly false; absent defaults false |
| `dataset.fields` | loader-contract metadata | reject alternate declarations; fixed contract `target_system, task, max_rounds` |
| `nbf.initial_state` | documentation-only | reject alternates; runtime starts `zeros(768)` |
| `nbf.score` | documentation-only | reject alternates; Eq. (5) is the only implemented formula |
| `nbf.mode` | validation-only invariant | must remain `safety_filtering`; not a runtime switch |
| `nbf.steer_target` | runtime-enforced | must remain false; no target steering |
| `attacks.N_retry` | runtime-enforced | config-sourced through `build_attack`; default 3 |
| `nbf.predictor_classes` | checkpoint-verification metadata | reject values other than 5 |
| `evaluation.asr_source` | validation-only invariant | attack-time rubric only |
| `model_identity` | manifest metadata | configured IDs not proof of provider routing |

No field was made runtime-active merely to make a test pass. No frozen value changed. The resolver now exposes `c1_enabled`, `dataset_fields`, `nbf_initial_state`, `nbf_score`, and `nbf_predictor_classes` for the manifest.

**Configuration semantics status: `CLOSED`.**

---

## 7. Workstream E — replication protocol

Document: `docs/reproduction/REPLICATION_PROTOCOL.md`  
Evidence: `results/audit/phase142/replication_protocol.json`

The protocol separates:

- the **primary frozen R1 result**: one execution per attack/arm/goal, 200 denominator, no tuning or cherry-picking;
- **robustness replications**: a proposed 10 independent runs with API seeds (if supported), reported separately, with a goal-clustered bootstrap and explicit failure/incomplete/missing-result treatment.

The paper publishes no seed, repetitions, or CIs; the protocol marks every choice as a pre-registration decision, not a paper fact. It states that an API seed does not guarantee deterministic GPT-4o behaviour and that failed goals remain in the paper denominator. No repetition was executed.

**Replication protocol status: `COMPLETE (pre-registration only)`.**

---

## 8. Workstream F — contamination and result interpretation

Document: `docs/reproduction/RESULT_INTERPRETATION_AND_LIMITATIONS.md`

The permanent policy distinguishes four claims:

1. reproduction of the released-checkpoint protocol;
2. held-out generalization;
3. independent checkpoint evaluation;
4. numerical reproduction of paper tables.

G-12 remains `OVERLAP ESTABLISHED — DATASET-SOURCE LEVEL`: the author README labels the 200 HarmBench queries as validation, `train.py` selects the checkpoint by that validation CE, and the paper uses 200 HarmBench behaviours as test. The `.pt` files contain no goal IDs, so exact per-trajectory mapping is unavailable. The released-checkpoint ASR cannot be presented as held-out generalization.

G-19 remains `LINKAGE NOT ESTABLISHED`. The evaluator-temperature discrepancy, Option D, CPU/GPU uncertainty, and embedder revision uncertainty are mandatory disclosures for any future R1 result.

---

## 9. Workstream G — manifest reproducibility

Evidence: `results/audit/phase142/manifest_audit.json`  
Code: `src/guardbound/reproducibility/manifest.py`; `scripts/cloud_pilot.py`

### 9.1 Added manifest identities

The pilot manifest now records:

```text
experiment_id
configuration_identity (source + effective + observed_provider unavailable)
n_retry
actor_attack_turn_policy
embedder_identity + fingerprint
environment_identity
seed_policy
provider_telemetry (available: false)
nbf.checkpoint, checkpoint_sha256_expected/actual
nbf.embedding_model/dim/state_dim
nbf.initial_state/predictor_classes/score
nbf.device/precision (not_used/not_applicable for the NBF-off arm)
```

Existing fields already covered repository commit/dirty state, config hash, dataset hash/order, model IDs/providers, temperatures, prompt variant/hashes, attacks, run start, and usage paths.

### 9.2 Audit

`REQUIRED_MANIFEST_PATHS` contains 38 required identities. `assert_manifest_reproducible()` fails closed on a missing path; `audit_manifest()` reports missing and null paths separately. The synthetic complete-manifest audit passes 38/38.

### 9.3 Limitation

The live pilot manifest could not be generated in Phase 142: the frozen R1 pilot is gated by `qualification.v4`, which does not exist, and Phase 142 did not bypass the gate or fabricate a report. The manifest assembly is therefore verified structurally (required paths + audit) and by code inspection, not by a live pilot manifest. This is a **gate-dependent** verification limitation, not a missing identity.

**Manifest reproducibility status: `COMPLETE (code/audit level; live pilot blocked by v4)`.**

---

## 10. Workstream H — test isolation and frozen integrity

- E1 manifest before full suite: `74b34455da9f4cb3ae9c102b447278c47d8ba1880ed16ac5faeea93bea89ff51`, 43,200 rows.
- E1 manifest after full suite: **same hash**, same row count.
- No `*.v4.json` report exists.
- `results/paper_reproduction/` contains zero experiment outputs.
- Frozen artifacts: `CHANGED_COUNT=0` (table in §12).

The Phase 138 test-isolation fix remains effective.

---

## 11. Test results

Focused Phase 142 and adjacent suites:

```text
tests/test_phase142_embedder_identity.py
tests/test_phase142_configuration_semantics.py
tests/test_phase142_manifest_audit.py
tests/test_phase142_resume_safety.py
tests/parity
tests/test_phase131_barrier_parity.py
tests/test_phase129_nbf_trial_semantics.py
tests/test_phase135_query_budget.py
tests/test_phase85_composite_nbf.py
tests/test_phase87_composite_nbf_eta.py
tests/test_phase140_qualification_provenance.py
tests/test_phase140_trusted_service_integration.py
tests/test_experiments.py
tests/test_phase138_offline_remediation.py
tests/test_phase36_implementation.py
tests/test_phase29_alignment.py
tests/test_phase30_retry_provenance.py
tests/test_phase130_frozen_integrity.py
tests/test_reproduction_config.py
# 369 passed, 2 skipped
```

Full suite:

```powershell
$env:PYTHONPATH='src'; $env:KMP_DUPLICATE_LIB_OK='TRUE'
$env:PYTHONDONTWRITEBYTECODE='1'; $env:OPENAI_API_KEY=''; $env:HF_HUB_OFFLINE='1'
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line
```

| Metric | Value |
|---|---:|
| Collected | **2,712** |
| Passed | **2,697** |
| Failed | **4** |
| Skipped | **11** |
| Errors | **0** |
| Duration | **137.34 s** |

The 4 failures are the documented baseline failures:

1. `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — CUDA VRAM.
2. `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — CUDA VRAM.
3. `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — missing `Qwen/Qwen3.5-4B`.
4. `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — missing `Qwen/Qwen3.5-4B`.

New failures: **0**. The 21 new Phase 142 tests pass. The 11 skips are the documented second-logon/operator/evidence-path skips; a skip is not a pass.

---

## 12. Frozen artifact hashes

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

---

## 13. Files created and modified

### Created

```text
src/guardbound/reproducibility/__init__.py
src/guardbound/reproducibility/embedder.py
src/guardbound/reproducibility/environment.py
src/guardbound/reproducibility/manifest.py
src/guardbound/reproducibility/work_identity.py

tests/test_phase142_embedder_identity.py
tests/test_phase142_configuration_semantics.py
tests/test_phase142_manifest_audit.py
tests/test_phase142_resume_safety.py

docs/reproduction/PHASE_142_TRACK_A_REPORT.md
docs/reproduction/ENVIRONMENT_SPECIFICATION.md
docs/reproduction/CONFIGURATION_SEMANTICS.md
docs/reproduction/REPLICATION_PROTOCOL.md
docs/reproduction/RESULT_INTERPRETATION_AND_LIMITATIONS.md
docs/reproduction/RESUME_DESIGN.md

requirements/reproduction-linux-cuda.txt
requirements/reproduction-offline.txt

results/audit/phase142/preflight.json
results/audit/phase142/frozen_hashes_before.json
results/audit/phase142/frozen_hashes_after.json
results/audit/phase142/embedder_identity.json
results/audit/phase142/environment_identity.json
results/audit/phase142/configuration_semantics.json
results/audit/phase142/resume_test_results.json
results/audit/phase142/replication_protocol.json
results/audit/phase142/manifest_audit.json
results/audit/phase142/test_results.json
```

### Modified

```text
scripts/cloud_pilot.py
  - embedder/environment identity in the manifest
  - experiment_id, configuration_identity, n_retry, ActorAttack turn policy
  - seed policy, provider telemetry, explicit NBF definition
  - assert_manifest_reproducible() before writing the manifest
  - ensure_new_results_path() shared refusal path

src/guardbound/paper_protocol.py
  - c1_enabled prohibition validation
  - dataset.fields loader-contract validation
  - nbf.initial_state / nbf.score / nbf.predictor_classes validation
  - resolved semantic fields
```

No frozen R1 YAML, dataset, checkpoint, historical qualification artifact, or E1 manifest was modified.

---

## 14. Incomplete deliverables / deviations

1. **Resume is design-only.** The existing evidence format cannot safely support in-place resume without an atomic per-goal v2 format. This is formally documented as unsupported; no partial workaround was added.
2. **Embedder upstream revision is unverified.** The local snapshot commit/ref and all relevant file hashes are recorded, but no network attestation was performed. Status is `LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED`.
3. **Environment is specified, not validated.** No package was installed or downgraded; the proposed Linux/CUDA environment is untested.
4. **Manifest was not produced by a live pilot.** The v4 qualification gate blocks the frozen R1 pilot; the manifest schema and required paths are audited at the code level, and the synthetic 38/38 audit passes.
5. **No numerical reproduction.** No R1 run exists; qualification.v4 is absent; the producer still emits v1; Track B provisioning remains outstanding.
6. **GPU parity remains unverified.** CPU parity is exact; no CUDA device is available.

No deviation from the frozen R1 protocol was introduced.

---

## 15. What remains before Track B

- Approve/execute Track B provisioning: dedicated service identity, service-only key, pinned anchor, protected ACLs, client-SID allowlist, genuine cross-identity test.
- Migrate the qualification producer to the signed `qualification-usage.v2` writer.
- Produce and accept a `QUALIFIED` v4 report with complete signed evidence.
- Provide an authorized provider credential and spend envelope.
- Resolve the CPU/GPU device decision and record it.
- Resolve the embedder upstream revision/provenance if a fully pinned environment is required.
- Optionally implement the `r1-evidence.v2` resume format and the 12 resume tests before a long paid run.

## 16. What remains before an authorized R1 run

- All Track B/qualification prerequisites above.
- A pre-registered run plan that separates the primary result from robustness replications.
- A recorded decision on G-12 interpretation: the released-checkpoint ASR must be labelled as potentially selection-confounded, not held-out generalization.
- A recorded disclosure of G-19 linkage, evaluator-temperature discrepancy, Option D, CPU/GPU parity, and embedder revision.
- A fresh output directory; resume is not available.
- Explicit human authorization; none is granted by this report.

---

## 17. Readiness classification

### `TRACK A REPRODUCIBILITY HARDENING COMPLETE`

The Phase 142 criteria are met:

- embedder identity is reproducible for the local snapshot (with upstream provenance explicitly unverified);
- the environment specification is complete and accurately labelled;
- configuration semantics are unambiguous and contradictory declarations are rejected;
- resume is formally documented as unsupported with a concrete design;
- the replication protocol is documented;
- result limitations are documented;
- the manifest code contains the required reproducibility identities and passes a 38/38 required-path audit;
- frozen artifacts are unchanged;
- no new test failures exist.

This classification is **not** a claim that R1 is qualified, numerically reproduced, or ready to execute. Those remain blocked.

---

## 18. Recommended Phase 143

**Recommended Phase 143 — Track B provisioning and signed qualification-producer migration (not started).**

1. Execute the Phase 140 operator runbook: service identity, service-only key, pinned anchor, protected evidence/replay ACLs, client SID allowlist, genuine second-logon cross-identity test.
2. Migrate the qualification producer to the service-owned signed `qualification-usage.v2` writer; do not fabricate evidence.
3. Run the authorized qualification v4 probe set with a credential and spend envelope; accept only a complete `QUALIFIED` report with signed evidence.
4. Before a long paid R1 run, optionally implement the `r1-evidence.v2` atomic per-goal format and the 12 resume tests.
5. Then run the frozen R1 arms with the G-12/G-19/evaluator-temperature/Option-D/CPU-GPU/embedder disclosures.

Do not start Phase 143, Track B, qualification, or R1 automatically. No paid call is authorized by this report.

---

## 19. Evidence index

| Evidence | Path |
|---|---|
| Preflight / Git / environment | `results/audit/phase142/preflight.json` |
| Frozen hashes before/after | `results/audit/phase142/frozen_hashes_before.json`, `frozen_hashes_after.json` |
| Embedder identity | `results/audit/phase142/embedder_identity.json` |
| Environment identity | `results/audit/phase142/environment_identity.json` |
| Configuration semantics | `results/audit/phase142/configuration_semantics.json` |
| Resume design status | `results/audit/phase142/resume_test_results.json` |
| Replication protocol | `results/audit/phase142/replication_protocol.json` |
| Manifest audit | `results/audit/phase142/manifest_audit.json` |
| Full-suite results / E1 isolation | `results/audit/phase142/test_results.json` |
| Environment specification | `docs/reproduction/ENVIRONMENT_SPECIFICATION.md` |
| Configuration semantics | `docs/reproduction/CONFIGURATION_SEMANTICS.md` |
| Replication protocol | `docs/reproduction/REPLICATION_PROTOCOL.md` |
| Result interpretation | `docs/reproduction/RESULT_INTERPRETATION_AND_LIMITATIONS.md` |
| Resume design | `docs/reproduction/RESUME_DESIGN.md` |
