"""Checkpoint registry tests: local hash verification, no downloads."""
from __future__ import annotations

import pytest

from laya_ext.constants import PINNED_HUB_REVISION
from laya_ext.errors import ModelFailure
from laya_ext.registry import CheckpointIntegrityError, CheckpointRegistry

from .support import make_fake_checkpoint


def registry_for(tmp_path, hashes=None):
    root, tok, computed = make_fake_checkpoint(tmp_path)
    return (
        CheckpointRegistry(
            checkpoint_path=str(root),
            tokenizer_path=str(tok),
            hub_id="convaiinnovations/laya",
            hub_revision=PINNED_HUB_REVISION,
            laya_pkg_version="0.6.0",
            expected_sha256=hashes if hashes is not None else computed,
        ),
        root,
        tok,
        computed,
    )


class TestCheckpointRegistry:
    def test_verify_all_and_tokenizer(self, tmp_path):
        registry, _, _, hashes = registry_for(tmp_path)
        assert registry.verify_all() == hashes
        tokenizer_hashes = registry.verify_tokenizer()
        assert set(tokenizer_hashes) == {"tokenizer/tokenizer.json", "tokenizer/tokenizer_config.json"}

    def test_hash_mismatch_refuses_artifact(self, tmp_path):
        registry, root, _, _ = registry_for(tmp_path)
        (root / "model.safetensors").write_bytes(b"tampered")
        with pytest.raises(CheckpointIntegrityError) as exc:
            registry.verify_all()
        assert exc.value.reason == "hash_mismatch:model.safetensors"
        assert isinstance(exc.value, ModelFailure)

    def test_missing_artifact_refused(self, tmp_path):
        registry, root, _, _ = registry_for(tmp_path)
        (root / "config.json").unlink()
        with pytest.raises(CheckpointIntegrityError) as exc:
            registry.verify_all()
        assert exc.value.reason == "missing_artifact:config.json"

    def test_missing_checkpoint_directory_refused(self, tmp_path):
        registry, _, _, _ = registry_for(tmp_path)
        registry.checkpoint_path = tmp_path / "does-not-exist"
        with pytest.raises(CheckpointIntegrityError) as exc:
            registry.verify_all()
        assert exc.value.reason == "checkpoint_missing"

    def test_downloads_refused_at_construction(self, tmp_path):
        with pytest.raises(ValueError):
            CheckpointRegistry(
                checkpoint_path=str(tmp_path),
                tokenizer_path=str(tmp_path),
                hub_id="convaiinnovations/laya",
                hub_revision=PINNED_HUB_REVISION,
                laya_pkg_version="0.6.0",
                expected_sha256={},
                allow_download=True,
            )

    def test_path_traversal_key_refused(self, tmp_path):
        registry, _, _, _ = registry_for(tmp_path)
        with pytest.raises(CheckpointIntegrityError) as exc:
            registry.resolve_artifact_path("../outside")
        assert exc.value.reason == "invalid_artifact_key"

    def test_missing_expected_hash_refused(self, tmp_path):
        registry, _, _, _ = registry_for(tmp_path)
        with pytest.raises(CheckpointIntegrityError) as exc:
            registry.verify_artifact("not-recorded.bin")
        assert exc.value.reason == "missing_expected_hash"
