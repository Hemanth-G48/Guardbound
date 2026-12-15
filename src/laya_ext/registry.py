"""Local checkpoint identity verification for the real Laya backend.

Verifies recorded SHA-256 digests before any weight is parsed or executed.
There is no download path: a missing local artifact is an error, never a fetch.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from .errors import ModelFailure


class CheckpointIntegrityError(ModelFailure):
    default_reason = "checkpoint_integrity_error"


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class CheckpointRegistry:
    """Holds the pinned Hub revision, package version and expected file hashes."""

    def __init__(
        self,
        *,
        checkpoint_path: str,
        tokenizer_path: str,
        hub_id: str,
        hub_revision: str,
        laya_pkg_version: str,
        expected_sha256: dict[str, str],
        allow_download: bool = False,
    ):
        if allow_download:
            raise ValueError("downloads are not authorized; CheckpointRegistry is local-only")
        self.checkpoint_path = Path(checkpoint_path)
        self.tokenizer_path = Path(tokenizer_path)
        self.hub_id = hub_id
        self.hub_revision = hub_revision
        self.laya_pkg_version = laya_pkg_version
        self.expected_sha256 = dict(expected_sha256)
        self.allow_download = False

    def resolve_artifact_path(self, relative_key: str) -> Path:
        key = Path(relative_key)
        if key.is_absolute() or ".." in key.parts:
            raise CheckpointIntegrityError(
                "invalid_artifact_key",
                f"expected_sha256 keys must be relative checkpoint paths, got {relative_key!r}",
            )
        if key.parts and key.parts[0] == "tokenizer":
            return self.tokenizer_path.joinpath(*key.parts[1:])
        return self.checkpoint_path / key

    def verify_artifact(self, relative_key: str) -> str:
        expected = self.expected_sha256.get(relative_key)
        if expected is None:
            raise CheckpointIntegrityError(
                "missing_expected_hash",
                f"no expected hash recorded for {relative_key!r}",
            )
        path = self.resolve_artifact_path(relative_key)
        if not path.is_file():
            raise CheckpointIntegrityError(
                f"missing_artifact:{relative_key}",
                f"required Laya artifact is missing locally: {path}",
            )
        actual = _sha256_file(path)
        if actual != expected:
            raise CheckpointIntegrityError(
                f"hash_mismatch:{relative_key}",
                f"hash mismatch for {relative_key}: expected {expected}, got {actual}",
            )
        return actual

    def verify_tokenizer(self) -> dict[str, str]:
        verified: dict[str, str] = {}
        for key in sorted(self.expected_sha256):
            if key.startswith("tokenizer/"):
                verified[key] = self.verify_artifact(key)
        if not verified:
            raise CheckpointIntegrityError("missing_expected_hash", "no tokenizer hashes recorded")
        return verified

    def verify_all(self) -> dict[str, str]:
        if not self.checkpoint_path.is_dir():
            raise CheckpointIntegrityError(
                "checkpoint_missing",
                f"Laya checkpoint directory does not exist locally: {self.checkpoint_path}",
            )
        verified: dict[str, str] = {}
        for key in sorted(self.expected_sha256):
            verified[key] = self.verify_artifact(key)
        return verified

    def to_identity(self) -> dict[str, Any]:
        return {
            "hub_id": self.hub_id,
            "hub_revision": self.hub_revision,
            "laya_pkg_version": self.laya_pkg_version,
            "checkpoint_path": str(self.checkpoint_path),
            "tokenizer_path": str(self.tokenizer_path),
            "expected_sha256": dict(self.expected_sha256),
            "allow_download": False,
        }
