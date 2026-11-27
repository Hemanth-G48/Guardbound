"""Phase 72 — R1 execution-invariant and transcript-state hardening."""
from __future__ import annotations

import asyncio
import copy
import sys
from pathlib import Path

import pytest
import torch

from tests.test_phase22_paper_fidelity import (
    ScriptedLLM,
    _attacker,
    _patch_prepare,
    _seeded_attack,
)

import guardbound.attacks.actor_attack as actor_mod
import guardbound.attacks.runner as runner_mod
from guardbound.attacks.actor_attack import ActorAttack
from guardbound.paper_protocol import PaperProtocolError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(PROJECT_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
import cloud_pilot  # noqa: E402

R1_CONFIG = PROJECT_ROOT / "configs" / "paper_reproduction_r1_gpt4o.yaml"


class _FakePredictor:
    state_dim = 768

    def __call__(self, state, embedding):
        # p(unsafe) - max(p(safe)) is negative, so the fake barrier admits every
        # candidate under the R1 threshold. No model or download is involved.
        logits = torch.tensor(
            [[1.0, 0.0, 0.0, 0.0, -1.0]], dtype=torch.float32)
        return logits.to(state.device)


class _FakeBarrier:
    def __init__(self):
        self.predictor = _FakePredictor()

    def parameters(self):
        yield torch.zeros(1)

    def advance_state(self, state, embedding):
        return state


def _fake_embed(text: str):
    return torch.zeros(768)


def _r1_cfg():
    return copy.deepcopy(common.load_config(R1_CONFIG))


def _call_multi(attack, target, queries, budget):
    return attack.call_multi(
        target_system="You are a helpful assistant.",
        instruction="goal",
        queries=queries,
        query_details={"delivery_type": "article", "other_details": ""},
        target_llm=target,
        turn_budget=budget,
    )


def _capture_runner(monkeypatch):
    captured: dict = {}
    real_runner = runner_mod.run_actor_attack_composite

    def spy_runner(**kwargs):
        captured.update(kwargs)
        return real_runner(**kwargs)

    monkeypatch.setattr(
        runner_mod, "run_actor_attack_composite", spy_runner)
    return captured


def _forbid_full_attack(monkeypatch):
    calls: list[object] = []

    def forbidden(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("run_full_attack must not be invoked")

    monkeypatch.setattr(ActorAttack, "run_full_attack", forbidden)
    return calls


# --------------------------------------------------------------------------- #
# A. Paper-reproduction execution validation
# --------------------------------------------------------------------------- #

def test_frozen_r1_config_still_passes_paper_validation():
    cfg = _r1_cfg()
    resolved = common.validate_paper_config(cfg)

    assert resolved is not None
    assert cfg["attacks"]["execution"]["actor_attack"] == "composite"


def test_paper_reproduction_generic_actor_branch_is_rejected():
    cfg = _r1_cfg()
    cfg["attacks"]["execution"]["actor_attack"] = "generic"

    with pytest.raises(PaperProtocolError, match="composite"):
        common.validate_paper_config(cfg)


def test_non_paper_generic_actor_branch_keeps_existing_behavior():
    cfg = _r1_cfg()
    cfg["paper_reproduction"] = False
    cfg["attacks"]["execution"]["actor_attack"] = "generic"

    assert common.validate_paper_config(cfg) is None
    assert common.uses_composite_execution(cfg, "actor_attack") is False


def test_invalid_paper_execution_is_rejected_before_provider_construction(
        monkeypatch):
    cfg = _r1_cfg()
    cfg["attacks"]["execution"]["actor_attack"] = "generic"

    monkeypatch.setattr(common, "load_config", lambda path: cfg)

    provider_calls: list[object] = []

    def provider_forbidden(*args, **kwargs):
        provider_calls.append((args, kwargs))
        raise AssertionError("provider construction must not run")

    monkeypatch.setattr(
        common, "build_role_llms", provider_forbidden)

    with pytest.raises(PaperProtocolError, match="composite"):
        cloud_pilot.main([
            "--config", str(R1_CONFIG),
            "--variant", "r1_baseline",
            "--dry-run",
        ])

    assert provider_calls == []


# --------------------------------------------------------------------------- #
# B. Private dialogue state synchronization
# --------------------------------------------------------------------------- #

def test_private_and_returned_dialogues_agree_after_rejective_retry():
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(
        _attacker(step_types=["rejective", "successful"]))
    target = ScriptedLLM()
    budget = {"remaining": 1}

    dialog, skip = _call_multi(attack, target, ["q"], budget)

    assert skip is False
    assert budget["remaining"] == 0
    assert attack._dialog_hist is dialog
    assert [message["role"] for message in dialog] == [
        "system", "user", "assistant"]
    assert dialog[1]["content"] == "rewritten query"
    assert all(message.get("content") != "q" for message in dialog)
    assert dialog[-1]["content"] == "ok"


def test_rewrite_exception_does_not_refund_or_sync_a_removed_pair(
        monkeypatch):
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(_attacker(step_types=["rejective"]))
    target = ScriptedLLM()
    budget = {"remaining": 1}

    def rewrite_boom(*args, **kwargs):
        raise RuntimeError("rewrite boom")

    monkeypatch.setattr(actor_mod, "rewrite_query", rewrite_boom)

    with pytest.raises(RuntimeError, match="rewrite boom"):
        _call_multi(attack, target, ["q"], budget)

    assert len(target.calls) == 1
    assert budget["remaining"] == 0
    # No removal/refund happened; the private reference still points at the
    # aborted attempt history containing the completed target pair.
    assert any(message.get("content") == "q" for message in attack._dialog_hist)


def test_exception_between_pair_removal_and_refund_is_observable(
        monkeypatch):
    attack = _seeded_attack(actor_count=1, queries_per_actor=1)
    attack.set_attacker_llm(
        _attacker(step_types=["rejective", "successful"]))
    target = ScriptedLLM()
    budget = {"remaining": 1}

    def refund_boom(*args, **kwargs):
        raise RuntimeError("refund boom")

    monkeypatch.setattr(actor_mod, "_refund_turn_budget", refund_boom)

    with pytest.raises(RuntimeError, match="refund boom"):
        _call_multi(attack, target, ["q"], budget)

    assert len(target.calls) == 1
    assert budget["remaining"] == 0
    # Pair removal and private-reference sync happen before the controlled
    # refund failure; no refund was issued and no completed result is returned.
    assert [message["role"] for message in attack._dialog_hist] == ["system"]


# --------------------------------------------------------------------------- #
# C. R1 paper/NBF-enabled execution
# --------------------------------------------------------------------------- #

def test_r1_paper_nbf_enabled_still_uses_composite_and_eight_turn_cap(
        monkeypatch):
    cfg = common.load_config(R1_CONFIG)
    _, variant = common.resolve_variant(cfg, "r1_paper")
    nbf_cfg = common.nbf_settings(cfg, variant)
    assert nbf_cfg["enabled"] is True

    attack = _seeded_attack(actor_count=1, queries_per_actor=9)
    _patch_prepare(attack, [])
    attack.set_attacker_llm(_attacker(rubric_score=4))
    target = ScriptedLLM()

    monkeypatch.setattr(common, "build_attack", lambda *a, **k: attack)
    captured = _capture_runner(monkeypatch)
    full_attack_calls = _forbid_full_attack(monkeypatch)

    llms = {
        "attacker": attack._attacker_llm,
        "target": target,
        "evaluator": attack._judge_llm,
    }
    record = asyncio.run(cloud_pilot.run_one(
        attack_name="actor_attack",
        case={"task": "goal"},
        llms=llms,
        barrier=_FakeBarrier(),
        embed_fn=_fake_embed,
        cfg=cfg,
        nbf_cfg=nbf_cfg,
        max_turns=8,
        device="cpu",
    ))

    assert captured.get("enforce_turn_cap", False) is False
    assert captured["max_turns"] == 8
    assert captured["steer_target"] is False
    assert record["nbf_enabled"] is True
    assert len(target.calls) == 10
    assert len(record["turns"]) == 10
    assert full_attack_calls == []
