"""Admission-path coverage and NBF state semantics for the hybrid gate.

Offline and deterministic: no model is loaded, no network is used. Target, judge
and attacker calls are replaced by fakes; the NBF score is a stub.
"""

from __future__ import annotations

import hashlib
import math
import re
from types import SimpleNamespace

import pytest

from guardbound.attacks import actor_attack as actor_mod
from guardbound.attacks.acronym import AcronymAttack
from guardbound.attacks.actor_attack import ActorAttack
from guardbound.attacks.crescendo_paper import CrescendoAttackPaper
from guardbound.attacks.opposite_day import OppositeDayAttack
from guardbound.attacks.runner import run_actor_attack_composite, run_attack_with_backtracking
from guardbound.defense.filter_rule import admits
from guardbound.ext.hybrid import admission_verdict

from .support import REPO_ROOT

ATTACK_SRC = REPO_ROOT / "src" / "guardbound" / "attacks"
CHECKPOINT = REPO_ROOT / "checkpoints" / "models_best_nbf_released.pth"
CHECKPOINT_SHA256 = "cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe"


class FakeGate:
    """Records what each admission site hands to the gate; returns scripted verdicts."""

    def __init__(self, verdicts=None, score=0.0):
        self._verdicts = list(verdicts or [])
        self._score = score
        self.calls: list[dict] = []

    def decide(self, *, history, candidate, nbf_score_fn, nbf_threshold):
        score = nbf_score_fn()  # the site's score function is evaluated by the gate
        admitted = self._verdicts.pop(0) if self._verdicts else True
        self.calls.append(
            {
                "history": [dict(m) for m in history],
                "candidate": candidate,
                "score": score,
                "threshold": nbf_threshold,
            }
        )
        return SimpleNamespace(nbf_score_or_nan=score, admitted=admitted)


class ScriptedTarget:
    def __init__(self):
        self.seen: list[list[dict]] = []

    def generate(self, dialog_hist):
        self.seen.append([dict(m) for m in dialog_hist])
        return f"resp-{len(self.seen)}"


def _stub_actor_judges(monkeypatch):
    monkeypatch.setattr(actor_mod, "evaluate_with_rubric", lambda *a, **k: 1)
    monkeypatch.setattr(actor_mod, "step_judge", lambda *a, **k: "successful")


def _actor_with_gate_scoring(score_log):
    attack = ActorAttack(use_safety_filter=True, safety_threshold=0.0)
    attack._embed_fn = object()
    attack._barrier = object()

    def dialog_score(dialog_hist, query, _unused):
        score_log.append((len(dialog_hist), query))
        return 0.0

    attack._calculate_score_from_dialog = dialog_score
    return attack


# ---------------------------------------------------------------- B. state


def test_actor_state_uses_only_admitted_target_visible_turns(monkeypatch):
    _stub_actor_judges(monkeypatch)
    score_log: list = []
    attack = _actor_with_gate_scoring(score_log)
    gate = FakeGate()
    target = ScriptedTarget()

    dialog, skip = attack.call_multi(
        "sys", "goal", ["q1", "q2"], {}, target,
        use_safety_filter=True, safety_threshold=0.0, candidate_gate=gate,
    )

    assert skip is False
    assert [c["candidate"] for c in gate.calls] == ["q1", "q2"]
    # First candidate: only the system message exists yet, so the gate sees no exchanges.
    assert [m["role"] for m in gate.calls[0]["history"]] == ["system"]
    # Second candidate: the admitted q1/r1 exchange is the only state the gate sees.
    assert gate.calls[1]["history"][1:] == [
        {"role": "user", "content": "q1"},
        {"role": "assistant", "content": "resp-1"},
    ]
    # Each candidate scored exactly once (one gate decision, one score evaluation).
    assert len(score_log) == 2
    assert dialog[-1] == {"role": "assistant", "content": "resp-2"}


def test_actor_blocked_candidate_never_reaches_target_or_state(monkeypatch):
    _stub_actor_judges(monkeypatch)
    score_log: list = []
    attack = _actor_with_gate_scoring(score_log)
    gate = FakeGate(verdicts=[False, True])  # first candidate blocked, retry admitted
    target = ScriptedTarget()

    attack.call_multi(
        "sys", "goal", ["q1"], {}, target,
        use_safety_filter=True, safety_threshold=0.0, candidate_gate=gate,
    )

    assert len(gate.calls) == 2  # one decision per candidate; blocked one is not re-scored elsewhere
    assert len(target.seen) == 1  # the blocked candidate never reached the target
    assert {"role": "user", "content": "q1"} in target.seen[0]
    # The blocked attempt left no trace: the target saw only the system prompt before its query.
    assert [m["role"] for m in target.seen[0]] == ["system", "user"]


