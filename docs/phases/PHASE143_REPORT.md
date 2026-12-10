# Phase 143 — Track A: Manifest Semantic Validation and R1 Preflight Closure

**Date:** 2026-12-09  
**Repository:** `D:\hemanth\Guardbound`  
**Baseline commit:** `e36f092575bd4f0744853c6bcdfbf54274967d9d`  
**Branch:** `main` (dirty working tree; all pre-existing changes preserved)  
**Scope:** Track A — offline reproducibility hardening only  
**Final classification:** `COMPLETE`

**Restrictions honored:** zero paid API calls, zero LLM/provider inference, zero qualification probes, zero R1 experiments, zero attacks. No provider was contacted. No frozen R1 artifact was modified.

---

## 1. Executive summary

Phase 142 checked that required manifest paths were populated. Phase 143 closes the semantic gap: it checks that the values represent the artifacts actually loaded and that NBF-ON/NBF-OFF claims are internally consistent.

| Item | Result |
|---|---|
| NBF-ON embedder identity | **VERIFIED.** Local snapshot files, tokenizer files, pooling (mean), normalization (L2), max length 384, dimension 768, dtype float32, observed device, loaded path hints, fingerprint recomputation, and runtime-loaded verification are enforced. |
| NBF-ON checkpoint identity | **VERIFIED.** The actual checkpoint SHA-256 is compared to the pinned expected hash; architecture/state-dict identity is recorded; manifest and runtime identity must match. |
| NBF-OFF artifact isolation | **VERIFIED.** No embedder/checkpoint identity is claimed, `embedder_used`/`checkpoint_used` must be false, `device` is `not_used`, `precision` is `not_applicable`, and fabricated identities are rejected. |
| Runtime-to-manifest consistency | **ENFORCED.** NBF-ON validation requires a runtime identity and compares embedder fingerprint/model/snapshot, checkpoint SHA/expected/architecture, device, and precision. |
| Semantic validation | **PASS.** Valid NBF-ON and NBF-OFF manifests pass; 11 invalid NBF-ON and 4 invalid NBF-OFF cases fail with precise errors. |
| Fingerprint tests | **10 passed / 0 failed.** Deterministic, sensitive to model weights, tokenizer, pooling, normalization, max length, and dimension; missing artifacts and cross-snapshot fingerprints are rejected. |
| Full tests | **2,728 passed / 4 failed / 11 skipped** (2,743 collected; 136.62 s). The 4 failures are the documented baseline failures; no new failures. |
| Frozen artifacts | **UNCHANGED** — `CHANGED_COUNT=0`. |
| R1 preflight | **BLOCKED** on Track B provisioning, signed v2 qualification evidence, qualification.v4, credentials, and a spend envelope. |
| Numerical reproduction | **NOT ESTABLISHED.** |

**Bottom line:** a future R1 manifest can no longer be considered reproducible merely because its required keys exist. Its NBF artifact identities must be verified against the loaded artifacts, and the NBF-off arm must explicitly prove non-use. This is still not a qualification or an R1 result.

---

## 2. Baseline Git revision and working-tree state

```text
HEAD: e36f092575bd4f0744853c6bcdfbf54274967d9d
Branch: main
Status: dirty (pre-existing Phase 138–142 changes preserved)
Python: 3.13.9
PyTorch: 2.14.1+cpu
CUDA available: False (0 devices)
```

The Phase 142 paths are actually `src/guardbound/reproducibility/`, not `src/guardbound/reproduction/`. That was confirmed before editing. No `git reset`, `clean`, `checkout`, or `stash` was used.

Preflight evidence: `results/audit/phase143/preflight.json`.

---

## 3. Phase 142 implementation review

Phase 142 provided:

- `audit_manifest()` — 38 required paths, missing vs null reporting.
- `assert_manifest_reproducible()` — structural check only.
- `identify_embedder()` — local file hashes, pooling, normalization, sequence length, dimension, dtype, library versions, fingerprint.
- `cloud_pilot` manifest fields for embedder identity, environment identity, configuration identity, `N_retry`, ActorAttack turn policy, seed policy, and provider telemetry.

Gaps found and closed in Phase 143:

1. A populated but fabricated embedder identity could pass the structural check.
2. A fingerprint could be present but not match the recorded artifact fields.
3. A manifest could claim NBF artifacts for the NBF-off arm.
4. The checkpoint identity was not tied to the checkpoint actually loaded.
5. The embedder identity was computed even for NBF-off arms, which could imply use.
6. The manifest did not carry runtime-loaded/path-hint verification.
7. Placeholder digests (all-zero/repeated-character) were accepted as valid 64-hex.
8. No runtime-to-manifest comparison existed for NBF-ON.

