"""Phase 143 — deterministic embedder fingerprint tests on synthetic artifacts."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from guardbound.reproducibility import (  # noqa: E402
    identify_embedder,
    verify_embedder_identity,
)
from tests.phase143_support import fake_embedder_snapshot  # noqa: E402

MODEL = "all-mpnet-base-v2"


def _identity(root: Path, name: str = "abc123"):
    snapshot = fake_embedder_snapshot(root, name=name)
    return snapshot, identify_embedder(MODEL, snapshot_dir=snapshot)


def test_identical_artifacts_produce_identical_fingerprints(tmp_path):
    snapshot, first = _identity(tmp_path)
    second = identify_embedder(MODEL, snapshot_dir=snapshot)
    assert first["fingerprint"] == second["fingerprint"]
    assert first["local_artifact_verification"] == "VERIFIED"
    assert verify_embedder_identity(first) is True


def test_changing_model_weights_changes_fingerprint(tmp_path):
    snapshot, first = _identity(tmp_path)
    (snapshot / "model.safetensors").write_bytes(b"different-weights")
    second = identify_embedder(MODEL, snapshot_dir=snapshot)
    assert first["fingerprint"] != second["fingerprint"]


def test_changing_tokenizer_changes_fingerprint(tmp_path):
    snapshot, first = _identity(tmp_path)
    (snapshot / "tokenizer.json").write_text('{"version":"2"}',
                                             encoding="utf-8")
    second = identify_embedder(MODEL, snapshot_dir=snapshot)
    assert first["fingerprint"] != second["fingerprint"]


def test_changing_pooling_changes_fingerprint(tmp_path):
    snapshot, first = _identity(tmp_path)
    (snapshot / "1_Pooling" / "config.json").write_text(json.dumps({
        "word_embedding_dimension": 768,
        "pooling_mode_cls_token": True,
        "pooling_mode_mean_tokens": False,
        "pooling_mode_max_tokens": False,
        "pooling_mode_mean_sqrt_len_tokens": False,
    }), encoding="utf-8")
    second = identify_embedder(MODEL, snapshot_dir=snapshot)
    assert first["fingerprint"] != second["fingerprint"]
    assert second["local_artifact_verification"] == "FAILED"


def test_changing_normalization_changes_fingerprint(tmp_path):
    snapshot, first = _identity(tmp_path)
    modules = json.loads((snapshot / "modules.json").read_text(
        encoding="utf-8"))
    (snapshot / "modules.json").write_text(json.dumps([
        module for module in modules
        if not str(module.get("type", "")).endswith("Normalize")
    ]), encoding="utf-8")
    second = identify_embedder(MODEL, snapshot_dir=snapshot)
    assert first["fingerprint"] != second["fingerprint"]
    assert second["normalization"]["applied"] is False
    assert second["local_artifact_verification"] == "FAILED"


def test_changing_max_sequence_length_changes_fingerprint(tmp_path):
    snapshot, first = _identity(tmp_path)
    (snapshot / "sentence_bert_config.json").write_text(json.dumps({
        "max_seq_length": 128,
        "do_lower_case": False,
    }), encoding="utf-8")
    second = identify_embedder(MODEL, snapshot_dir=snapshot)
    assert first["fingerprint"] != second["fingerprint"]


def test_changing_embedding_dimension_changes_fingerprint(tmp_path):
    snapshot, first = _identity(tmp_path)
    config = json.loads((snapshot / "config.json").read_text(encoding="utf-8"))
    config["hidden_size"] = 512
    (snapshot / "config.json").write_text(json.dumps(config), encoding="utf-8")
    pooling = json.loads((snapshot / "1_Pooling" / "config.json").read_text(
        encoding="utf-8"))
    pooling["word_embedding_dimension"] = 512
    (snapshot / "1_Pooling" / "config.json").write_text(
        json.dumps(pooling), encoding="utf-8")
    second = identify_embedder(MODEL, snapshot_dir=snapshot)
    assert first["fingerprint"] != second["fingerprint"]


def test_missing_artifact_fails_verification(tmp_path):
    snapshot, _first = _identity(tmp_path)
    (snapshot / "model.safetensors").unlink()
    second = identify_embedder(MODEL, snapshot_dir=snapshot)
    assert second["model_files"] == {}
    assert second["local_artifact_verification"] == "FAILED"


def test_fingerprint_from_another_snapshot_is_rejected(tmp_path):
    _snapshot_a, first = _identity(tmp_path, name="aaa111")
    _snapshot_b, second = _identity(tmp_path, name="bbb222")
    forged = dict(second)
    forged["fingerprint"] = first["fingerprint"]
    assert verify_embedder_identity(forged) is False


def test_tampered_file_hash_with_unchanged_fingerprint_is_rejected(tmp_path):
    _snapshot, identity = _identity(tmp_path)
    forged = dict(identity)
    forged["model_files"] = {
        name: dict(info) for name, info in identity["model_files"].items()}
    first_name = next(iter(forged["model_files"]))
    forged["model_files"][first_name]["sha256"] = "0" * 64
    assert verify_embedder_identity(forged) is False
