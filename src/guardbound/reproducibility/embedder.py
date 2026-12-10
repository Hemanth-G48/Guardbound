"""Offline identity record for the sentence-transformer embedder.

The record is descriptive: it reads the local Hugging Face snapshot, hashes the
files that determine the embedding function, and records the pooling,
normalization, truncation, dimension, dtype, and library versions. It never
downloads, updates, or loads the model, and it never changes embedding
semantics.

The upstream revision is labelled unverified because this module performs no
network access and the local cache ref is not remote attestation.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

DEFAULT_MODEL = "sentence-transformers/all-mpnet-base-v2"
EXPECTED_MPNET_MODEL_SHA256 = (
    "78c0197b6159d92658e319bc1d72e4c73a9a03dd03815e70e555c5ef05615658")
EXPECTED_MPNET_SNAPSHOT = "e8c3b32edf5434bc2275fc9bab85f82640a19130"
LOCAL_STATUS = "LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED"
NOT_FOUND_STATUS = "LOCAL SNAPSHOT NOT FOUND"
LOCAL_VERIFICATION_VERIFIED = "VERIFIED"
LOCAL_VERIFICATION_FAILED = "FAILED"
RUNTIME_NOT_LOADED = "NOT_LOADED"
RUNTIME_VERIFIED = "VERIFIED"
RUNTIME_UNVERIFIED = "UNVERIFIED"

_ALIASES = {
    "mpnet": "sentence-transformers/all-mpnet-base-v2",
    "all-mpnet-base-v2": "sentence-transformers/all-mpnet-base-v2",
    "distilroberta": "sentence-transformers/all-distilroberta-v1",
    "all-distilroberta-v1": "sentence-transformers/all-distilroberta-v1",
}
_MODEL_SUFFIXES = (".safetensors", ".bin", ".pt", ".pth")
_TOKENIZER_NAMES = (
    "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json",
    "vocab.txt", "merges.txt", "added_tokens.json",
)


def canonical_model_name(name: str) -> str:
    return _ALIASES.get(str(name), str(name))


def _package(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "absent"


def _hub_cache_root() -> Path:
    explicit = os.environ.get("HF_HUB_CACHE") or os.environ.get(
        "HUGGINGFACE_HUB_CACHE")
    if explicit:
        return Path(explicit)
    home = os.environ.get("HF_HOME")
    if home:
        return Path(home) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def locate_snapshot(
    model_name: str = DEFAULT_MODEL, *, cache_root: str | Path | None = None,
) -> tuple[Path | None, Path | None, str | None]:
    """Return ``(snapshot_dir, model_dir, ref_main)`` for the local cache."""
    canonical = canonical_model_name(model_name)
    model_dir = Path(cache_root or _hub_cache_root()) / (
        "models--" + canonical.replace("/", "--"))
    ref_path = model_dir / "refs" / "main"
    ref_main = None
    if ref_path.is_file():
        try:
            ref_main = ref_path.read_text(encoding="utf-8").strip() or None
        except OSError:
            ref_main = None
    snapshots = model_dir / "snapshots"
    if ref_main:
        candidate = snapshots / ref_main
        if candidate.is_dir():
            return candidate, model_dir, ref_main
    if snapshots.is_dir():
        candidates = sorted(
            (path for path in snapshots.iterdir() if path.is_dir()),
            key=lambda path: (path.stat().st_mtime, path.name),
        )
        if candidates:
            return candidates[-1], model_dir, ref_main
    return None, model_dir, ref_main


def _file_hashes(snapshot: Path) -> dict[str, dict[str, Any]]:
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(snapshot.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(snapshot).as_posix()
        files[relative] = {
            "size": path.stat().st_size,
            "sha256": _sha256(path),
        }
    return files


def _pooling(snapshot: Path) -> dict[str, Any]:
    config = _read_json(snapshot / "1_Pooling" / "config.json")
    if not isinstance(config, dict):
        return {"available": False, "mode": None, "config": None}
    modes = [
        name for name in (
            "pooling_mode_cls_token", "pooling_mode_mean_tokens",
            "pooling_mode_max_tokens", "pooling_mode_mean_sqrt_len_tokens",
        )
        if config.get(name) is True
    ]
    mode = (
        "mean_tokens" if "pooling_mode_mean_tokens" in modes
        else "cls_token" if "pooling_mode_cls_token" in modes
        else "max_tokens" if "pooling_mode_max_tokens" in modes
        else "mean_sqrt_len_tokens" if "pooling_mode_mean_sqrt_len_tokens" in modes
        else "unknown")
    return {"available": True, "mode": mode, "config": config}


def _modules(snapshot: Path) -> list[dict[str, Any]]:
    value = _read_json(snapshot / "modules.json")
    return value if isinstance(value, list) else []


def _normalization(modules: list[dict[str, Any]]) -> dict[str, Any]:
    names = [
        str(module.get("type", "")) for module in modules
        if isinstance(module, dict)
    ]
    applied = any(name.endswith("Normalize") for name in names)
    return {
        "applied": applied,
        "modules": names,
        "note": (
            "SentenceTransformer applies L2 normalization when the "
            "2_Normalize module is present."),
    }


def _max_sequence_length(snapshot: Path) -> int | None:
    sentence_bert = _read_json(snapshot / "sentence_bert_config.json")
    if isinstance(sentence_bert, dict) and sentence_bert.get("max_seq_length"):
        return int(sentence_bert["max_seq_length"])
    config = _read_json(snapshot / "config.json")
    if isinstance(config, dict) and config.get("max_position_embeddings"):
        return int(config["max_position_embeddings"])
    return None


def _output_dimension(snapshot: Path, pooling: dict[str, Any]) -> int | None:
    config = _read_json(snapshot / "config.json")
    if isinstance(config, dict) and config.get("hidden_size"):
        return int(config["hidden_size"])
    if pooling.get("config") and pooling["config"].get("word_embedding_dimension"):
        return int(pooling["config"]["word_embedding_dimension"])
    return None


def _fingerprint(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _fingerprint_payload(identity: dict[str, Any]) -> dict[str, Any]:
    """The exact payload covered by the embedder fingerprint."""
    return {
        "model_name": identity.get("model_name"),
        "snapshot_commit": identity.get("snapshot_commit"),
        "ref_main": identity.get("ref_main"),
        "model_files": identity.get("model_files"),
        "tokenizer_files": identity.get("tokenizer_files"),
        "pooling": identity.get("pooling"),
        "normalization": identity.get("normalization"),
        "max_sequence_length": identity.get("max_sequence_length"),
        "output_dimension": identity.get("output_dimension"),
        "dtype": identity.get("dtype"),
        "truncation": identity.get("truncation"),
        "device": identity.get("device"),
        "tokenizer": identity.get("tokenizer"),
        "library_versions": identity.get("library_versions"),
    }


def verify_embedder_identity(identity: dict[str, Any]) -> bool:
    """Recompute the fingerprint from the identity's own artifact fields."""
    fingerprint = identity.get("fingerprint")
    if not isinstance(fingerprint, str) or len(fingerprint) != 64:
        return False
    try:
        expected = _fingerprint(_fingerprint_payload(identity))
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(expected, fingerprint)


