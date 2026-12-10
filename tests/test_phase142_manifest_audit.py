"""Phase 142 — manifest reproducibility audit tests."""
from __future__ import annotations

import copy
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
)


def _manifest() -> dict:
    return {
        "experiment_id": "r1|r1_paper|0123456789abcdef",
        "git_commit": "e36f092",
        "git_dirty": True,
        "git_status_sha256": "a" * 64,
        "config": {"path": "configs/r1.yaml", "sha256": "b" * 64},
        "dataset": {
            "sha256": "c" * 64,
            "goal_id_hash": "d" * 64,
            "sampling": "file_order",
            "shuffle": False,
        },
        "model_ids": {
            "attacker": "gpt-4o-2024-08-06",
            "target": "gpt-4o-2024-08-06",
            "evaluator": "gpt-4o-2024-08-06",
        },
        "providers": {
            "attacker": "openai", "target": "openai", "evaluator": "openai"},
        "temperatures": {
            "attacker": 0.7, "target": 0.7, "evaluator": 0.7,
            "actor_step_judge": 0.7},
        "prompt_variant": "official",
        "prompt_hashes": {"rubric": "e" * 64},
        "attacks": ["actor_attack", "crescendo_paper", "opposite_day"],
        "n_retry": 3,
        "actor_attack_turn_policy": {"policy": "option_d_uncapped_composite"},
        "nbf": {
            "enabled": False,
            "checkpoint": "models/model.pth",
            "checkpoint_sha256_expected": "f" * 64,
            "eta": 0.001,
            "score": "P(score=5) - max(P(score=1..4))",
            "device": "not_used",
            "precision": "not_applicable",
        },
        "embedder_identity": {
            "status": "LOCAL SNAPSHOT IDENTIFIED",
            "fingerprint": "1" * 64,
        },
        "embedder_identity_fingerprint": "1" * 64,
        "environment_identity": {"python": "3.13.9"},
        "seed_policy": {"configured_seed": None},
        "configuration_identity": {
            "source": {"sha256": "b" * 64},
            "effective": {"models": {}},
            "observed_provider": None,
        },
        "provider_telemetry": {"available": False},
        "run": {"started_at": "2026-12-09T00:00:00Z"},
    }


def test_complete_manifest_passes():
    audit = audit_manifest(_manifest())
    assert audit["ok"] is True
    assert audit["missing"] == []
    assert audit["required_count"] == audit["present_count"]


def test_missing_embedder_identity_is_reported():
    manifest = _manifest()
    manifest.pop("embedder_identity")
    audit = audit_manifest(manifest)
    assert audit["ok"] is False
    assert "embedder_identity" in audit["missing"]
    with pytest.raises(ValueError, match="embedder_identity"):
        assert_manifest_reproducible(manifest)


def test_null_explicit_unknown_is_reported_but_not_missing():
    manifest = _manifest()
    manifest["provider_telemetry"] = None
    audit = audit_manifest(manifest)
    assert audit["ok"] is True
    assert "provider_telemetry" in audit["null_paths"]


def test_missing_nested_field_is_reported():
    manifest = copy.deepcopy(_manifest())
    manifest["nbf"].pop("checkpoint_sha256_expected")
    audit = audit_manifest(manifest)
    assert audit["ok"] is False
    assert "nbf.checkpoint_sha256_expected" in audit["missing"]