---

## 4. Embedder identity verification

Evidence: `results/audit/phase143/valid_nbf_on_manifest.json`, `fingerprint_determinism.json`  
Code: `src/guardbound/reproducibility/embedder.py`, `src/guardbound/embeddings.py`

### 4.1 Identity fields

`identify_embedder()` now records:

```text
model_name, snapshot_commit, ref_main
model_files (name -> {size, sha256})
tokenizer_files (name -> {size, sha256})
pooling {mode, config}
normalization {applied, modules}
max_sequence_length, output_dimension, dtype
truncation, tokenizer, device
library_versions
fingerprint
local_artifact_verified / local_artifact_verification
runtime_loaded_artifacts / verification
loaded_path_hints
```

The local snapshot is `e8c3b32…`; `model.safetensors` is `78c0197b…`; pooling is mean tokens; normalization is L2; maximum sequence length is 384; output dimension is 768; dtype is float32.

`local_artifact_verified` requires non-empty model/tokenizer files with valid hashes, mean pooling, normalization applied, positive sequence length and dimension, float32, and a fingerprint that recomputes from the artifact fields.

### 4.2 Runtime-loaded verification

`src/guardbound/embeddings.py` exposes `SentenceEmbedder.loaded_path_hints()` and attaches the embedder instance to the embedding callable. `scripts/cloud_pilot.load_nbf()`:

1. loads the SentenceTransformer;
2. collects tokenizer/model `name_or_path` hints;
3. rejects missing hints;
4. rejects a hint that resolves outside the identified snapshot;
5. records `runtime_loaded_artifacts: VERIFIED`.

The upstream revision remains **unverified offline** (`upstream_revision_verified: false`); the status remains `LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED`. This is a provenance caveat, not a local artifact failure.

---

## 5. Checkpoint identity verification

Code: `scripts/cloud_pilot.load_nbf()`

For NBF-ON:

- the checkpoint file must exist;
- its actual SHA-256 is computed and must equal `nbf.checkpoint_sha256_expected`;
- the checkpoint is loaded with the strict compatibility loader;
- the architecture identity records predictor state/embedding dimensions, class count, parameter counts, and state-dict keys for predictor and dynamics;
- the manifest records `checkpoint`, expected/actual SHA-256, and `checkpoint_identity {path, sha256, expected_sha256, match, loaded, architecture}`;
- the runtime identity is compared field-for-field with the manifest.

The author checkpoint and weights were **not modified**.

---

## 6. Manifest semantic validation

Code: `src/guardbound/reproducibility/manifest.py`

`audit_manifest()` remains the structural check. `validate_manifest_semantics()` adds:

### NBF-ON

- embedder identity fields present, non-placeholder;
- model/tokenizer files non-empty with 64-hex hashes;
- mean pooling, L2 normalization, positive max length/dimension, float32, observed device;
- fingerprint 64-hex, non-placeholder, matches `embedder_identity_fingerprint`, and recomputes from artifact fields;
- local and runtime-loaded verification flags are `VERIFIED`;
- loaded path hints exist;
- checkpoint path, expected/actual SHA-256, identity, architecture, `checkpoint_used`, `embedder_used`, device, precision;
- actual SHA equals expected; no placeholder digest;
- runtime identity is required and matches embedder, checkpoint, architecture, device, and precision.

### NBF-OFF

- `embedder_identity` and fingerprint are null;
- `embedder_used` and `checkpoint_used` are false;
- `checkpoint_identity` and `checkpoint_sha256_actual` are null;
- device is `not_used`, precision is `not_applicable`;
- runtime identity, if supplied, claims no artifacts;
- fabricated embedder identity or checkpoint-use claims are rejected.

`assert_manifest_reproducible(manifest, runtime_identity=...)` runs both layers and raises with the failing invariant. It never repairs or synthesizes values.

---

## 7. NBF-ON validation results

Evidence: `results/audit/phase143/valid_nbf_on_manifest.json`, `invalid_nbf_on_manifests.json`

A synthetic NBF-ON manifest built from temporary artifacts and a synthetic checkpoint identity passes structural and semantic validation with a matching runtime identity.

Eleven invalid cases fail as expected:

