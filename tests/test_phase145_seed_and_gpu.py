"""Phase 145: seed policy and GPU preflight. Offline only."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from guardbound.research.gpu_preflight import (
    CPU_ONLY,
    GPU_AVAILABLE_NO_PARITY,
    GPU_PREFLIGHT_BLOCKED,
    GPU_READY,
    HardwareInfo,
    TorchInfo,
    classify_gpu_status,
    cuda_diagnosis,
    inspect_hardware,
    inspect_torch,
)
from guardbound.research.seeding import (
    AUTHOR_SEED,
    GUARDBOUND_SEED,
    SEED_ORIGIN,
    SeedPolicyError,
    apply_seed,
    assert_arms_share_seed,
    policy_document,
    resolve_seed,
)


# --------------------------------------------------------------------------- #
# Seed policy
# --------------------------------------------------------------------------- #

def test_approved_seed_is_the_documented_value():
    assert GUARDBOUND_SEED == 20261209


def test_author_seed_is_explicitly_unspecified():
    assert AUTHOR_SEED is None
    assert SEED_ORIGIN == "independently selected project seed"


def test_resolve_seed_defaults_to_the_approved_value(monkeypatch):
    monkeypatch.delenv("GUARDBOUND_SEED", raising=False)
    assert resolve_seed() == GUARDBOUND_SEED


def test_env_override_of_the_approved_value_is_accepted(monkeypatch):
    monkeypatch.setenv("GUARDBOUND_SEED", str(GUARDBOUND_SEED))
    assert resolve_seed() == GUARDBOUND_SEED


def test_env_override_of_a_different_seed_is_rejected(monkeypatch):
    monkeypatch.setenv("GUARDBOUND_SEED", "1")
    with pytest.raises(SeedPolicyError, match="disagrees"):
        resolve_seed()


def test_explicit_wrong_seed_is_rejected():
    with pytest.raises(SeedPolicyError, match="not the approved"):
        resolve_seed(42)


def test_apply_seed_seeds_python_random():
    import random

    report = apply_seed(seed_torch=False)
    first = random.random()
    apply_seed(seed_torch=False)
    assert random.random() == first
    assert report.seed == GUARDBOUND_SEED
    assert report.python_random is True


def test_apply_seed_seeds_numpy_deterministically():
    import numpy as np

    apply_seed(seed_torch=False)
    first = np.random.rand(3).tolist()
    apply_seed(seed_torch=False)
    assert np.random.rand(3).tolist() == first


def test_apply_seed_records_provider_nondeterminism():
    document = policy_document(apply_seed(seed_torch=False))
    assert document["provider_determinism_claim"] is False
    assert document["author_seed"] is None
    assert document["author_seed_status"] == "unspecified"
    assert document["guardbound_seed"] == GUARDBOUND_SEED
    assert document["applies_to_both_arms"] is True
    assert document["known_nondeterminism"]


def test_seed_report_records_the_environment():
    report = apply_seed(seed_torch=False).to_dict()
    assert report["environment"]["python_version"]
    assert "torch_version" in report["environment"]
    assert isinstance(report["applied"]["numpy"], bool)


def test_arms_must_share_the_seed():
    assert_arms_share_seed({"r1_baseline": GUARDBOUND_SEED,
                            "r1_paper": GUARDBOUND_SEED})
    with pytest.raises(SeedPolicyError, match="seeded differently"):
        assert_arms_share_seed({"r1_baseline": GUARDBOUND_SEED,
                                "r1_paper": 7})


def test_arms_with_a_non_approved_seed_are_rejected():
    with pytest.raises(SeedPolicyError, match="not the approved seed"):
        assert_arms_share_seed({"r1_baseline": 7, "r1_paper": 7})


def test_empty_arm_set_is_rejected():
    with pytest.raises(SeedPolicyError, match="no arm seeds"):
        assert_arms_share_seed({})


# --------------------------------------------------------------------------- #
# GPU status classification
# --------------------------------------------------------------------------- #

def _hardware(gpus=(), smi=None) -> HardwareInfo:
    return HardwareInfo(
        os_name="Windows", os_version="10", architecture="AMD64",
        cpu_model="test", cpu_cores=8, ram_gb=32.0, nvidia_smi=smi,
        gpu_names=tuple(gpus), gpu_memory_gb=(24.0,) if gpus else (),
        driver_version="595.79" if gpus else None,
        driver_cuda_version="13.2" if gpus else None)


def _torch(cuda=False, compiled=None) -> TorchInfo:
    return TorchInfo(
        installed=True, version="2.14.1", compiled_cuda=compiled,
        cuda_available=cuda, device_count=1 if cuda else 0,
        device_names=("RTX",) if cuda else (), device_memory_gb=(24.0,) if cuda else (),
        bf16_supported=True if cuda else None, cudnn_version=90000 if cuda else None,
        deterministic_algorithms=False, cudnn_deterministic=False)


def test_no_gpu_is_cpu_only():
    status, reason = classify_gpu_status(
        _hardware(), _torch(), parity_verified=False)
    assert status == CPU_ONLY
    assert "no GPU" in reason


def test_gpu_with_cpu_only_torch_is_not_ready():
    status, reason = classify_gpu_status(
        _hardware(gpus=["RTX 4500 Ada"], smi="smi"),
        _torch(cuda=False, compiled=None), parity_verified=False)
    assert status == GPU_AVAILABLE_NO_PARITY
    assert "CPU-only build" in reason


def test_gpu_present_but_torch_missing_is_blocked():
    info = TorchInfo(
        installed=False, version=None, compiled_cuda=None,
        cuda_available=False, device_count=0, device_names=(),
        device_memory_gb=(), bf16_supported=None, cudnn_version=None,
        deterministic_algorithms=False, cudnn_deterministic=False)
    status, _ = classify_gpu_status(
        _hardware(gpus=["RTX"], smi="smi"), info, parity_verified=False)
    assert status == GPU_PREFLIGHT_BLOCKED


def test_usable_cuda_without_parity_is_not_ready():
    status, _ = classify_gpu_status(
        _hardware(gpus=["RTX"], smi="smi"),
        _torch(cuda=True, compiled="12.8"), parity_verified=False)
    assert status == GPU_AVAILABLE_NO_PARITY


def test_usable_cuda_with_parity_is_ready():
    status, _ = classify_gpu_status(
        _hardware(gpus=["RTX"], smi="smi"),
        _torch(cuda=True, compiled="12.8"), parity_verified=True)
    assert status == GPU_READY


def test_cuda_diagnosis_mentions_the_cpu_wheel_case():
    text = cuda_diagnosis(
        _hardware(gpus=["RTX 4500 Ada"], smi="smi"),
        _torch(cuda=False, compiled=None))
    assert "CPU-only build" in text


# --------------------------------------------------------------------------- #
# Live inspection (reports this machine, asserts nothing about it)
# --------------------------------------------------------------------------- #

def test_live_hardware_inspection_returns_a_report():
    report = inspect_hardware()
    payload = report.to_dict()
    assert payload["os"]
    assert payload["architecture"]
    assert isinstance(payload["gpu_names"], list)


def test_live_torch_inspection_returns_a_report():
    payload = inspect_torch().to_dict()
    assert "cuda_available" in payload
    assert "torch_version_cuda" in payload
    if not payload["cuda_available"]:
        # A CPU-only build must not claim devices.
        assert payload["device_count"] == 0