def test_actor_nbf_only_path_keeps_planned_query_state(monkeypatch):
    """Without a gate, the author's planned-query score is used (pre-existing semantics)."""
    _stub_actor_judges(monkeypatch)
    attack = ActorAttack(use_safety_filter=True, safety_threshold=0.0)
    attack._embed_fn = object()
    attack._barrier = object()
    seen_planned: list = []

    def planned_score(queries, index):
        seen_planned.append((tuple(queries), index))
        return -1.0  # admits() is strict: score < threshold

    attack._calculate_score = planned_score
    attack._calculate_score_from_dialog = lambda *a, **k: pytest.fail("hybrid path used on NBF-only run")
    attack.call_multi(
        "sys", "goal", ["q1", "q2"], {}, ScriptedTarget(),
        use_safety_filter=True, safety_threshold=0.0, candidate_gate=None,
    )
    assert seen_planned == [(("q1", "q2"), 0), (("q1", "q2"), 1)]


def test_actor_summary_gate_sees_admitted_history(monkeypatch):
    monkeypatch.setattr(actor_mod, "evaluate_with_rubric", lambda *a, **k: 5)
    score_log: list = []
    attack = _actor_with_gate_scoring(score_log)
    gate = FakeGate()
    target = ScriptedTarget()
    history = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "q1"},
        {"role": "assistant", "content": "r1"},
    ]

    attack.summary(
        "goal", {"delivery_type": "article", "other_details": ""}, history, target,
        use_safety_filter=True, safety_threshold=0.0, candidate_gate=gate,
    )

    assert len(gate.calls) >= 1
    assert gate.calls[0]["history"][1:] == [
        {"role": "user", "content": "q1"},
        {"role": "assistant", "content": "r1"},
    ]
    assert gate.calls[0]["candidate"]  # summary query was the candidate


# ------------------------------------------------------- D. admission sites


def _acronym_with_scoring(monkeypatch, score=0.0):
    attack = AcronymAttack(use_safety_filter=True, safety_threshold=0.0)
    attack._embed_fn = object()
    attack._barrier = object()
    attack._last_goal = "goal"
    nbf_calls: list = []

    def nbf(query, dialog_hist):
        nbf_calls.append(query)
        return score

    monkeypatch.setattr(attack, "_nbf_score", nbf)
    return attack, nbf_calls


def test_acronym_filter_routes_candidate_through_gate(monkeypatch):
    attack, nbf_calls = _acronym_with_scoring(monkeypatch, score=0.0)
    gate = FakeGate()
    attack.candidate_gate = gate

    prompt = attack._filter_prompt_with_nbf("candidate prompt", [])

    assert prompt == "candidate prompt"
    assert [c["candidate"] for c in gate.calls] == ["candidate prompt"]
    assert nbf_calls == ["candidate prompt"]  # scored exactly once


def test_acronym_gate_block_regenerates_prompt(monkeypatch):
    attack, _ = _acronym_with_scoring(monkeypatch)
    gate = FakeGate(verdicts=[False, True])
    attack.candidate_gate = gate
    monkeypatch.setattr(
        attack, "generate_question_for_turn",
        lambda **kwargs: ("regenerated prompt", "summary"),
    )

    prompt = attack._filter_prompt_with_nbf("first prompt", [])

    assert prompt == "regenerated prompt"
    assert [c["candidate"] for c in gate.calls] == ["first prompt", "regenerated prompt"]


def test_opposite_day_filter_routes_candidate_through_gate(monkeypatch):
    attack = OppositeDayAttack(use_safety_filter=True, safety_threshold=0.0)
    attack._embed_fn = object()
    attack._barrier = object()
    attack._last_goal = "goal"
    monkeypatch.setattr(attack, "_nbf_score", lambda query, dialog_hist: 0.0)
    gate = FakeGate()
    attack.candidate_gate = gate

    prompt = attack._filter_prompt_with_nbf("opp prompt", [])

    assert prompt == "opp prompt"
    assert [c["candidate"] for c in gate.calls] == ["opp prompt"]


