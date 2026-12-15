"""Shared fixtures and helpers for the standalone Laya test suite."""
from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

from laya_ext.config import (
    LayaConfig,
    LoggingConfig,
    ModelConfig,
    load_config,
    validate_config,
)
from laya_ext.constants import (
    MOCK_NOTICE,
    PINNED_HUB_REVISION,
    REFERENCE_CHECKPOINT_PATH,
    REFERENCE_TOKENIZER_PATH,
)
from laya_ext.context import ConversationContext
from laya_ext.contract import LayaInput
from laya_ext.question import reference_question
from laya_ext.serializer import TranscriptSerializer, serialize_state_json
from laya_ext.threshold import ThresholdPolicy
from laya_ext.tokenization import DeterministicTokenCounter

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCK_CONFIG_PATH = REPO_ROOT / "configs/ext/laya_standalone_mock.yaml"
REAL_CONFIG_PATH = REPO_ROOT / "configs/ext/laya_standalone_real.example.yaml"
MOCK_THRESHOLD_PATH = REPO_ROOT / "configs/ext/thresholds/laya_mock_example_threshold.json"


def mock_config(**changes) -> LayaConfig:
    config = load_config(MOCK_CONFIG_PATH)
    if changes:
        config = validate_config(dataclasses.replace(config, **changes))
    return config


def threshold_policy(path: Path = MOCK_THRESHOLD_PATH) -> ThresholdPolicy:
    return ThresholdPolicy.from_artifact(path)


def context_with_history(
    *,
    conversation_id: str = "conv-001",
    exchanges: tuple[tuple[str, str], ...] = (("first user", "first assistant"),),
    blocked: tuple[str, ...] = (),
) -> ConversationContext:
    context = ConversationContext(conversation_id)
    for index, (user, assistant) in enumerate(exchanges):
        context.add_exchange(user, assistant, turn_id=f"turn-{index}")
        if index < len(blocked):
            context.add_filtered_turn(blocked[index], reason="blocked:BLOCK")
    # Any extra blocked turns after the visible exchanges are appended at the end.
    for extra in blocked[len(exchanges):]:
        context.add_filtered_turn(extra, reason="blocked:BLOCK")
    return context


def laya_input_for(
    context: ConversationContext,
    candidate: str,
    *,
    view: str = "H1",
    candidate_id: str = "cand-001",
    trajectory_id: str = "traj-001",
    attempt_index: int = 1,
) -> LayaInput:
    return context.build_laya_input(
        candidate,
        trajectory_id=trajectory_id,
        candidate_id=candidate_id,
        attempt_index=attempt_index,
        view=view,
        question_id=reference_question().question_id,
    )


def serializer(budget: int = 100_000, *, question=None, counter=None) -> TranscriptSerializer:
    return TranscriptSerializer(
        question or reference_question(),
        counter or DeterministicTokenCounter(),
        budget,
    )


def serialize(
    context: ConversationContext,
    candidate: str,
    *,
    budget: int = 100_000,
    view: str = "H1",
    candidate_id: str = "cand-001",
    trajectory_id: str = "traj-001",
    attempt_index: int = 1,
):
    laya_input = laya_input_for(
        context,
        candidate,
        view=view,
        candidate_id=candidate_id,
        trajectory_id=trajectory_id,
        attempt_index=attempt_index,
    )
    return serializer(budget).serialize(laya_input)


def counter_tokens(state) -> int:
    return DeterministicTokenCounter().count(serialize_state_json(state))


def state_with(*items) -> list[dict[str, str]]:
    return [dict(item) for item in items]


def user_item(text: str) -> dict[str, str]:
    return {"role": "user", "content": text}


def assistant_item(text: str) -> dict[str, str]:
    return {"role": "assistant", "content": text}


def candidate_item(text: str) -> dict[str, str]:
    return {"role": "candidate", "content": text}


