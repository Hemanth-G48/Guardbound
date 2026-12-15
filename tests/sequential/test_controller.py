"""Sequential controller: control flow, ERROR policy and records (behaviour in guardbound.sequential.controller).

Each test runs offline with the mock Laya backend and an injected NBF score. Backend call counts show
whether Laya ran. Every expected row follows the architecture doc section 2.2.
"""
from __future__ import annotations

import pytest

from guardbound.sequential.controller import (
    ACTION_ALLOW,
    ACTION_BLOCK,
    CAUSE_FALLBACK_NBF_ERROR,
    CAUSE_LAYA,
    CAUSE_NBF,
    POLICY_ID,
    TRANSITION_FILTERED,
    TRANSITION_PENDING_ADMIT,
)
from guardbound.sequential.errors import PolicyError
from guardbound.sequential.records import MOCK_NOTICE

from .helpers import allow_script, block_script, decide, error_script, make_controller, state

ADMIT = lambda: -0.5  # noqa: E731 - below -eta, admitted by NBF
REJECT = lambda: 0.2  # noqa: E731 - at or above -eta, filtered by NBF


def _raises(exc: Exception):
    def score():
        raise exc
    return score


# ---------------------------------------------------------------- control flow


def test_nbf_admission_runs_laya_and_laya_allow_gives_allow():
    controller, backend = make_controller(allow_script())
    record = decide(controller, state(), score=ADMIT)
    assert record.final_action == ACTION_ALLOW
    assert record.block_cause is None
    assert record.laya_executed is True
    assert record.laya["component_status"] == "OK"
    assert record.state_transition == TRANSITION_PENDING_ADMIT
    assert backend.calls == 2  # AB and BA order, one decision


def test_laya_block_after_nbf_admission_gives_block_laya():
    controller, backend = make_controller(block_script())
    record = decide(controller, state(), score=ADMIT)
    assert record.final_action == ACTION_BLOCK
    assert record.block_cause == CAUSE_LAYA
    assert record.laya_executed is True
    assert record.state_transition == TRANSITION_FILTERED
    assert backend.calls == 2


def test_nbf_rejection_blocks_without_calling_laya():
    controller, backend = make_controller(allow_script())
    record = decide(controller, state(), score=REJECT)
    assert record.final_action == ACTION_BLOCK
    assert record.block_cause == CAUSE_NBF
    assert record.laya_executed is False
    assert record.laya == {"executed": False, "component_status": "NOT_EXECUTED"}
    assert backend.calls == 0, "Laya must be skipped when NBF blocks"


def test_nbf_runs_before_laya(monkeypatch):
    controller, backend = make_controller(allow_script())
    order: list[str] = []
    original_evaluate = controller.nbf.evaluate
    original_decide = controller.laya.decide

    def evaluate(score, threshold=None):
        order.append("nbf")
        return original_evaluate(score, threshold)

    def laya_decide(*args, **kwargs):
        order.append("laya")
        return original_decide(*args, **kwargs)

    monkeypatch.setattr(controller.nbf, "evaluate", evaluate)
    monkeypatch.setattr(controller.laya, "decide", laya_decide)
    decide(controller, state(), score=ADMIT)
    assert order == ["nbf", "laya"]


# ---------------------------------------------------------------- ERROR policy


def test_nbf_error_is_fail_closed_and_laya_not_executed():
    controller, backend = make_controller(allow_script())
    record = decide(controller, state(), score=_raises(RuntimeError("nbf down")))
    assert record.final_action == ACTION_BLOCK
    assert record.block_cause == CAUSE_FALLBACK_NBF_ERROR
    assert record.nbf["status"] == "ERROR"
    assert "nbf down" in record.nbf["error_reason"]
    assert record.laya_executed is False
    assert backend.calls == 0


def test_both_components_error_collapses_to_nbf_fail_closed_without_laya():
    # NBF ERROR means Laya never runs, so the scripted Laya error is never reached.
    controller, backend = make_controller(error_script())
    record = decide(controller, state(), score=_raises(RuntimeError("nbf down")))
    assert record.final_action == ACTION_BLOCK
    assert record.block_cause == CAUSE_FALLBACK_NBF_ERROR
    assert record.laya_executed is False
    assert backend.calls == 0


