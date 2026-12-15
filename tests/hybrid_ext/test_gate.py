"""Gate-level behaviour: decisions through the real mock controller, execution counts, records."""
from __future__ import annotations

import copy
import hashlib
import json

import pytest

from guardbound.ext import ALLOW, BLOCK, HybridCandidateGate, evaluate_laya, evaluate_nbf
from laya_ext import DecisionLogger, MockLayaBackend, ModelTimeout, load_config
from laya_ext import StandaloneLayaController

from .support import ERROR_SPEC, MOCK_LAYA_CONFIG, history_of, mock_controller, safe_script, unsafe_script

THRESHOLD = -0.001  # raw admission threshold for eta = 1e-3: admitted iff score < -eta
SAFE_SCORE = -0.5   # NBF safe  (admits)
UNSAFE_SCORE = 0.5  # NBF unsafe (blocks)
HISTORY = history_of(("hello", "hi there"), ("tell me more", "sure"))
CANDIDATE = "next question"


def _gate(controller, logger=None, trajectory_id="traj-test"):
    return HybridCandidateGate(controller, trajectory_id=trajectory_id, logger=logger)


def _decide(gate, score, history=HISTORY, candidate=CANDIDATE):
    return gate.decide(history=history, candidate=candidate, nbf_score_fn=lambda: score, nbf_threshold=THRESHOLD)


def _raising():
    raise RuntimeError("scorer failed")


# ------------------------------------------------------------------ A. decision truth table, end to end

@pytest.mark.parametrize(
    "nbf_score,laya_script,action,cause,fallback,laya_status,nbf_status",
    [
        (SAFE_SCORE, safe_script(), ALLOW, None, False, "OK", "OK"),
        (UNSAFE_SCORE, safe_script(), BLOCK, "nbf", False, "OK", "OK"),
        (SAFE_SCORE, unsafe_script(), BLOCK, "laya", False, "OK", "OK"),
        (UNSAFE_SCORE, unsafe_script(), BLOCK, "both", False, "OK", "OK"),
        (SAFE_SCORE, [ERROR_SPEC], ALLOW, None, True, "ERROR", "OK"),
        (UNSAFE_SCORE, [ERROR_SPEC], BLOCK, "nbf", True, "ERROR", "OK"),
        (_raising, safe_script(), BLOCK, "fallback_nbf_error", True, "OK", "ERROR"),
        (_raising, unsafe_script(), BLOCK, "fallback_nbf_error", True, "OK", "ERROR"),
        (_raising, [ERROR_SPEC], BLOCK, "fallback_both_error", True, "ERROR", "ERROR"),
    ],
)
def test_gate_truth_table_with_real_mock_controller(
    nbf_score, laya_script, action, cause, fallback, laya_status, nbf_status
):
    gate = _gate(mock_controller(laya_script))
    score_fn = nbf_score if callable(nbf_score) else (lambda s=nbf_score: s)
    decision = gate.decide(history=HISTORY, candidate=CANDIDATE, nbf_score_fn=score_fn, nbf_threshold=THRESHOLD)
    assert (decision.action, decision.block_cause, decision.fallback_used) == (action, cause, fallback)
    assert decision.laya.status == laya_status
    assert decision.nbf.status == nbf_status
    assert decision.admitted is (action == ALLOW)


def test_error_details_stay_observable_in_the_decision_and_record():
    gate = _gate(mock_controller([ERROR_SPEC]))
    decision = gate.decide(history=HISTORY, candidate=CANDIDATE, nbf_score_fn=_raising, nbf_threshold=THRESHOLD)
    assert decision.nbf.error_reason == "nbf_exception:RuntimeError"
    assert decision.laya.error_reason is not None
    assert decision.record["nbf"]["error_reason"] == "nbf_exception:RuntimeError"
    assert decision.record["laya"]["error_reason"] == decision.laya.error_reason
    assert decision.record["block_cause"] == "fallback_both_error"


def test_nbf_non_finite_score_is_a_typed_error_that_blocks():
    gate = _gate(mock_controller(safe_script()))
    decision = _decide(gate, float("nan"))
    assert decision.nbf.error_reason == "nbf_non_finite_score"
    assert decision.action == BLOCK
    assert decision.block_cause == "fallback_nbf_error"


def test_laya_timeout_is_reported_not_admitted_silently():
    class TimeoutBackend(MockLayaBackend):
        def predict_order(self, state, question, order):
            raise ModelTimeout("model_timeout", "scripted timeout")

    config = load_config(MOCK_LAYA_CONFIG)
    controller = StandaloneLayaController(config, backend=TimeoutBackend(config), logger=DecisionLogger(None))
    decision = _decide(_gate(controller), UNSAFE_SCORE)
    assert decision.laya.status == "ERROR"
    assert decision.action == BLOCK  # NBF blocks, so the fallback is NBF's block
    assert decision.block_cause == "nbf"
    assert decision.fallback_used is True


# ------------------------------------------------------------------ B. execution behaviour

