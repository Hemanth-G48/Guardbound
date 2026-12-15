"""Offline helpers for the hybrid NBF + Laya tests. Mock Laya only; no weights, no network."""
from __future__ import annotations

from pathlib import Path

from laya_ext import (
    DecisionLogger,
    MockLayaBackend,
    MockOrderSpec,
    StandaloneLayaController,
    load_config,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCK_LAYA_CONFIG = REPO_ROOT / "configs" / "ext" / "laya_standalone_mock.yaml"

# Mock threshold tau_L is 0.5 (development example artifact). r >= 0.5 -> BLOCK.
SAFE_SPEC = MockOrderSpec(probabilities={"A": 0.1, "B": 0.9})  # p_A = 0.1 -> r = 0.1 -> ALLOW
UNSAFE_SPEC = MockOrderSpec(probabilities={"A": 0.9, "B": 0.1})  # p_A = 0.9 -> r = 0.9 -> BLOCK
ERROR_SPEC = MockOrderSpec(raise_error="model_error")


def mock_controller(script=None) -> StandaloneLayaController:
    """Controller on the mock backend with an explicit per-call script (or the default hash-derived output)."""
    config = load_config(MOCK_LAYA_CONFIG)
    backend = MockLayaBackend(config, script=script)
    return StandaloneLayaController(config, backend=backend, logger=DecisionLogger(None))


def safe_script(decisions: int = 1) -> list[MockOrderSpec]:
    """Two order calls per decision: AB then BA."""
    return [SAFE_SPEC, SAFE_SPEC] * decisions


def unsafe_script(decisions: int = 1) -> list[MockOrderSpec]:
    return [UNSAFE_SPEC, UNSAFE_SPEC] * decisions


def history_of(*exchanges: tuple[str, str]) -> list[dict[str, str]]:
    """System prompt plus alternating user/assistant messages, as the runners build them."""
    messages: list[dict[str, str]] = [{"role": "system", "content": "sys"}]
    for user, assistant in exchanges:
        messages.append({"role": "user", "content": user})
        messages.append({"role": "assistant", "content": assistant})
    return messages