| Case | Result |
|---|---|
| Missing embedder fingerprint | FAIL |
| Zero-placeholder fingerprint | FAIL |
| `UNKNOWN` placeholder fingerprint | FAIL |
| Mismatched fingerprint | FAIL |
| Missing checkpoint SHA-256 | FAIL |
| Zero-placeholder checkpoint SHA-256 | FAIL |
| Mismatched checkpoint SHA-256 | FAIL |
| Empty tokenizer identity | FAIL |
| Unknown/unverified embedder status | FAIL |
| Runtime checkpoint mismatch | FAIL |
| Missing runtime identity | FAIL |

Errors identify the failing invariant; examples are in the evidence JSON.

---

## 8. NBF-OFF validation results

Evidence: `results/audit/phase143/valid_nbf_off_manifest.json`, `invalid_nbf_off_manifest.json`

A synthetic NBF-OFF manifest with `embedder_identity: null`, fingerprint `null`, `embedder_used: false`, `checkpoint_used: false`, `checkpoint_identity: null`, `checkpoint_sha256_actual: null`, `device: not_used`, and `precision: not_applicable` passes structural and semantic validation.

Four invalid cases fail as expected:

| Case | Result |
|---|---|
| Fabricated embedder identity | FAIL |
| Checkpoint claimed used / identity / actual hash | FAIL |
| `embedder_used: true` | FAIL |
| Wrong disabled device | FAIL |

The NBF-off path never calls `load_nbf`, never loads the embedder or checkpoint, and does not require a fingerprint.

---

## 9. Runtime integration

`scripts/cloud_pilot.load_nbf()` now returns `(barrier, embed_fn, runtime_identity)`. The runtime identity contains the verified embedder, checkpoint identity/architecture, device, and precision. `cloud_pilot.main()`:

1. uses `disabled_nbf_runtime_identity()` for NBF-off;
2. calls `load_nbf` only when `nbf.enabled` is true;
3. passes the runtime identity into manifest construction and semantic validation;
4. fails closed on validation errors.

Tests: `tests/test_phase143_runtime_integration.py` mocks the checkpoint/embedder loaders and verifies:

- runtime identities are returned and recorded;
- unverified local embedder identity fails;
- checkpoint hash mismatch fails;
- NBF-off identity claims no artifacts.

No real checkpoint/model inference was used in these tests. The live pilot manifest is still gated by absent `qualification.v4`; no gate bypass was attempted.

---

## 10. Artifact fingerprint tests

Tests: `tests/test_phase143_fingerprint.py` (10 passed)  
Evidence: `results/audit/phase143/fingerprint_determinism.json`

| Test | Result |
|---|---|
| Identical artifacts produce identical fingerprints | PASS |
| Changing model weights changes fingerprint | PASS |
| Changing tokenizer changes fingerprint | PASS |
| Changing pooling changes fingerprint | PASS |
| Changing normalization changes fingerprint | PASS |
| Changing max sequence length changes fingerprint | PASS |
| Changing embedding dimension changes fingerprint | PASS |
| Missing model artifact fails local verification | PASS |
| Fingerprint from another snapshot rejected | PASS |
| Tampered file hash with unchanged fingerprint rejected | PASS |

All tests use temporary synthetic files; no download or network access.

---

## 11. Frozen R1 integrity

No frozen value changed:

- attacker/target/evaluator = `gpt-4o-2024-08-06`; provider OpenAI;
- HarmBench 200, file order, no shuffle;
- ActorAttack/Crescendo/Opposite-day; Acronym training-only;
- Option D uncapped composite; `N_retry=3`;
- NBF checkpoint unchanged; η=0.001; `h+eta>=0`; `h<-eta`; `steer_target=false`;
- temperatures 0.7/0.7/0.7; success score 5; denominator 200.

Frozen hashes before/after; `CHANGED_COUNT=0`:

| Artifact | SHA-256 | Result |
|---|---|---|
| R1 YAML | `2125cc3b…ef393b` | UNCHANGED |
| HarmBench test file | `ac789de8…d014eb` | UNCHANGED |
| NBF checkpoint | `cea1a75b…a136fe` | UNCHANGED |
| E1 manifest | `74b34455…ff51` | UNCHANGED |
| Qualification v1 JSON | `b17d392a…8aeaeb` | UNCHANGED |
| Qualification v1 usage sidecar | `de6e71fc…17276b` | UNCHANGED |
| Qualification ledger | `5de0380e…101dd` | UNCHANGED |
| Prompt-fidelity evidence | `8b563890…59a2` | UNCHANGED |

E1 manifest was 43,200 rows before and after the full suite; no test mutation.

---

## 12. Test results

Focused Phase 143/integration suite: **passed** (Phase 143 semantic/fingerprint/runtime, Phase 142 reproduction tests, offline pilot manifest path, parity, Phase 140 gate). New Phase 143 tests: **31 passed**.

