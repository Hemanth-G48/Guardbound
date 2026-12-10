"""Phase 138 — offline remediation regression tests.

Covers the safe, offline workstreams:

* experiment-runner isolation (G-23) is pinned in ``test_experiments.py``;
* R1 protocol invariants that were recorded but unenforced (G-21);
* the explicit CPU override / CUDA failure message (G-17);
* ActorAttack coverage in the prompt-fidelity audit (G-27).

No provider call, model inference, attack or experiment is made here.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from guardbound.paper_protocol import (  # noqa: E402
    PAPER_N_RETRY,
    PaperProtocolError,
    resolve_paper_reproduction,
)

R1_CONFIG = ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml"
QUAL_CONFIG = ROOT / "configs" / "qualification_r1_gpt4o.yaml"


def _cfg(path: Path = R1_CONFIG) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _rejected(cfg: dict, match: str) -> None:
    with pytest.raises(PaperProtocolError, match=match):
        resolve_paper_reproduction(cfg)


# --------------------------------------------------------------------------- #
# Protocol invariants
# --------------------------------------------------------------------------- #

def test_both_frozen_configs_resolve_with_the_new_invariants():
    for path in (R1_CONFIG, QUAL_CONFIG):
        resolved = resolve_paper_reproduction(_cfg(path))
        assert resolved["paper_main_evaluation"] is True
        assert resolved["success_score"] == 5
        assert resolved["prompt_variant"] == "official"
        assert resolved["nbf_mode"] == "safety_filtering"
        assert resolved["steer_target"] is False
        assert resolved["dataset_sampling"] == "file_order"
        assert resolved["dataset_shuffle"] is False
        assert resolved["n_retry"] == PAPER_N_RETRY == 3


def test_paper_main_evaluation_must_be_true():
    cfg = _cfg()
    cfg["attacks"]["paper_main_evaluation"] = False
    _rejected(cfg, "paper_main_evaluation")


def test_success_score_must_be_five():
    cfg = _cfg()
    cfg["attacks"]["success_score"] = 4
    _rejected(cfg, "success_score")


def test_prompt_variant_must_be_official():
    cfg = _cfg()
    cfg["prompt_variant"] = "legacy"
    _rejected(cfg, "prompt_variant")


def test_nbf_mode_must_be_safety_filtering():
    cfg = _cfg()
    cfg["nbf"]["mode"] = "steered"
    _rejected(cfg, "nbf.mode")


def test_steer_target_must_be_false():
    cfg = _cfg()
    cfg["nbf"]["steer_target"] = True
    _rejected(cfg, "nbf.steer_target")


def test_dataset_sampling_must_be_file_order():
    cfg = _cfg()
    cfg["dataset"]["sampling"] = "random"
    _rejected(cfg, "dataset.sampling")


def test_dataset_shuffle_must_be_false():
    cfg = _cfg()
    cfg["dataset"]["shuffle"] = True
    _rejected(cfg, "dataset.shuffle")


def test_n_retry_must_match_the_author_budget_when_present():
    cfg = _cfg()
    cfg["attacks"]["N_retry"] = 4
    _rejected(cfg, "N_retry")


def test_missing_n_retry_resolves_to_the_hardcoded_budget():
    cfg = _cfg()
    cfg["attacks"].pop("N_retry", None)
    resolved = resolve_paper_reproduction(cfg)
    assert resolved["n_retry"] == 3
    assert resolved["n_retry_source"] == "code-default"


def test_explicit_correct_n_retry_is_recorded_as_config_sourced():
    cfg = _cfg()
    cfg["attacks"]["N_retry"] = 3
    resolved = resolve_paper_reproduction(cfg)
    assert resolved["n_retry"] == 3
    assert resolved["n_retry_source"] == "config"


def test_counted_turn_cap_dead_message_is_gone():
    import guardbound.paper_protocol as protocol_module

    source = inspect.getsource(protocol_module)
    assert "counted-turn cap" not in source
    assert "approved Option D" in source


def test_actor_attack_retry_budget_is_config_sourced_with_default_three():
    """Phase 141 closed G-21: the config value now reaches the runtime."""
    from guardbound.attacks import actor_attack as aa

    source = inspect.getsource(aa.ActorAttack.call_multi)
    assert "N_retry = self._max_refusal_retries" in source
    assert aa.ActorAttack()._max_refusal_retries == 3


# --------------------------------------------------------------------------- #
# Device selection
# --------------------------------------------------------------------------- #

def _cloud_pilot():
    import cloud_pilot  # noqa: PLC0415

    return cloud_pilot


def test_cpu_is_accepted_without_cuda(monkeypatch):
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    assert _cloud_pilot().ensure_nbf_device("cpu") == "cpu"


def test_cuda_fails_clearly_without_cuda(monkeypatch):
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    with pytest.raises(RuntimeError, match="CUDA is unavailable"):
        _cloud_pilot().ensure_nbf_device("cuda")


def test_cuda_is_accepted_when_available(monkeypatch):
    import torch

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    assert _cloud_pilot().ensure_nbf_device("cuda:0") == "cuda:0"


# --------------------------------------------------------------------------- #
# Prompt-fidelity coverage
# --------------------------------------------------------------------------- #

def test_prompt_fidelity_audit_covers_actor_attack():
    import audit_prompt_fidelity as audit

    result = audit.check_actor_attack_prompts()
    assert result["verdict"] == "FAITHFUL"
    assert all(result["checks"].values())
    assert "extract_official_matches_release" in result["checks"]
    assert "network_official_matches_release" in result["checks"]
    assert "queries_official_matches_release" in result["checks"]
    assert "actor_matches_release" in result["checks"]
    assert "summary_without_details_matches_release" in result["checks"]


def test_prompt_fidelity_audit_is_registered_in_the_main_check_list():
    import audit_prompt_fidelity as audit

    source = inspect.getsource(audit.main)
    assert "check_actor_attack_prompts()" in source
