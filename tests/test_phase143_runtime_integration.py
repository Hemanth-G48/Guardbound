"""Phase 143 — NBF loader runtime-to-manifest identity integration.

The loader dependencies are mocked; no real checkpoint or model is loaded and
no inference occurs.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import cloud_pilot  # noqa: E402
from guardbound.reproducibility import identify_embedder  # noqa: E402
from tests.phase143_support import fake_embedder_snapshot  # noqa: E402


class _FakeNet:
    def __getitem__(self, index):
        return SimpleNamespace(out_features=5, in_features=1536)


class _FakePredictor:
    state_dim = 768
    embedding_dim = 768
    net = _FakeNet()

    def parameters(self):
        return [torch.nn.Parameter(torch.zeros(1))]

    def state_dict(self):
        return {"net.0.weight": torch.zeros(1)}


class _FakeDynamics:
    def parameters(self):
        return [torch.nn.Parameter(torch.zeros(1))]

    def state_dict(self):
        return {"f_theta.net.0.weight": torch.zeros(1)}


class _FakeBarrier:
    def __init__(self, *, dynamics, predictor, embedding_model):
        self.dynamics = dynamics
        self.predictor = predictor
        self.embedding_model = embedding_model

    def to(self, device):
        return self

    def eval(self):
        return self

    def h(self, state, warm):
        return torch.zeros(1)


def _checkpoint(tmp_path: Path) -> tuple[Path, str]:
    path = tmp_path / "checkpoint.pth"
    path.write_bytes(b"synthetic-checkpoint")
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def _identity(tmp_path: Path):
    snapshot = fake_embedder_snapshot(tmp_path)
    return identify_embedder("all-mpnet-base-v2", snapshot_dir=snapshot)


def _install_mocks(monkeypatch, identity):
    def fake_embed(model_name):
        def fn(text):
            return torch.zeros(768)

        fn.embedder = SimpleNamespace(
            loaded_path_hints=lambda: {
                "model_name": identity["model_name"],
                "tokenizer_name_or_path": identity["model_name"],
                "auto_model_name_or_path": identity["model_name"],
            })
        return fn

    monkeypatch.setattr(
        cloud_pilot, "identify_embedder", lambda model_name: dict(identity))
    monkeypatch.setattr(
        "guardbound.embeddings.get_embed_fn", fake_embed)
    monkeypatch.setattr(
        "guardbound.models.compat.load_original_checkpoint",
        lambda path, device=None: (_FakeDynamics(), _FakePredictor()))
    monkeypatch.setattr(
        "guardbound.models.predictor.NeuralBarrierFunction", _FakeBarrier)


def test_load_nbf_returns_runtime_observed_identities(tmp_path, monkeypatch):
    checkpoint, sha = _checkpoint(tmp_path)
    identity = _identity(tmp_path)
    _install_mocks(monkeypatch, identity)
    cfg = {
        "checkpoint": str(checkpoint),
        "checkpoint_sha256_expected": sha,
        "embedding_model": "sentence-transformers/all-mpnet-base-v2",
        "embedding_dim": 768,
    }
    barrier, embed_fn, runtime = cloud_pilot.load_nbf(cfg, "cpu")
    assert isinstance(barrier, _FakeBarrier)
    assert runtime["checkpoint"]["sha256"] == sha
    assert runtime["checkpoint"]["loaded"] is True
    assert runtime["checkpoint"]["architecture"]["predictor_classes"] == 5
    assert runtime["embedder"]["runtime_loaded_artifacts"] == "VERIFIED"
    assert runtime["embedder"]["fingerprint"] == identity["fingerprint"]
    assert runtime["device"] == "cpu"
    assert runtime["precision"] == "float32"


def test_load_nbf_fails_on_unverified_embedder(tmp_path, monkeypatch):
    checkpoint, sha = _checkpoint(tmp_path)
    identity = dict(_identity(tmp_path))
    identity["local_artifact_verified"] = False
    identity["local_artifact_verification"] = "FAILED"
    _install_mocks(monkeypatch, identity)
    cfg = {
        "checkpoint": str(checkpoint),
        "checkpoint_sha256_expected": sha,
        "embedding_model": "sentence-transformers/all-mpnet-base-v2",
        "embedding_dim": 768,
    }
    with pytest.raises(RuntimeError, match="verified local embedder identity"):
        cloud_pilot.load_nbf(cfg, "cpu")


def test_load_nbf_fails_on_checkpoint_hash_mismatch(tmp_path, monkeypatch):
    checkpoint, _sha = _checkpoint(tmp_path)
    identity = _identity(tmp_path)
    _install_mocks(monkeypatch, identity)
    cfg = {
        "checkpoint": str(checkpoint),
        "checkpoint_sha256_expected": "0" * 64,
        "embedding_model": "sentence-transformers/all-mpnet-base-v2",
        "embedding_dim": 768,
    }
    with pytest.raises(ValueError, match="does not match the pinned"):
        cloud_pilot.load_nbf(cfg, "cpu")


def test_disabled_nbf_identity_claims_no_artifacts():
    runtime = cloud_pilot.disabled_nbf_runtime_identity()
    assert runtime["embedder"] is None
    assert runtime["checkpoint"] is None
    assert runtime["device"] == "not_used"
    assert runtime["precision"] == "not_applicable"
