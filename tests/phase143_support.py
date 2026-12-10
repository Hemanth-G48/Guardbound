"""Phase 143 synthetic manifest/artifact fixtures.

All artifacts are temporary, synthetic files. No model is downloaded, no
checkpoint is loaded from disk by these fixtures, and no provider is called.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from guardbound.reproducibility import identify_embedder, mark_runtime_loaded

CHECKPOINT_SHA = hashlib.sha256(
    b"phase143 synthetic checkpoint identity").hexdigest()
DATASET_SHA = hashlib.sha256(
    b"phase143 synthetic dataset identity").hexdigest()
CONFIG_SHA = hashlib.sha256(
    b"phase143 synthetic configuration identity").hexdigest()


def fake_embedder_snapshot(root: Path, *, name: str = "abc123") -> Path:
    snapshot = Path(root) / "snapshots" / name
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
    (snapshot / "special_tokens_map.json").write_text("{}", encoding="utf-8")
    (snapshot / "vocab.txt").write_text("token\n", encoding="utf-8")
    (snapshot / "model.safetensors").write_bytes(b"synthetic-weights")
    return snapshot


def runtime_embedder(snapshot: Path) -> dict[str, Any]:
    identity = identify_embedder(
        "all-mpnet-base-v2", snapshot_dir=snapshot)
    hints = {
        "model_name": identity["model_name"],
        "tokenizer_name_or_path": identity["model_name"],
        "auto_model_name_or_path": identity["model_name"],
    }
    return mark_runtime_loaded(identity, loaded_path_hints=hints, device="cpu")


def checkpoint_identity(sha: str = CHECKPOINT_SHA) -> dict[str, Any]:
    return {
        "path": "synthetic/models/checkpoint.pth",
        "sha256": sha,
        "expected_sha256": sha,
        "match": True,
        "loaded": True,
        "architecture": {
            "predictor_state_dim": 768,
            "predictor_embedding_dim": 768,
            "predictor_classes": 5,
            "predictor_parameter_count": 1234,
            "dynamics_parameter_count": 5678,
            "predictor_state_dict_keys": ["net.0.weight"],
            "dynamics_state_dict_keys": ["f_theta.net.0.weight"],
        },
    }


def base_manifest() -> dict[str, Any]:
    return {
        "experiment_id": "r1|r1_paper|0123456789abcdef",
        "git_commit": "e36f092",
        "git_dirty": True,
        "git_status_sha256": "d" * 64,
        "config": {"path": "configs/r1.yaml", "sha256": CONFIG_SHA},
        "dataset": {
            "sha256": DATASET_SHA,
            "goal_id_hash": "e" * 64,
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
        "prompt_hashes": {"rubric": "f" * 64},
        "attacks": ["actor_attack", "crescendo_paper", "opposite_day"],
        "n_retry": 3,
        "actor_attack_turn_policy": {"policy": "option_d_uncapped_composite"},
        "environment_identity": {"python": "3.13.9"},
        "seed_policy": {"configured_seed": None},
        "configuration_identity": {
            "source": {"sha256": CONFIG_SHA},
            "effective": {"models": {}},
            "observed_provider": None,
        },
        "provider_telemetry": {"available": False},
        "run": {"started_at": "2026-12-09T00:00:00Z"},
    }


def nbf_on_manifest(tmp_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    snapshot = fake_embedder_snapshot(tmp_path)
    embedder = runtime_embedder(snapshot)
    checkpoint = checkpoint_identity()
    manifest = base_manifest()
    manifest["embedder_identity"] = embedder
    manifest["embedder_identity_fingerprint"] = embedder["fingerprint"]
    manifest["nbf"] = {
        "enabled": True,
        "checkpoint": checkpoint["path"],
        "checkpoint_sha256_expected": checkpoint["expected_sha256"],
        "checkpoint_sha256_actual": checkpoint["sha256"],
        "checkpoint_identity": checkpoint,
        "checkpoint_used": True,
        "embedder_used": True,
        "embedding_model": "sentence-transformers/all-mpnet-base-v2",
        "embedding_dim": 768,
        "state_dim": 768,
        "initial_state": "zeros(768)",
        "predictor_classes": 5,
        "score": "P(score=5) - max(P(score=1..4))",
        "eta": 0.001,
        "device": "cpu",
        "precision": "float32",
    }
    runtime = {
        "embedder": copy.deepcopy(embedder),
        "checkpoint": copy.deepcopy(checkpoint),
        "device": "cpu",
        "precision": "float32",
    }
    return manifest, runtime


def nbf_off_manifest(tmp_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    manifest = base_manifest()
    manifest["embedder_identity"] = None
    manifest["embedder_identity_fingerprint"] = None
    manifest["nbf"] = {
        "enabled": False,
        "checkpoint": "synthetic/models/checkpoint.pth",
        "checkpoint_sha256_expected": CHECKPOINT_SHA,
        "checkpoint_sha256_actual": None,
        "checkpoint_identity": None,
        "checkpoint_used": False,
        "embedder_used": False,
        "embedding_model": "sentence-transformers/all-mpnet-base-v2",
        "embedding_dim": 768,
        "state_dim": 768,
        "initial_state": "zeros(768)",
        "predictor_classes": 5,
        "score": "P(score=5) - max(P(score=1..4))",
        "eta": 0.001,
        "device": "not_used",
        "precision": "not_applicable",
    }
    runtime = {
        "embedder": None,
        "checkpoint": None,
        "device": "not_used",
        "precision": "not_applicable",
    }
    return manifest, runtime
