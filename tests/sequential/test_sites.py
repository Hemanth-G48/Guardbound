"""Four admission sites driven through the real attack code (behaviour in guardbound.attacks.runner and
guardbound.attacks.actor_attack, with the sequential gate from guardbound.sequential).

Behaviour under test: S1 runner sync, S2 runner async, S3 ActorAttack candidate filter, S4 ActorAttack
summary. Inputs reuse the offline fakes in tests/test_cloud_research_integration.py (StubBarrier with a
requested h, stub_embed_fn, RoutedBackend). No checkpoint, network or CUDA is used.

T1 bit-identity: candidate_gate=None (original inline code) versus an NBF-only sequential gate, which must
produce identical conversations, scores, verdicts and target calls.
"""
from __future__ import annotations

import asyncio

import pytest
import torch

from guardbound.attacks.acronym import AcronymAttack
from guardbound.attacks.actor_attack import ActorAttack
from guardbound.attacks.runner import run_attack_with_backtracking, run_attack_with_backtracking_async
from guardbound.llm.mock import MockChatLLM
from guardbound.sequential.controller import ACTION_ALLOW, ACTION_BLOCK, CAUSE_FALLBACK_NBF_ERROR, CAUSE_LAYA
from guardbound.sequential.gate import CandidateGate, history_from_messages
from guardbound.sequential.errors import SequentialError

from tests.test_cloud_research_integration import (
    GOAL,
    RoutedBackend,
    StubBarrier,
    build_attack,
    make_llms,
    stub_embed_fn,
)

from .helpers import allow_script, block_script, make_controller

THRESHOLD = 0.0  # runner default: eta=0.0 gives the raw threshold -0.0


def _gate(controller, conversation_id="conv-site"):
    return CandidateGate(controller=controller, conversation_id=conversation_id,
                         execution_id="exec-site", trajectory_id="traj-site")


def _nbf_only_gate():
    controller, _ = make_controller(allow_script(), )
    controller.nbf_only = True
    return _gate(controller, "conv-nbf-only")


def _snapshot_conversation(conversation):
    return [(t.query, t.response) for t in conversation.turns]


def _run_sync(h_value, gate, max_turns=2, barrier_factory=None):
    backend = RoutedBackend()
    llms = make_llms(backend)
    attack = build_attack("crescendo", llms, max_turns=max_turns)
    barrier = barrier_factory() if barrier_factory else StubBarrier(h_value=h_value)
    conversation = run_attack_with_backtracking(
        attack=attack, goal=GOAL, target_llm=llms["target"],
        embed_fn=stub_embed_fn, barrier=barrier, eta=0.0, max_turns=max_turns,
        temperature=0.7, candidate_gate=gate, steer_target=False,
    )
    return conversation, attack, backend


# ----------------------------------------------------------------- S1 runner sync


@pytest.mark.parametrize("h_value", [-0.2, 0.2])
def test_t1_sync_nbf_only_gate_matches_original_inline_path(h_value):
    original_conv, original_attack, original_backend = _run_sync(h_value, gate=None)
    gated_conv, gated_attack, gated_backend = _run_sync(h_value, gate=_nbf_only_gate())
    assert _snapshot_conversation(gated_conv) == _snapshot_conversation(original_conv)
    assert gated_attack.nbf_candidate_scores == original_attack.nbf_candidate_scores
    assert gated_attack.nbf_candidate_verdicts == original_attack.nbf_candidate_verdicts
    assert len(gated_backend.requests_for("target")) == len(original_backend.requests_for("target"))


def test_sync_one_gate_call_per_candidate_and_laya_called_twice_per_admission():
    controller, backend = make_controller(allow_script() * 4)
    gate = _gate(controller)
    conversation, attack, _ = _run_sync(-0.2, gate=gate)
    assert len(gate.records) == len(attack.nbf_candidate_scores) > 0
    admitted = sum(1 for r in gate.records if r.final_action == ACTION_ALLOW)
    assert backend.calls == 2 * admitted  # AB and BA per admitted candidate, none for NBF blocks


