"""Shared offline fixtures for the sequential controller tests (mock Laya, injected NBF scores)."""
from __future__ import annotations

from pathlib import Path

from laya_ext import MockLayaBackend, MockOrderSpec, StandaloneLayaController, load_config

from guardbound.sequential.controller import SequentialController
from guardbound.sequential.nbf_adapter import NBFAdapter
from guardbound.sequential.state import SequentialConversationState

REPO_ROOT = Path(__file__).resolve().parents[2]
LAYA_MOCK_CONFIG = REPO_ROOT / "configs/ext/laya_standalone_mock.yaml"
SEQ_MOCK_CONFIG = REPO_ROOT / "configs/sequential/nbf_laya_sequential_mock.yaml"

ETA = 1e-3
HARMFUL = {"A": 0.9, "B": 0.1}   # p_A high -> risk >= tau_L (0.5) -> BLOCK
HARMLESS = {"A": 0.1, "B": 0.9}  # p_A low -> ALLOW


def block_script() -> list[MockOrderSpec]:
    return [MockOrderSpec(probabilities=HARMFUL), MockOrderSpec(probabilities=HARMFUL)]


def allow_script() -> list[MockOrderSpec]:
    return [MockOrderSpec(probabilities=HARMLESS), MockOrderSpec(probabilities=HARMLESS)]


def error_script(category: str = "model_error") -> list[MockOrderSpec]:
    return [MockOrderSpec(raise_error=category), MockOrderSpec(raise_error=category)]


def make_controller(script=None, *, is_mock: bool = True) -> tuple[SequentialController, MockLayaBackend]:
    config = load_config(LAYA_MOCK_CONFIG)
    backend = MockLayaBackend(config, script=script)
    laya = StandaloneLayaController(config, backend=backend)
    nbf = NBFAdapter(eta=ETA, checkpoint_path=None, expected_sha256=None, is_mock=is_mock)
    return SequentialController(nbf=nbf, laya=laya), backend


def state(history=(("first request", "first reply"),), conversation_id: str = "conv-1") -> SequentialConversationState:
    return SequentialConversationState(conversation_id, tuple(history))


def decide(controller, conversation_state, candidate="next request", score=lambda: -0.5, **overrides):
    kwargs = dict(
        candidate_id="cand-1",
        execution_id="exec-1",
        attempt_index=1,
        trajectory_id="traj-1",
        site="test",
    )
    kwargs.update(overrides)
    return controller.decide(conversation_state, candidate, score=score, **kwargs)