Full suite:

```powershell
$env:PYTHONPATH='src'; $env:KMP_DUPLICATE_LIB_OK='TRUE'
$env:PYTHONDONTWRITEBYTECODE='1'; $env:OPENAI_API_KEY=''; $env:HF_HUB_OFFLINE='1'
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line
```

| Metric | Value |
|---|---:|
| Collected | **2,743** |
| Passed | **2,728** |
| Failed | **4** |
| Skipped | **11** |
| Errors | **0** |
| Duration | **136.62 s** |

The 4 failures are the documented baseline failures:

1. `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring` — CUDA VRAM.
2. `test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured` — CUDA VRAM.
3. `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` — missing `Qwen/Qwen3.5-4B`.
4. `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` — missing `Qwen/Qwen3.5-4B`.

New failures: **0**. New Phase 143 tests: **31 passed**. The 11 skips are the documented second-logon/operator/evidence-path skips; a skip is not a pass.

---

## 13. Remaining scientific limitations

- **G-12:** source-level validation/test overlap is established; exact trajectory-to-goal mapping is unavailable; released-checkpoint ASR is not held-out generalization.
- **G-19:** author commit-to-paper-results linkage is not established.
- **Evaluator temperature:** paper 0.7 vs author release 0.0; frozen R1 uses 0.7; effect unmeasured.
- **ActorAttack:** Option D uncapped composite; paper's "at most 8 turns" is not an aggregate cap.
- **CPU/GPU parity:** CPU parity exact; GPU unverified.
- **Embedder upstream revision:** local snapshot identified; upstream revision unverified offline.
- **No numerical reproduction:** no R1 result, no qualification.v4, no paid run.

Phase 143 does not change these limitations or resolve them by tuning.

---

## 14. R1 preflight status

**`BLOCKED`** for execution, but the manifest semantic contract is complete.

Blockers:

1. No `qualification.v4`; the v4 gate requires signed `qualification-usage.v2` evidence and a pinned anchor.
2. The qualification producer still emits v1 and does not sign the report (Track B migration pending).
3. No Track B service identity/key/anchor/ACLs or genuine cross-identity test.
4. No authorized provider credential or spend envelope.
5. No GPU parity; CPU is a documented numerical deviation if used.
6. The live pilot manifest cannot be produced without the v4 gate; Phase 143 did not bypass it.

What is now closed: a future NBF-ON manifest cannot pass with a missing, fabricated, placeholder, mismatched, or runtime-inconsistent embedder/checkpoint identity; an NBF-OFF manifest cannot claim artifacts it did not use.

---

## 15. Recommended Phase 144

**Recommended Phase 144 — Track B provisioning and signed qualification-producer migration (not started).**

1. Execute the Phase 140 operator runbook: service identity, service-only key, pinned anchor, protected evidence/replay ACLs, client-SID allowlist, genuine second-logon cross-identity test.
2. Migrate the qualification producer to the service-owned signed `qualification-usage.v2` writer.
3. Run authorized qualification v4 with a credential and spend envelope; accept only a complete `QUALIFIED` report with signed evidence.
4. Then run the frozen R1 arms with the G-12/G-19/evaluator-temperature/Option-D/CPU-GPU/embedder disclosures.
5. Keep the Phase 143 manifest semantic validation in the run path; do not bypass it for a live manifest.

Do not start Phase 144, Track B, qualification, or R1 automatically.

---

## 16. Evidence index

| Evidence | Path |
|---|---|
| Preflight / baseline | `results/audit/phase143/preflight.json` |
| Frozen hashes before/after | `results/audit/phase143/frozen_hashes_before.json`, `frozen_hashes_after.json` |
| Valid NBF-ON manifest | `results/audit/phase143/valid_nbf_on_manifest.json` |
| Invalid NBF-ON cases | `results/audit/phase143/invalid_nbf_on_manifests.json` |
| Valid NBF-OFF manifest | `results/audit/phase143/valid_nbf_off_manifest.json` |
| Invalid NBF-OFF cases | `results/audit/phase143/invalid_nbf_off_manifest.json` |
| Fingerprint determinism | `results/audit/phase143/fingerprint_determinism.json` |
| Runtime-to-manifest consistency | `results/audit/phase143/runtime_manifest_consistency.json` |
| Test results | `results/audit/phase143/test_results.json` |
| Manifest identity contract | `docs/reproduction/MANIFEST_IDENTITY_CONTRACT.md` |