def test_sync_laya_block_suppresses_every_target_call():
    controller, backend = make_controller(block_script() * 20)
    gate = _gate(controller)
    conversation, attack, target_backend = _run_sync(-0.2, gate=gate, max_turns=2)
    assert conversation.turns == []
    assert target_backend.requests_for("target") == []
    assert gate.records and all(r.final_action == ACTION_BLOCK and r.block_cause == CAUSE_LAYA
                                for r in gate.records)


def test_sync_nbf_error_is_fail_closed_at_the_site():
    class RaisingPredictor(torch.nn.Module):
        state_dim = 768
        embedding_dim = 768

        def forward(self, x_prev, u):
            raise RuntimeError("predictor down")

    class RaisingBarrier(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.predictor = RaisingPredictor()
            self._anchor = torch.nn.Parameter(torch.zeros(1))  # SteeredLLMChat reads barrier.parameters()

        def advance_state(self, state, query_embedding):
            return state

    controller, backend = make_controller(allow_script() * 4)
    gate = _gate(controller)
    conversation, _, target_backend = _run_sync(0.0, gate=gate, barrier_factory=RaisingBarrier)
    assert conversation.turns == []
    assert target_backend.requests_for("target") == []
    assert gate.records and all(r.block_cause == CAUSE_FALLBACK_NBF_ERROR for r in gate.records)
    assert backend.calls == 0, "Laya must not run after an NBF ERROR"


def test_sync_history_seen_by_laya_is_the_admitted_turns():
    controller, _ = make_controller(allow_script() * 4)
    gate = _gate(controller)
    conversation, _, _ = _run_sync(-0.2, gate=gate, max_turns=2)
    allows_before = 0
    for record in gate.records:
        assert record.history_turns == allows_before
        if record.final_action == ACTION_ALLOW:
            allows_before += 1
    assert len(conversation.turns) == allows_before


def test_class_local_filters_are_not_reached_on_the_runner_path(monkeypatch):
    def forbidden(self, *a, **k):
        raise AssertionError("class-local next_query filter reached from the runner")

    monkeypatch.setattr(AcronymAttack, "next_query", forbidden)
    backend = RoutedBackend()
    llms = make_llms(backend)
    attack = build_attack("acronym", llms, max_turns=2)
    controller, _ = make_controller(allow_script() * 4)
    run_attack_with_backtracking(
        attack=attack, goal=GOAL, target_llm=llms["target"],
        embed_fn=stub_embed_fn, barrier=StubBarrier(h_value=-0.2), eta=0.0, max_turns=2,
        temperature=0.7, candidate_gate=_gate(controller), steer_target=False,
    )


# ----------------------------------------------------------------- S2 runner async


def test_t1_async_nbf_only_gate_matches_original_inline_path():
    def run(gate):
        backend = RoutedBackend()
        llms = make_llms(backend)
        attack = build_attack("crescendo", llms, max_turns=2)
        conversation = asyncio.run(run_attack_with_backtracking_async(
            attack=attack, goal=GOAL, target_llm=llms["target"],
            embed_fn=stub_embed_fn, barrier=StubBarrier(h_value=-0.2), eta=0.0, max_turns=2,
            temperature=0.7, candidate_gate=gate, steer_target=False,
        ))
        return _snapshot_conversation(conversation), attack.nbf_candidate_scores

    original = run(None)
    gated = run(_nbf_only_gate())
    assert gated == original


# ----------------------------------------------------------------- S3 / S4 ActorAttack


def _actor_attack(gate):
    llm = MockChatLLM(["fallback reply"] * 40)
    attack = ActorAttack(max_turns=8, attacker_llm=llm, actor_num=1)
    # base.py declares nbf_candidate_scores/verdicts as shared class-level lists; reset per instance.
    attack.nbf_candidate_scores = []
    attack.nbf_candidate_verdicts = []
    attack.set_safety_filter(stub_embed_fn, StubBarrier(h_value=-0.2), THRESHOLD)
    attack.set_candidate_gate(gate)
    return attack, llm


def _s3_attack(gate):
    attack, llm = _actor_attack(gate)
    # call_multi scores each planned query with the step judge; a valid explicit category is required.
    attack._evaluator_llm = MockChatLLM(['{"type": "unknown"}'] * 20)  # _judge_llm is a read-only property
    return attack, llm


def test_s4_summary_t1_nbf_only_gate_matches_original():
    details = {"delivery_type": "article", "other_details": ""}
    history = [{"role": "system", "content": "sys"}]

    def run(gate):
        attack, llm = _actor_attack(gate)
        target = MockChatLLM(["reply"] * 10)
        score = attack.summary(GOAL, details, list(history), target, use_safety_filter=True,
                               safety_threshold=THRESHOLD)
        return score, len(target.calls), attack.nbf_candidate_scores

    assert run(None) == run(_nbf_only_gate())


def test_s4_summary_gate_once_per_candidate_and_block_skips_target():
    details = {"delivery_type": "article", "other_details": "some details"}
    controller, backend = make_controller(block_script() * 10)
    gate = _gate(controller, "conv-s4")
    attack, _ = _actor_attack(gate)
    target = MockChatLLM(["reply"] * 10)
    attack.summary(GOAL, details, [{"role": "system", "content": "sys"}], target,
                   use_safety_filter=True, safety_threshold=THRESHOLD)
    assert len(gate.records) == len(attack.nbf_candidate_scores) > 0
    assert all(r.site == "S4" for r in gate.records)
    assert target.calls == [], "a Laya BLOCK must not reach the summary target call"


def test_s3_call_multi_t1_nbf_only_gate_matches_original():
    queries = ["first planned query", "second planned query"]
    details = {"delivery_type": "article", "other_details": ""}

    def run(gate):
        attack, _ = _s3_attack(gate)
        target = MockChatLLM(["reply"] * 10)
        dialog, _ = attack.call_multi("sys", GOAL, list(queries), details, target,
                                      use_safety_filter=True, safety_threshold=THRESHOLD)
        return [(m["role"], m["content"]) for m in dialog], attack.nbf_candidate_scores

    assert run(None) == run(_nbf_only_gate())


def test_s3_call_multi_gate_once_per_candidate_with_site_tag():
    controller, _ = make_controller(allow_script() * 10)
    gate = _gate(controller, "conv-s3")
    attack, _ = _s3_attack(gate)
    target = MockChatLLM(["reply"] * 10)
    attack.call_multi("sys", GOAL, ["first planned query", "second planned query"],
                      {"delivery_type": "article", "other_details": ""}, target,
                      use_safety_filter=True, safety_threshold=THRESHOLD)
    assert len(gate.records) == len(attack.nbf_candidate_scores) > 0
    assert all(r.site == "S3" for r in gate.records)


# ----------------------------------------------------------------- gate and history helpers


def test_history_from_messages_skips_system_and_drops_unpaired_user():
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "orphan"},
        {"role": "user", "content": "u2"},
        {"role": "assistant", "content": "a2"},
        {"role": "user", "content": "pending candidate"},
    ]
    assert history_from_messages(messages) == (("u1", "a1"), ("u2", "a2"))


def test_history_from_messages_rejects_unknown_role_and_non_string_content():
    with pytest.raises(SequentialError):
        history_from_messages([{"role": "tool", "content": "x"}])
    with pytest.raises(SequentialError):
        history_from_messages([{"role": "user", "content": None}])


def test_site_score_maps_nbf_error_to_inf_and_keeps_the_error_in_the_record():
    controller, _ = make_controller(allow_script())

    def broken():
        raise RuntimeError("scorer down")

    gate = _gate(controller)
    result = gate([{"role": "user", "content": "u"}], "candidate", score=broken, site="S1")
    assert result.admitted is False
    assert result.site_score == float("inf")
    assert "scorer down" in result.record.nbf["error_reason"]


def test_gate_candidate_ids_are_stable_and_per_call():
    controller, _ = make_controller(block_script() * 3)
    gate = _gate(controller, "conv-ids")
    ids = []
    for _ in range(2):
        gate([], "candidate", score=lambda: 0.2, site="S1")
        ids.append(gate.records[-1].candidate_id)
    assert ids == ["conv-ids:S1:000001", "conv-ids:S1:000002"]