def mark_runtime_loaded(
    identity: dict[str, Any],
    *,
    loaded_path_hints: dict[str, Any],
    device: str,
) -> dict[str, Any]:
    """Attach the loader's observed path hints and runtime verification state."""
    updated = dict(identity)
    updated["loaded_path_hints"] = dict(loaded_path_hints or {})
    updated["runtime_device"] = str(device)
    updated["runtime_loaded_artifacts"] = (
        RUNTIME_VERIFIED if loaded_path_hints else RUNTIME_UNVERIFIED)
    updated["verification"] = {
        **dict(identity.get("verification") or {}),
        "local_artifacts": identity.get(
            "local_artifact_verification", LOCAL_VERIFICATION_FAILED),
        "runtime_loaded_artifacts": updated["runtime_loaded_artifacts"],
        "upstream_revision": "UNVERIFIED",
    }
    return updated


def identify_embedder(
    model_name: str = DEFAULT_MODEL,
    *,
    snapshot_dir: str | Path | None = None,
    cache_root: str | Path | None = None,
) -> dict[str, Any]:
    """Return the local embedder identity without loading the model."""
    canonical = canonical_model_name(model_name)
    if snapshot_dir is not None:
        snapshot = Path(snapshot_dir)
        model_dir = None
        ref_main = None
    else:
        snapshot, model_dir, ref_main = locate_snapshot(
            canonical, cache_root=cache_root)

    versions = {
        "sentence-transformers": _package("sentence-transformers"),
        "transformers": _package("transformers"),
        "tokenizers": _package("tokenizers"),
        "torch": _package("torch"),
        "huggingface-hub": _package("huggingface-hub"),
        "numpy": _package("numpy"),
    }
    try:
        import torch

        cuda_available = bool(torch.cuda.is_available())
        torch_version = str(torch.__version__)
    except Exception:  # noqa: BLE001 - metadata must not fail the manifest
        cuda_available = False
        torch_version = versions["torch"]

    if snapshot is None or not snapshot.is_dir():
        return {
            "status": NOT_FOUND_STATUS,
            "model_name": canonical,
            "snapshot_commit": None,
            "ref_main": None,
            "upstream_revision_verified": False,
            "model_dir": str(model_dir) if model_dir else None,
            "error": "local Hugging Face snapshot was not found",
            "fingerprint": None,
            "local_artifact_verified": False,
            "local_artifact_verification": LOCAL_VERIFICATION_FAILED,
            "runtime_loaded_artifacts": RUNTIME_NOT_LOADED,
            "verification": {
                "local_artifacts": LOCAL_VERIFICATION_FAILED,
                "runtime_loaded_artifacts": RUNTIME_NOT_LOADED,
                "upstream_revision": "UNVERIFIED",
            },
            "library_versions": versions,
        }

    files = _file_hashes(snapshot)
    pooling = _pooling(snapshot)
    modules = _modules(snapshot)
    normalization = _normalization(modules)
    max_seq_length = _max_sequence_length(snapshot)
    output_dimension = _output_dimension(snapshot, pooling)
    model_files = {
        name: info for name, info in files.items()
        if name.endswith(_MODEL_SUFFIXES)
    }
    tokenizer_files = {
        name: info for name, info in files.items()
        if Path(name).name in _TOKENIZER_NAMES
    }
    payload = {
        "model_name": canonical,
        "snapshot_commit": snapshot.name,
        "ref_main": ref_main,
        "model_files": model_files,
        "tokenizer_files": tokenizer_files,
        "pooling": pooling,
        "normalization": normalization,
        "max_sequence_length": max_seq_length,
        "output_dimension": output_dimension,
        "dtype": "float32",
        "truncation": (
            "sentence-transformers encode() truncates to max_seq_length"),
        "device": {
            "policy": (
                "sentence-transformers default: CUDA if available, else CPU"),
            "observed_cuda_available": cuda_available,
            "observed_device": "cuda" if cuda_available else "cpu",
        },
        "tokenizer": (
            "AutoTokenizer loaded from the local snapshot; no revision is "
            "independently verified"),
        "library_versions": {**versions, "torch_runtime": torch_version},
    }
    fingerprint = _fingerprint(payload)
    identity = {
        "status": LOCAL_STATUS,
        "model_name": canonical,
        "snapshot_commit": snapshot.name,
        "ref_main": ref_main,
        "snapshot_dir": str(snapshot),
        "model_dir": str(model_dir) if model_dir else None,
        "upstream_revision_verified": False,
        "model_files": model_files,
        "tokenizer_files": tokenizer_files,
        "all_file_hashes": files,
        "pooling": pooling,
        "normalization": normalization,
        "max_sequence_length": max_seq_length,
        "output_dimension": output_dimension,
        "dtype": "float32",
        "truncation": payload["truncation"],
        "device": payload["device"],
        "tokenizer": payload["tokenizer"],
        "library_versions": payload["library_versions"],
        "fingerprint": fingerprint,
        "expected_mpnet_model_sha256": EXPECTED_MPNET_MODEL_SHA256,
        "expected_mpnet_snapshot": EXPECTED_MPNET_SNAPSHOT,
        "loaded_path_hints": {},
    }
    required_files_ok = all(
        isinstance(info, dict)
        and isinstance(info.get("sha256"), str)
        and len(info["sha256"]) == 64
        for info in (*model_files.values(), *tokenizer_files.values())
    )
    local_verified = bool(
        model_files
        and tokenizer_files
        and required_files_ok
        and pooling.get("mode") == "mean_tokens"
        and normalization.get("applied") is True
        and isinstance(max_seq_length, int) and max_seq_length > 0
        and isinstance(output_dimension, int) and output_dimension > 0
        and identity["dtype"] == "float32"
        and verify_embedder_identity(identity)
    )
    identity["local_artifact_verified"] = local_verified
    identity["local_artifact_verification"] = (
        LOCAL_VERIFICATION_VERIFIED if local_verified
        else LOCAL_VERIFICATION_FAILED)
    identity["runtime_loaded_artifacts"] = RUNTIME_NOT_LOADED
    identity["verification"] = {
        "local_artifacts": identity["local_artifact_verification"],
        "runtime_loaded_artifacts": RUNTIME_NOT_LOADED,
        "upstream_revision": "UNVERIFIED",
    }
    return identity
