"""Phase 143 — NBF-ON/NBF-OFF manifest semantic validation."""
from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from guardbound.reproducibility.manifest import (  # noqa: E402
    assert_manifest_reproducible,
    audit_manifest,
    validate_manifest_semantics,
)
from tests.phase143_support import (  # noqa: E402
    fake_embedder_snapshot,
    nbf_off_manifest,
    nbf_on_manifest,
    runtime_embedder,
)


def _semantics(manifest, runtime=None):
    return validate_manifest_semantics(manifest, runtime_identity=runtime)


# --------------------------------------------------------------------------- #
# NBF ON
# --------------------------------------------------------------------------- #

def test_nbf_on_valid_manifest_passes(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    assert audit_manifest(manifest)["ok"] is True
    assert _semantics(manifest, runtime)["ok"] is True
    assert_manifest_reproducible(manifest, runtime_identity=runtime)


def test_nbf_on_missing_fingerprint_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    manifest["embedder_identity"]["fingerprint"] = None
    manifest["embedder_identity_fingerprint"] = None
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("fingerprint" in error for error in result["errors"])
    with pytest.raises(ValueError, match="fingerprint"):
        assert_manifest_reproducible(manifest, runtime_identity=runtime)


def test_nbf_on_placeholder_fingerprint_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    manifest["embedder_identity"]["fingerprint"] = "UNKNOWN"
    manifest["embedder_identity_fingerprint"] = "UNKNOWN"
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("fingerprint" in error for error in result["errors"])


def test_nbf_on_mismatched_fingerprint_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    wrong = hashlib.sha256(b"wrong fingerprint").hexdigest()
    manifest["embedder_identity"]["fingerprint"] = wrong
    manifest["embedder_identity_fingerprint"] = wrong
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("fingerprint does not match" in error
               for error in result["errors"])


def test_nbf_on_placeholder_zero_fingerprint_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    manifest["embedder_identity"]["fingerprint"] = "0" * 64
    manifest["embedder_identity_fingerprint"] = "0" * 64
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("fingerprint" in error for error in result["errors"])


def test_nbf_on_fingerprint_from_another_snapshot_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    other_snapshot = fake_embedder_snapshot(tmp_path, name="def456")
    other = runtime_embedder(other_snapshot)
    manifest["embedder_identity"]["fingerprint"] = other["fingerprint"]
    manifest["embedder_identity_fingerprint"] = other["fingerprint"]
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("fingerprint does not match" in error
               for error in result["errors"])


def test_nbf_on_unknown_status_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    manifest["embedder_identity"]["status"] = "UNVERIFIED"
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("status" in error for error in result["errors"])


def test_nbf_on_missing_checkpoint_hash_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    manifest["nbf"]["checkpoint_sha256_actual"] = None
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("checkpoint_sha256_actual" in error
               for error in result["errors"])


def test_nbf_on_mismatched_checkpoint_hash_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    manifest["nbf"]["checkpoint_sha256_actual"] = hashlib.sha256(
        b"other checkpoint").hexdigest()
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("does not match expected" in error
               for error in result["errors"])


def test_nbf_on_unknown_tokenizer_identity_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    manifest["embedder_identity"]["tokenizer_files"] = {}
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("tokenizer_files" in error for error in result["errors"])


def test_nbf_on_without_runtime_identity_fails(tmp_path):
    manifest, _runtime = nbf_on_manifest(tmp_path)
    result = _semantics(manifest, None)
    assert result["ok"] is False
    assert any("runtime identity is required" in error
               for error in result["errors"])


def test_runtime_identity_difference_fails(tmp_path):
    manifest, runtime = nbf_on_manifest(tmp_path)
    runtime = copy.deepcopy(runtime)
    runtime["checkpoint"]["sha256"] = hashlib.sha256(
        b"other runtime checkpoint").hexdigest()
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("runtime checkpoint sha256" in error
               for error in result["errors"])

    runtime = copy.deepcopy(runtime)
    runtime["embedder"]["fingerprint"] = hashlib.sha256(
        b"other runtime embedder").hexdigest()
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("runtime embedder fingerprint" in error
               for error in result["errors"])


# --------------------------------------------------------------------------- #
# NBF OFF
# --------------------------------------------------------------------------- #

def test_nbf_off_valid_manifest_passes(tmp_path):
    manifest, runtime = nbf_off_manifest(tmp_path)
    assert audit_manifest(manifest)["ok"] is True
    assert _semantics(manifest, runtime)["ok"] is True
    assert _semantics(manifest, None)["ok"] is True
    assert_manifest_reproducible(manifest, runtime_identity=runtime)


def test_nbf_off_with_fabricated_embedder_fails(tmp_path):
    manifest, runtime = nbf_off_manifest(tmp_path)
    snapshot = fake_embedder_snapshot(tmp_path)
    manifest["embedder_identity"] = runtime_embedder(snapshot)
    manifest["embedder_identity_fingerprint"] = manifest[
        "embedder_identity"]["fingerprint"]
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("embedder_identity must be null" in error
               for error in result["errors"])


def test_nbf_off_claiming_checkpoint_use_fails(tmp_path):
    manifest, runtime = nbf_off_manifest(tmp_path)
    manifest["nbf"]["checkpoint_used"] = True
    manifest["nbf"]["checkpoint_sha256_actual"] = "a" * 64
    manifest["nbf"]["checkpoint_identity"] = {"loaded": True}
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("checkpoint_used must be false" in error
               for error in result["errors"])
    assert any("checkpoint_sha256_actual must be null" in error
               for error in result["errors"])


def test_nbf_off_embedder_used_true_fails(tmp_path):
    manifest, runtime = nbf_off_manifest(tmp_path)
    manifest["nbf"]["embedder_used"] = True
    result = _semantics(manifest, runtime)
    assert result["ok"] is False
    assert any("embedder_used must be false" in error
               for error in result["errors"])


# --------------------------------------------------------------------------- #
# Structural completeness is not weakened
# --------------------------------------------------------------------------- #

def test_required_field_removal_still_fails(tmp_path):
    manifest, runtime = nbf_off_manifest(tmp_path)
    manifest.pop("experiment_id")
    assert audit_manifest(manifest)["ok"] is False
    with pytest.raises(ValueError, match="missing required"):
        assert_manifest_reproducible(manifest, runtime_identity=runtime)
