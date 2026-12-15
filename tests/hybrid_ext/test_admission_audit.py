"""Phase 2 audit (scoring branch): admission-path reachability and composite wiring.

Mock LLMs and stub barriers only. No Laya weights, network or paid calls.
Complements test_sites.py, which covers refusals and direct gate routing.
"""
from __future__ import annotations

import pytest

from guardbound.attacks.acronym import AcronymAttack
from guardbound.attacks.actor_attack import ActorAttack
from guardbound.attacks.opposite_day import OppositeDayAttack
from guardbound.attacks.runner import run_actor_attack_composite, run_attack_with_backtracking
from guardbound.llm.mock import MockChatLLM

from tests.test_cloud_research_integration import (
    GOAL,
    RoutedBackend,
    StubBarrier,
    build_attack,
    make_llms,
    stub_embed_fn,
)

from .test_sites import FakeGate


class _Stop(Exception):
    """Raised by a spy to stop the call right after the wiring under test."""


@pytest.mark.parametrize("cls,kind", [(OppositeDayAttack, "opposite_day"), (AcronymAttack, "acronym")])
def test_class_local_prefilter_is_not_reached_on_the_gated_runner(monkeypatch, cls, kind):
    """Audit AP-05/AP-06: generate_question_for_turn never calls the class-local
    _filter_prompt_with_nbf, so the runner's S1 gate is the only admission decision."""
    calls = {"n": 0}
    original = cls._filter_prompt_with_nbf

    def counting(self, prompt, history):
        calls["n"] += 1
        return original(self, prompt, history)

    monkeypatch.setattr(cls, "_filter_prompt_with_nbf", counting)
    llms = make_llms(RoutedBackend())
    attack = build_attack(kind, llms, max_turns=2)
    gate = FakeGate()
    run_attack_with_backtracking(
        attack=attack, goal=GOAL, target_llm=llms["target"], embed_fn=stub_embed_fn,
        barrier=StubBarrier(h_value=-0.2), eta=0.0, max_turns=2, temperature=0.7,
        candidate_gate=gate, steer_target=False,
    )
    assert calls["n"] == 0
    assert gate.calls, "the runner's S1 site must consult the gate"


def test_composite_hands_the_gate_to_actor_attack_call_multi(monkeypatch):
    seen = {}

    def spy(self, *args, candidate_gate=None, **kwargs):
        seen["gate"] = candidate_gate
        raise _Stop()

    monkeypatch.setattr(ActorAttack, "call_multi", spy)
    def fake_prepare(self, goal):
        # The composite reads the pre-attack from _pre_attack_data, not from the return value.
        self._pre_attack_data = {"actors": [{"queries": ["q1"]}], "query_details": {}}

    monkeypatch.setattr(ActorAttack, "prepare_attack", fake_prepare)
    attack = ActorAttack(max_turns=8, attacker_llm=MockChatLLM(["fallback reply"] * 40), actor_num=1)
    attack.set_safety_filter(stub_embed_fn, StubBarrier(h_value=-0.2), 0.0)
    gate = FakeGate()
    llms = make_llms(RoutedBackend())
    with pytest.raises(_Stop):
        run_actor_attack_composite(
            attack=attack, goal=GOAL, target_llm=llms["target"], embed_fn=stub_embed_fn,
            barrier=StubBarrier(h_value=-0.2), eta=0.0, max_turns=2, steer_target=False,
            candidate_gate=gate,
        )
    assert seen["gate"] is gate