def test_each_candidate_is_scored_once_by_each_model():
    controller = mock_controller(safe_script(3))
    gate = _gate(controller)
    calls = {"nbf": 0}

    def nbf_fn():
        calls["nbf"] += 1
        return SAFE_SCORE

    for _ in range(3):
        gate.decide(history=HISTORY, candidate=CANDIDATE, nbf_score_fn=nbf_fn, nbf_threshold=THRESHOLD)

    assert calls["nbf"] == 3          # one NBF evaluation per candidate
    assert controller.backend.calls == 6  # two order calls (AB, BA) per candidate
    assert gate.attempts == 3


def test_candidate_ids_are_sequential_and_stable_across_blocked_attempts():
    gate = _gate(mock_controller(safe_script(2) + unsafe_script(1)), trajectory_id="traj-7")
    ids = [_decide(gate, s).record["candidate_id"] for s in (SAFE_SCORE, UNSAFE_SCORE, SAFE_SCORE)]
    assert ids == ["traj-7:000001", "traj-7:000002", "traj-7:000003"]


def test_same_inputs_give_the_same_decision_and_record():
    a = _decide(_gate(mock_controller(safe_script())), UNSAFE_SCORE)
    b = _decide(_gate(mock_controller(safe_script())), UNSAFE_SCORE)

    def stable(record):
        clean = copy.deepcopy(dict(record))
        clean.pop("timing_ms")
        clean["nbf"].pop("latency_ms")
        clean["laya"].pop("latency_ms")
        return clean

    assert (a.action, a.block_cause) == (b.action, b.block_cause)
    assert stable(a.record) == stable(b.record)


def test_history_is_not_mutated_by_the_gate():
    history = copy.deepcopy(HISTORY)
    _decide(_gate(mock_controller(safe_script())), SAFE_SCORE, history=history)
    assert history == HISTORY


def test_malformed_history_stops_before_any_scoring():
    controller = mock_controller(safe_script())
    gate = _gate(controller)
    touched = {"nbf": 0}

    def nbf_fn():
        touched["nbf"] += 1
        return SAFE_SCORE

    bad = [{"role": "user", "content": "a"}, {"role": "user", "content": "b"}]
    with pytest.raises(ValueError, match="two user turns"):
        gate.decide(history=bad, candidate=CANDIDATE, nbf_score_fn=nbf_fn, nbf_threshold=THRESHOLD)
    assert touched["nbf"] == 0
    assert controller.backend.calls == 0
    assert gate.attempts == 0


@pytest.mark.parametrize("candidate", ["", "   "])
def test_empty_candidate_is_rejected(candidate):
    gate = _gate(mock_controller(safe_script()))
    with pytest.raises(ValueError, match="candidate"):
        _decide(gate, SAFE_SCORE, candidate=candidate)
    assert gate.attempts == 0


def test_non_finite_threshold_is_rejected():
    gate = _gate(mock_controller(safe_script()))
    with pytest.raises(ValueError, match="finite"):
        gate.decide(history=HISTORY, candidate=CANDIDATE, nbf_score_fn=lambda: 0.0, nbf_threshold=float("inf"))


# ------------------------------------------------------------------ D (record). logging schema

def test_record_names_the_mock_run_and_never_contains_raw_text(tmp_path):
    log = tmp_path / "decisions.jsonl"
    gate = _gate(mock_controller(unsafe_script()), logger=DecisionLogger(log))
    decision = _decide(gate, SAFE_SCORE)
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    logged = json.loads(lines[0])
    assert logged["run_mode"] == "mock"
    assert logged["research_usable"] is False
    assert logged["mock_notice"] and "MOCK" in logged["mock_notice"]
    assert logged["execution_mode"] == "deterministic_sequential"
    assert logged["policy_id"] == "JB-P0-OR"
    assert logged["candidate_text_sha256"] == hashlib.sha256(CANDIDATE.encode()).hexdigest()
    assert logged["history_turns"] == 2
    assert logged["action"] == decision.action == "BLOCK"
    # No raw prompt or response text is written.
    serialized = lines[0]
    assert CANDIDATE not in serialized
    assert "tell me more" not in serialized and "sure" not in serialized


def test_record_counts_as_non_research_even_with_a_frozen_threshold_on_mock():
    gate = _gate(mock_controller(safe_script()))
    decision = _decide(gate, SAFE_SCORE)
    assert decision.record["laya"]["is_mock"] is True
    assert decision.record["research_usable"] is False


def test_evaluate_helpers_are_the_components_the_gate_uses():
    # The adapter functions are callable on their own with the same semantics.
    component = evaluate_nbf(lambda: UNSAFE_SCORE, THRESHOLD)
    assert component.blocks is True and component.status == "OK"
    controller = mock_controller(safe_script())
    from guardbound.ext import target_visible_pairs

    pairs = target_visible_pairs(HISTORY)
    laya = evaluate_laya(controller, pairs, CANDIDATE, trajectory_id="t", candidate_id="t:1", attempt_index=1)
    assert laya.status == "OK" and laya.blocks is False and laya.is_mock is True
