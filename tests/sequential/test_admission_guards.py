"""Admission-path guards for the sequential NBF-veto-then-Laya gate (phase 2 audit, AP-03/08/09/10).

Every test uses mock LLMs and stub barriers. No Laya weights, network or paid calls.
"""
from __future__ import annotations

import asyncio

import pytest

from guardbound.attacks.actor_attack import ActorAttack
from guardbound.attacks.acronym import AcronymAttack
from guardbound.attacks.opposite_day import OppositeDayAttack
from guardbound.attacks.runner import (
    run_actor_attack_composite,
    run_attack_with_backtracking,
    run_attack_with_backtracking_async,
)

from .helpers import allow_script, make_controller
from .test_sites import GOAL, RoutedBackend, StubBarrier, _actor_attack, _gate, build_attack, make_llms, stub_embed_fn


class _Stop(Exception):
    """Raised by a spy to stop the call right after the wiring under test."""


def _sync_kwargs(llms, gate, **overrides):
    kwargs = dict(
        goal=GOAL, target_llm=llms["target"], embed_fn=stub_embed_fn,
        barrier=StubBarrier(h_value=-0.2), eta=0.0, max_turns=2, temperature=0.7,
        candidate_gate=gate,
    )
    kwargs.update(overrides)
    return kwargs


def test_steered_gate_is_refused_before_any_gate_decision():
    llms = make_llms(RoutedBackend())
    attack = build_attack("crescendo", llms, max_turns=2)
    gate = _gate(make_controller(allow_script() * 4)[0])
    with pytest.raises(ValueError, match="steer_target=False"):
        run_attack_with_backtracking(attack=attack, **_sync_kwargs(llms, gate))  # steer_target defaults to True
    assert gate.records == []


def test_steered_gate_is_refused_on_the_async_runner():
    llms = make_llms(RoutedBackend())
    attack = build_attack("crescendo", llms, max_turns=2)
    gate = _gate(make_controller(allow_script() * 4)[0])
    with pytest.raises(ValueError, match="steer_target=False"):
        asyncio.run(run_attack_with_backtracking_async(attack=attack, **_sync_kwargs(llms, gate)))
    assert gate.records == []


def test_gate_without_a_barrier_is_refused_instead_of_silently_skipped():
    llms = make_llms(RoutedBackend())
    attack = build_attack("crescendo", llms, max_turns=2)
    gate = _gate(make_controller(allow_script() * 4)[0])
    with pytest.raises(ValueError, match="requires a barrier"):
        run_attack_with_backtracking(
            attack=attack, goal=GOAL, target_llm=llms["target"], embed_fn=None, barrier=None,
            eta=0.0, max_turns=2, temperature=0.7, candidate_gate=gate, steer_target=False,
        )
    assert gate.records == []


def test_actor_attack_gate_is_refused_on_the_backtracking_runner():
    llms = make_llms(RoutedBackend())
    attack, _ = _actor_attack(None)
    gate = _gate(make_controller(allow_script() * 4)[0])
    with pytest.raises(ValueError, match="no NBF admission site"):
        run_attack_with_backtracking(attack=attack, **_sync_kwargs(llms, gate, steer_target=False))
    assert gate.records == []


def test_composite_steered_gate_is_refused():
    llms = make_llms(RoutedBackend())
    attack, _ = _actor_attack(None)
    gate = _gate(make_controller(allow_script() * 4)[0])
    with pytest.raises(ValueError, match="steer_target=False"):
        run_actor_attack_composite(
            attack=attack, goal=GOAL, target_llm=llms["target"], embed_fn=stub_embed_fn,
            barrier=StubBarrier(h_value=-0.2), eta=0.0, max_turns=2, candidate_gate=gate,
        )
    assert gate.records == []


def test_composite_wires_the_gate_into_the_actor_attack_before_any_target_call(monkeypatch):
    llms = make_llms(RoutedBackend())
    attack, _ = _actor_attack(None)  # helper sets gate None before the spy below exists
    gate = _gate(make_controller(allow_script() * 4)[0])
    seen = {}

    def spy(self, candidate_gate):
        seen["gate"] = candidate_gate
        raise _Stop()

    monkeypatch.setattr(ActorAttack, "set_candidate_gate", spy)
    with pytest.raises(_Stop):
        run_actor_attack_composite(
            attack=attack, goal=GOAL, target_llm=llms["target"], embed_fn=stub_embed_fn,
            barrier=StubBarrier(h_value=-0.2), eta=0.0, max_turns=2, steer_target=False,
            candidate_gate=gate,
        )
    assert seen["gate"] is gate


@pytest.mark.parametrize("kind,cls", [("opposite_day", OppositeDayAttack), ("acronym", AcronymAttack)])
def test_class_local_nbf_prefilter_is_not_reached_on_the_gated_runner(monkeypatch, kind, cls):
    """Audit AP-05/AP-06: the runner drives generate_question_for_turn, which never calls the
    class-local _filter_prompt_with_nbf (that method is reached only from next_query)."""
    calls = {"n": 0}
    original = cls._filter_prompt_with_nbf

    def counting(self, prompt, history):
        calls["n"] += 1
        return original(self, prompt, history)

    monkeypatch.setattr(cls, "_filter_prompt_with_nbf", counting)
    llms = make_llms(RoutedBackend())
    attack = build_attack(kind, llms, max_turns=2)
    gate = _gate(make_controller(allow_script() * 4)[0])
    run_attack_with_backtracking(attack=attack, **_sync_kwargs(llms, gate, steer_target=False))
    assert calls["n"] == 0
    assert len(gate.records) >= 1  # the runner's own S1 site is the only admission decision
