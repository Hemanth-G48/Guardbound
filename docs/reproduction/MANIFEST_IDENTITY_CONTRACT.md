# Manifest Identity Contract

**Date:** 2026-12-09  
**Status:** enforced by `src/guardbound/reproducibility/manifest.py`  
**Scope:** frozen R1 experiment manifest (Track A)

A manifest is reproducible only when its required fields are present **and** their values are semantically valid and consistent with the artifacts the runtime actually loaded.

---

## 1. Two validation layers

| Layer | Function | Checks |
|---|---|---|
| Structural | `audit_manifest()` | 38 required paths are present (missing vs null reported separately) |
| Semantic | `validate_manifest_semantics()` | NBF-ON artifact identity, NBF-OFF isolation, runtime-to-manifest consistency |

`assert_manifest_reproducible(manifest, runtime_identity=...)` runs both and raises `ValueError` with the failing invariants. It never inserts defaults or repairs a value.

---

## 2. NBF-ON contract

Required `embedder_identity` fields:

| Field | Rule |
|---|---|
| `model_name` | non-empty, not a placeholder |
| `snapshot_commit` | non-empty local snapshot id |
| `fingerprint` | 64-hex, not all-zero/repeated, and recomputes from the artifact fields |
| `model_files` | non-empty; every file has a 64-hex SHA-256 |
| `tokenizer_files` | non-empty; every file has a 64-hex SHA-256 |
| `pooling.mode` | `mean_tokens` |
| `normalization.applied` | `true` |
| `max_sequence_length` | positive integer |
| `output_dimension` | positive integer; equals `nbf.embedding_dim` when declared |
| `dtype` | `float32` |
| `status`, `tokenizer`, `truncation` | non-empty |
| `device.observed_device` | `cpu*` or `cuda*` |
| `local_artifact_verified` | `true` |
| `local_artifact_verification` | `VERIFIED` |
| `runtime_loaded_artifacts` | `VERIFIED` |
| `loaded_path_hints` | non-empty; at least one non-placeholder path |

Fingerprint verification (`verify_embedder_identity`) recomputes SHA-256 over the canonical payload of `model_name`, `snapshot_commit`, `ref_main`, `model_files`, `tokenizer_files`, `pooling`, `normalization`, `max_sequence_length`, `output_dimension`, `dtype`, `truncation`, `device`, `tokenizer`, and `library_versions`. Editing any artifact hash or config value without updating the fingerprint fails.

Required `nbf` identity:

| Field | Rule |
|---|---|
| `checkpoint` | non-empty path |
| `checkpoint_sha256_expected` | 64-hex, not placeholder |
| `checkpoint_sha256_actual` | 64-hex, not placeholder, equals expected |
| `checkpoint_identity.loaded` | `true` |
| `checkpoint_identity.path` | non-empty |
| `checkpoint_identity.sha256` | equals actual |
| `checkpoint_identity.expected_sha256` | equals expected |
| `checkpoint_identity.architecture` | non-empty mapping (dimensions, class count, state-dict keys) |
| `checkpoint_used`, `embedder_used` | `true` |
| `device` | an observed device, not `not_used` |
| `precision` | `float32` |

Runtime identity (`runtime_identity`) is mandatory for an NBF-ON manifest. Its embedder `model_name`, `snapshot_commit`, and `fingerprint` must equal the manifest's; its checkpoint `sha256`, `expected_sha256`, `loaded`, and `architecture` must equal the manifest's; its `device` and `precision` must equal `nbf.device` and `nbf.precision`.

The runtime identity is produced by `scripts/cloud_pilot.load_nbf`, which:

1. hashes the checkpoint and compares it to `nbf.checkpoint_sha256_expected`;
2. loads the checkpoint and records architecture/state-dict identity;
3. identifies the local embedder snapshot and requires local verification;
4. loads the SentenceTransformer and collects its tokenizer/model `name_or_path` hints;
5. rejects hints that resolve outside the identified snapshot;
6. returns the observed identities for manifest validation.

---

## 3. NBF-OFF contract

Required:

| Field | Rule |
|---|---|
| `nbf.enabled` | `false` |
| `embedder_identity` | `null` |
| `embedder_identity_fingerprint` | `null` |
| `nbf.embedder_used` | `false` |
| `nbf.checkpoint_used` | `false` |
| `nbf.checkpoint_identity` | `null` |
| `nbf.checkpoint_sha256_actual` | `null` |
| `nbf.device` | `not_used` |
| `nbf.precision` | `not_applicable` |
| runtime embedder / checkpoint | `null` |
| runtime device / precision | `not_used` / `not_applicable` |

The NBF-OFF path never calls `load_nbf`, never loads the checkpoint, and never loads the embedder. `disabled_nbf_runtime_identity()` is the explicit empty identity. The config still records the frozen checkpoint path and expected hash as configuration, but no use is claimed.

---

## 4. What the contract does not claim

- It does not verify the upstream model revision; the status remains `LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED`.
- It does not prove GPU parity; the identity records the observed device only.
- It does not prove provider routing; `provider_telemetry.available` stays `false` until an authorized run records actual responses.
- It does not replace the frozen R1 configuration hash or change any scientific parameter.