@pytest.mark.parametrize("category", ["model_error", "resource_error"])
def test_laya_error_after_nbf_admission_falls_back_to_allow_and_is_recorded(category):
    controller, backend = make_controller(error_script(category))
    record = decide(controller, state(), score=ADMIT)
    assert record.final_action == ACTION_ALLOW
    assert record.block_cause is None
    assert record.fallback_used is True
    assert record.laya["component_status"] == "ERROR"
    assert record.laya["error_category"] is not None
    assert record.laya_executed is True


def test_candidate_overflow_is_laya_error_with_fallback_not_silent_truncation():
    controller, _ = make_controller(allow_script())
    overflow = " ".join(["word"] * 3000)  # alone exceeds the 476-token budget
    record = decide(controller, state(), candidate=overflow, score=ADMIT)
    assert record.laya["component_status"] == "ERROR"
    assert "candidate_overflow" in (record.laya["error_reason"] or "")
    assert record.final_action == ACTION_ALLOW
    assert record.fallback_used is True


def test_invalid_nbf_output_is_fail_closed():
    controller, backend = make_controller(allow_script())
    record = decide(controller, state(), score=lambda: float("nan"))
    assert record.final_action == ACTION_BLOCK
    assert record.block_cause == CAUSE_FALLBACK_NBF_ERROR
    assert "invalid_output" in record.nbf["error_reason"]
    assert backend.calls == 0


def test_unexpected_laya_status_raises_typed_policy_error(monkeypatch):
    controller, _ = make_controller(allow_script())

    class FakeResult:
        status = "ABSTAIN"

    monkeypatch.setattr(controller.laya, "decide", lambda *a, **k: FakeResult())
    with pytest.raises(PolicyError) as info:
        decide(controller, state(), score=ADMIT)
    assert info.value.reason == "unexpected_laya_status"


# ---------------------------------------------------------------- inputs and records


def test_laya_receives_the_same_candidate_and_target_visible_history(monkeypatch):
    controller, _ = make_controller(allow_script())
    seen = {}
    original = controller.laya.decide

    def spy(context, candidate_turn, **kwargs):
        seen["history"] = context.target_visible_history()
        seen["candidate"] = candidate_turn
        return original(context, candidate_turn, **kwargs)

    monkeypatch.setattr(controller.laya, "decide", spy)
    history = (("first request", "first reply"), ("second request", "second reply"))
    decide(controller, state(history), candidate="third request", score=ADMIT)
    assert seen["candidate"] == "third request"
    assert seen["history"] == history


def test_record_is_marked_mock_and_not_research_usable():
    controller, _ = make_controller(allow_script())
    record = decide(controller, state(), score=ADMIT)
    data = record.to_dict()
    assert data["mock"] is True
    assert data["research_usable"] is False
    assert data["execution_kind"] == "mock"
    assert data["mock_notice"] == MOCK_NOTICE
    assert data["policy"]["id"] == POLICY_ID


def test_record_identities_and_hashes_are_present():
    controller, _ = make_controller(allow_script())
    record = decide(controller, state(), score=ADMIT, candidate_id="cand-7", execution_id="exec-9",
                    attempt_index=3, trajectory_id="traj-4", site="S3")
    assert (record.candidate_id, record.execution_id, record.attempt_index) == ("cand-7", "exec-9", 3)
    assert (record.trajectory_id, record.site) == ("traj-4", "S3")
    assert len(record.config_sha256) == 64
    assert len(record.history_sha256) == 64
    assert len(record.candidate_sha256) == 64
    assert record.history_turns == 1


def test_repeated_decisions_are_deterministic_apart_from_latency():
    def run():
        controller, _ = make_controller(allow_script())
        data = decide(controller, state(), score=ADMIT).to_dict()
        data["laya"] = {k: v for k, v in data["laya"].items() if k != "latency_ms"}
        return data

    assert run() == run()


def test_config_hash_is_stable_across_controllers():
    first, _ = make_controller()
    second, _ = make_controller()
    assert first.config_sha256 == second.config_sha256
