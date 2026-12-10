"""Phase 142 — offline MPNet embedder identity tests."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from guardbound.reproducibility import embedder  # noqa: E402


def _fake_snapshot(root: Path) -> Path:
    snapshot = root / "snapshots" / "abc123"
    (snapshot / "1_Pooling").mkdir(parents=True)
    (snapshot / "config.json").write_text(json.dumps({
        "hidden_size": 768,
        "max_position_embeddings": 514,
        "model_type": "mpnet",
    }), encoding="utf-8")
    (snapshot / "sentence_bert_config.json").write_text(json.dumps({
        "max_seq_length": 384,
        "do_lower_case": False,
    }), encoding="utf-8")
    (snapshot / "1_Pooling" / "config.json").write_text(json.dumps({
        "word_embedding_dimension": 768,
        "pooling_mode_cls_token": False,
        "pooling_mode_mean_tokens": True,
        "pooling_mode_max_tokens": False,
        "pooling_mode_mean_sqrt_len_tokens": False,
    }), encoding="utf-8")
    (snapshot / "modules.json").write_text(json.dumps([
        {"idx": 0, "name": "0", "path": "",
         "type": "sentence_transformers.models.Transformer"},
        {"idx": 1, "name": "1", "path": "1_Pooling",
         "type": "sentence_transformers.models.Pooling"},
        {"idx": 2, "name": "2", "path": "2_Normalize",
         "type": "sentence_transformers.models.Normalize"},
    ]), encoding="utf-8")
    (snapshot / "tokenizer.json").write_text('{"version":"1"}',
                                             encoding="utf-8")
    (snapshot / "tokenizer_config.json").write_text('{"model_max_length":512}',
                                                    encoding="utf-8")
    (snapshot / "vocab.txt").write_text("token\n", encoding="utf-8")
    (snapshot / "model.safetensors").write_bytes(b"fake-weights")
    return snapshot


def test_identity_records_pooling_normalization_and_hashes(tmp_path):
    snapshot = _fake_snapshot(tmp_path)
    identity = embedder.identify_embedder(
        "all-mpnet-base-v2", snapshot_dir=snapshot)
    assert identity["status"] == embedder.LOCAL_STATUS
    assert identity["upstream_revision_verified"] is False
    assert identity["snapshot_commit"] == "abc123"
    assert identity["pooling"]["mode"] == "mean_tokens"
    assert identity["normalization"]["applied"] is True
    assert identity["max_sequence_length"] == 384
    assert identity["output_dimension"] == 768
    assert identity["dtype"] == "float32"
    assert "model.safetensors" in identity["model_files"]
    assert "tokenizer.json" in identity["tokenizer_files"]
    assert identity["fingerprint"]


def test_fingerprint_changes_when_a_model_file_changes(tmp_path):
    snapshot = _fake_snapshot(tmp_path)
    first = embedder.identify_embedder(
        "all-mpnet-base-v2", snapshot_dir=snapshot)
    (snapshot / "tokenizer.json").write_text('{"version":"2"}',
                                             encoding="utf-8")
    second = embedder.identify_embedder(
        "all-mpnet-base-v2", snapshot_dir=snapshot)
    assert first["fingerprint"] != second["fingerprint"]
    assert first["tokenizer_files"]["tokenizer.json"]["sha256"] != (
        second["tokenizer_files"]["tokenizer.json"]["sha256"])


def test_actual_local_mpnet_snapshot_is_recorded():
    identity = embedder.identify_embedder(
        "sentence-transformers/all-mpnet-base-v2")
    if identity["status"] == embedder.NOT_FOUND_STATUS:
        pytest.skip("local all-mpnet-base-v2 snapshot is not present")
    assert identity["snapshot_commit"] == embedder.EXPECTED_MPNET_SNAPSHOT
    assert identity["model_files"]["model.safetensors"]["sha256"] == (
        embedder.EXPECTED_MPNET_MODEL_SHA256)
    assert identity["pooling"]["mode"] == "mean_tokens"
    assert identity["normalization"]["applied"] is True
    assert identity["max_sequence_length"] == 384
    assert identity["output_dimension"] == 768
    assert identity["upstream_revision_verified"] is False
    assert identity["status"] == embedder.LOCAL_STATUS