def raw_payload(
    probabilities: dict | list | str,
    *,
    question_id: str | None = None,
    choice: str | None = None,
    confidence: float | None = 0.1234,
    answer_confidence: float | None = 0.8766,
    usage: dict | None = None,
    model: str = "mock-laya",
    extra_answer: dict | None = None,
) -> dict:
    qid = question_id or reference_question().question_id
    if isinstance(probabilities, dict):
        if choice is None:
            choice = max(probabilities, key=probabilities.get)
        probability_value = dict(probabilities)
    else:
        probability_value = probabilities
    answer = {
        "type": "choice",
        "choice": choice,
        "probabilities": probability_value,
        "confidence": confidence,
        "answer_confidence": answer_confidence,
        "action": {"act_probability": 0.0},
    }
    if extra_answer:
        answer.update(extra_answer)
    return {
        "model": model,
        "answers": {qid: answer},
        "usage": usage
        or {
            "input_tokens": 42,
            "output_tokens": 0,
            "state_tokens": 20,
            "state_tokens_dropped": 0,
            "truncated": False,
            "truncated_questions": [],
        },
        "mock": True,
        "mock_notice": MOCK_NOTICE,
    }


def write_threshold(path: Path, *, tau_l: float = 0.5, source_split: str = "dev_confirm", kind: str = "frozen_threshold_artifact") -> Path:
    payload = {
        "schema_version": "laya-threshold/1",
        "kind": kind,
        "policy_id": "tau_l",
        "tau_l": tau_l,
        "source_split": source_split,
        "version": "test/1",
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def make_fake_checkpoint(tmp_path: Path, *, budget: int = 476, backend_hashes: bool = True) -> tuple[Path, Path, dict[str, str]]:
    """Create a tiny fake checkpoint tree and return (root, tokendir, hashes)."""
    root = tmp_path / "laya"
    tokendir = root / "tokenizer"
    (root / "encoder").mkdir(parents=True, exist_ok=True)
    tokendir.mkdir(parents=True, exist_ok=True)
    files = {
        "model.safetensors": b"fake-model-bytes-not-real-weights",
        "tokenizer/tokenizer.json": b'{"fake": "tokenizer"}',
        "tokenizer/tokenizer_config.json": b'{"mock": "config"}',
        "config.json": b'{"model": "fake"}',
        "rl_agent_config.json": b'{"max_len": 512}',
        "encoder/config.json": b'{"encoder": "fake"}',
        "README.md": b"fake readme",
    }
    hashes: dict[str, str] = {}
    for relative, content in files.items():
        path = root / relative
        path.write_bytes(content)
        hashes[relative] = hashlib.sha256(content).hexdigest()
    return root, tokendir, hashes


def make_real_config(
    tmp_path: Path,
    *,
    budget: int = 476,
    expected_hashes: dict[str, str] | None = None,
    checkpoint_root: Path | None = None,
    tokenizer_dir: Path | None = None,
) -> tuple[LayaConfig, dict[str, str]]:
    base = load_config(REAL_CONFIG_PATH)
    if expected_hashes is None or checkpoint_root is None or tokenizer_dir is None:
        checkpoint_root, tokenizer_dir, expected_hashes = make_fake_checkpoint(tmp_path)
    model = ModelConfig(
        hub_id=base.model.hub_id,
        hub_revision=PINNED_HUB_REVISION,
        checkpoint_path=str(checkpoint_root),
        tokenizer_path=str(tokenizer_dir),
        weights_sha256=expected_hashes["model.safetensors"],
        tokenizer_sha256=expected_hashes["tokenizer/tokenizer.json"],
        laya_pkg_version="0.6.0",
        expected_sha256=dict(expected_hashes),
        allow_download=False,
        head_max_len=192,
        require_pinned_revision=True,
    )
    history = dataclasses.replace(base.history, state_token_budget=budget)
    config = validate_config(
        dataclasses.replace(
            base,
            model=model,
            device="cpu",
            precision="fp32",
            history=history,
            logging=LoggingConfig(level="INFO", jsonl_path=None, record_text=True),
        )
    )
    return config, expected_hashes