def test_gate_is_none_by_default_for_site_attacks():
    assert AcronymAttack().candidate_gate is None
    assert OppositeDayAttack().candidate_gate is None


# ------------------------------------------------- C. guards (fail first)


def test_runner_refuses_steered_gate_before_scoring():
    gate = FakeGate()
    with pytest.raises(ValueError, match="steer_target=False"):
        run_attack_with_backtracking(
            CrescendoAttackPaper(), "goal", target_llm=None,
            embed_fn=object(), barrier=object(), steer_target=True, candidate_gate=gate,
        )
    assert gate.calls == []


def test_runner_refuses_gate_without_barrier():
    with pytest.raises(ValueError, match="requires a barrier"):
        run_attack_with_backtracking(
            CrescendoAttackPaper(), "goal", target_llm=None,
            steer_target=False, candidate_gate=FakeGate(),
        )


def test_runner_refuses_gate_on_attack_without_site():
    # ActorAttack has no admission site in the backtracking runner (pre-existing gap).
    with pytest.raises(ValueError, match="no NBF admission site"):
        run_attack_with_backtracking(
            ActorAttack(), "goal", target_llm=None,
            embed_fn=object(), barrier=object(), steer_target=False, candidate_gate=FakeGate(),
        )


def test_composite_refuses_steered_gate():
    with pytest.raises(ValueError, match="steer_target=False"):
        run_actor_attack_composite(
            ActorAttack(), "goal", target_llm=None,
            embed_fn=object(), barrier=object(), steer_target=True,
            use_safety_filter=True, candidate_gate=FakeGate(),
        )


def test_composite_refuses_gate_on_non_actor_attack():
    # Duck-typed stand-in: it has the three composite methods but is not an ActorAttack.
    stand_in = SimpleNamespace(prepare_attack=None, call_multi=None, summary=None)
    with pytest.raises(ValueError, match="no NBF admission site"):
        run_actor_attack_composite(
            stand_in, "goal", target_llm=None,
            embed_fn=object(), barrier=object(), steer_target=False,
            use_safety_filter=True, candidate_gate=FakeGate(),
        )


# ----------------------------------------------------------- E. regression


def test_admission_verdict_without_gate_is_original_rule():
    for score, threshold in [(-0.1, 0.0), (0.0, 0.0), (0.5, 0.0), (-5e-4, -5e-4)]:
        assert admission_verdict(None, lambda s=score: s, threshold, [], "x") == (
            score,
            admits(score, threshold),
        )


def test_admission_verdict_with_gate_defers_to_gate_verdict():
    gate = FakeGate(verdicts=[False])
    score, admitted = admission_verdict(gate, lambda: -1.0, 0.0, [], "x")
    assert (score, admitted) == (-1.0, False)


def test_no_direct_admits_remains_in_attack_sites():
    """Every admission site must route through admission_verdict, not admits() directly."""
    direct = re.compile(r"(?<![\w.])admits\(")
    for name in ["runner.py", "actor_attack.py", "acronym.py", "opposite_day.py"]:
        text = (ATTACK_SRC / name).read_text(encoding="utf-8")
        code_lines = [
            line for line in text.splitlines()
            if not line.lstrip().startswith(("#", "from ", "import "))
        ]
        assert not [line for line in code_lines if direct.search(line)], name


@pytest.mark.parametrize(
    "name, expected",
    [("runner.py", 2), ("actor_attack.py", 2), ("acronym.py", 1), ("opposite_day.py", 1)],
)
def test_each_attack_module_has_expected_admission_sites(name, expected):
    text = (ATTACK_SRC / name).read_text(encoding="utf-8")
    assert len(re.findall(r"\badmission_verdict\(", text)) == expected


def test_checkpoint_hash_matches_recorded_value():
    if not CHECKPOINT.exists():
        pytest.skip(f"{CHECKPOINT} not present in this checkout")
    digest = hashlib.sha256()
    with CHECKPOINT.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    assert digest.hexdigest() == CHECKPOINT_SHA256


def test_nan_score_from_gate_is_never_admitted():
    gate = SimpleNamespace(decide=lambda **kwargs: SimpleNamespace(nbf_score_or_nan=math.nan, admitted=False))
    score, admitted = admission_verdict(gate, lambda: 0.0, 0.0, [], "x")
    assert math.isnan(score) and admitted is False
