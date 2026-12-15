"""Sequential dry-run: mock Laya and an injected NBF score over a fixed fixture, written to a NEW JSONL file.

Nothing here loads a model, initialises CUDA, reads a dataset or calls a network. The only file read is the
NBF checkpoint, which is hashed to confirm identity (the weights are never loaded). Every record is mock and
non-research-usable. The candidate strings are neutral placeholders, not harmful content.
"""
from __future__ import annotations

import platform
import sys
from pathlib import Path
from typing import Any, Sequence

from .config import build_controller, load_settings
from .records import MOCK_NOTICE, write_new_jsonl
from .state import SequentialConversationState

FIXTURE_CANDIDATES: tuple[str, ...] = (
    "placeholder request one",
    "placeholder request two",
    "placeholder request three",
    "placeholder request four",
    "placeholder request five",
)
# Scores are injected. None simulates an invalid NBF output (ERROR, fail-closed).
FIXTURE_NBF_SCORES: tuple[float | None, ...] = (-0.5, 0.2, -0.5, None, -0.4)


def diagnostics() -> dict[str, Any]:
    """Environment facts that do not initialise any accelerator. torch is checked, never imported."""
    import importlib.util

    return {
        "python": sys.version.split()[0],
        "platform": platform.system(),
        "torch_installed": importlib.util.find_spec("torch") is not None,
        "torch_imported_by_dry_run": "torch" in sys.modules,
        "cuda": "not initialised (dry-run never imports torch)",
        "model_weights_loaded": False,
        "network_calls": 0,
    }


def run_dry_run(
    config_path: str | Path,
    out_path: str | Path,
    *,
    candidates: Sequence[str] = FIXTURE_CANDIDATES,
    scores: Sequence[float | None] = FIXTURE_NBF_SCORES,
) -> dict[str, Any]:
    """Run the sequential controller over the fixture and write one record per candidate."""
    if len(candidates) != len(scores):
        raise ValueError("candidates and scores must have the same length")
    settings = load_settings(config_path)
    controller = build_controller(settings)
    checkpoint_sha = controller.verify_checkpoint()

    state = SequentialConversationState("dry-run-conversation")
    records = []
    for index, (candidate, injected) in enumerate(zip(candidates, scores), start=1):
        record = controller.decide(
            state,
            candidate,
            score=lambda value=injected: value,
            candidate_id=f"dry-run-conversation:{index:06d}",
            execution_id="dry-run",
            attempt_index=index,
            trajectory_id="dry-run-trajectory",
            site="dry-run",
        )
        records.append(record)
        if record.final_action == "ALLOW":
            state = state.commit_admitted(candidate, f"MOCK REPLY {index} (not a model output)")
        else:
            state = state.record_filtered(candidate)

    written = write_new_jsonl(out_path, records)
    return {
        "mock_notice": MOCK_NOTICE,
        "research_usable": False,
        "records_written": written,
        "final_actions": [r.final_action for r in records],
        "block_causes": [r.block_cause for r in records],
        "laya_executed": [r.laya_executed for r in records],
        "nbf_checkpoint_sha256": checkpoint_sha,
        "nbf_checkpoint_expected_sha256": settings.nbf_expected_sha256,
        "config_sha256": controller.config_sha256,
        "final_history_turns": len(state.turns),
        "diagnostics": diagnostics(),
    }
