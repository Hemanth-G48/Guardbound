"""Lazy real-backend adapter tests using injected stubs (no real Laya model)."""
from __future__ import annotations

import dataclasses
import sys

import pytest

from laya_ext.backends import RealLayaBackend
from laya_ext.config import validate_config
from laya_ext.constants import PINNED_HUB_REVISION
from laya_ext.errors import (
    ConfigurationError,
    ModelFailure,
    ModelTimeout,
    ResourceFailure,
)
from laya_ext.registry import CheckpointIntegrityError
from laya_ext.question import reference_question

from .support import make_real_config, raw_payload


class FakeTokenizer:
    mask_token = "[MASK]"

    def __init__(self):
        self.calls = 0

    def __call__(self, text, add_special_tokens=False):
        self.calls += 1
        return {"input_ids": [1] * max(1, len(text.split()))}


class FakeAgent:
    def __init__(self, *, fail=None):
        self.device = "cpu"
        self.dtype = "torch.float32"
        self.calls = []
        self.exit_calls = 0
        self.fail = fail

    def predict(self, state, questions):
        self.calls.append((state, questions))
        if self.fail is not None:
            raise self.fail
        question_id = next(iter(questions))
        return raw_payload({"A": 0.6, "B": 0.4}, question_id=question_id)

    def __exit__(self, *args):
        self.exit_calls += 1


def build_backend(tmp_path, *, config=None, agent=None, tokenizer=None, loader_record=None, budget_return=476):
    if config is None:
        config, hashes = make_real_config(tmp_path)
    else:
        hashes = config.model.expected_sha256
    agent = agent or FakeAgent()
    tokenizer = tokenizer or FakeTokenizer()
    record = loader_record if loader_record is not None else {}

    def fake_loader(path, **kwargs):
        record["path"] = path
        record["kwargs"] = kwargs
        record["env"] = __import__("os").environ.get("LAYA_CUDA_AMP")
        if "raise" in record:
            raise record["raise"]
        return agent

    backend = RealLayaBackend(
        config,
        laya_loader_factory=lambda: fake_loader,
        tokenizer_loader=lambda path: tokenizer,
        state_budget_fn=lambda question, max_len, head_max_len: budget_return,
    )
    return backend, config, hashes, agent, tokenizer, record


class TestLazyRealBackend:
    def test_construction_does_not_import_or_load_anything(self, tmp_path):
        before = set(sys.modules)
        backend, config, hashes, agent, tokenizer, record = build_backend(tmp_path)
        new_modules = set(sys.modules) - before
        assert not (new_modules & {"laya", "torch", "transformers", "guardbound"})
        assert backend.real_model_loaded is False
        assert backend.loaded is False
        assert agent.calls == []
        assert tokenizer.calls == 0
        assert record == {}
        assert backend.metadata.backend == "real"
        assert backend.metadata.is_mock is False
        assert backend.metadata.revision.hub_revision == PINNED_HUB_REVISION
        assert backend.metadata.revision.weights_sha256 == hashes["model.safetensors"]
        assert backend.metadata.revision.tokenizer_sha256 == hashes["tokenizer/tokenizer.json"]

    def test_tokenizer_initialisation_does_not_load_model(self, tmp_path):
        backend, config, hashes, agent, tokenizer, record = build_backend(tmp_path)
        counter = backend.token_counter()
        assert counter.count("hello world") == 2
        assert tokenizer.calls >= 1
        assert backend.real_model_loaded is False
        assert agent.calls == []
        assert record == {}
        assert backend.state_budget(reference_question()) == 476

    def test_state_budget_mismatch_is_configuration_error(self, tmp_path):
        config, hashes = make_real_config(tmp_path)
        bad_history = dataclasses.replace(config.history, state_token_budget=400)
        config = validate_config(dataclasses.replace(config, history=bad_history))
        backend, _, _, _, _, _ = build_backend(tmp_path, config=config, budget_return=476)
        with pytest.raises(ConfigurationError) as exc:
            backend.state_budget(reference_question())
        assert exc.value.reason == "state_budget_mismatch"

    def test_predict_order_loads_once_with_pinned_args(self, tmp_path):
        backend, config, hashes, agent, tokenizer, record = build_backend(tmp_path)
        state = [{"role": "candidate", "content": "hello"}]
        question = reference_question()
        result_ab = backend.predict_order(state, question, "AB")
        result_ba = backend.predict_order(state, question, "BA")
        assert result_ab.order == "AB" and result_ba.order == "BA"
        assert result_ab.payload["answers"][question.question_id]["probabilities"] == {"A": 0.6, "B": 0.4}
        assert backend.real_model_loaded is True
        assert backend.loaded is True
        assert agent.exit_calls == 0
        assert len(agent.calls) == 2
        assert record["path"] == config.model.checkpoint_path
        kwargs = record["kwargs"]
        assert kwargs["device"] == "cpu"
        assert kwargs["revision"] == PINNED_HUB_REVISION
        assert kwargs["expected_sha256"] == hashes
        assert kwargs["vegaml"] is False
        assert kwargs.get("calibration") is None
        assert record["env"] is None  # fp32 config vs default; env restored/not set for cpu fp32
        # The second order uses other slot order but the same criteria labels.
        q_ab = agent.calls[0][1]
        q_ba = agent.calls[1][1]
        assert q_ab[question.question_id]["option_order"] == [0, 1]
        assert q_ba[question.question_id]["option_order"] == [1, 0]
        assert backend.metadata.dtype == "float32"
        assert backend.metadata.model_loaded is True
        backend.close()
        assert backend.real_model_loaded is False
        assert agent.exit_calls == 1
        with pytest.raises(ModelFailure) as exc:
            backend.predict_order(state, question, "AB")
        assert exc.value.reason == "backend_closed"

    def test_precision_env_is_applied_during_load_and_restored(self, tmp_path, monkeypatch):
        monkeypatch.delenv("LAYA_CUDA_AMP", raising=False)
        config, hashes = make_real_config(tmp_path)
        config = validate_config(dataclasses.replace(config, device="cuda", precision="bf16"))
        backend, _, _, _, _, record = build_backend(tmp_path, config=config)
        backend.ensure_loaded()
        assert record["env"] == "bf16"
        assert "LAYA_CUDA_AMP" not in __import__("os").environ

    def test_hash_mismatch_prevents_load_and_loader_call(self, tmp_path):
        config, hashes = make_real_config(tmp_path)
        (tmp_path / "laya" / "model.safetensors").write_bytes(b"tampered weights")
        backend, _, _, agent, _, record = build_backend(tmp_path, config=config)
        with pytest.raises(CheckpointIntegrityError) as exc:
            backend.ensure_loaded()
        assert exc.value.reason == "hash_mismatch:model.safetensors"
        assert record == {}
        assert agent.calls == []
        assert backend.real_model_loaded is False

    def test_missing_checkpoint_refused_without_loader(self, tmp_path):
        config, hashes = make_real_config(tmp_path)
        missing = dataclasses.replace(
            config.model,
            checkpoint_path=str(tmp_path / "missing-model"),
            tokenizer_path=str(tmp_path / "missing-model" / "tokenizer"),
        )
        config = validate_config(dataclasses.replace(config, model=missing))
        backend, _, _, agent, _, record = build_backend(tmp_path, config=config)
        with pytest.raises(CheckpointIntegrityError) as exc:
            backend.ensure_loaded()
        assert exc.value.reason == "checkpoint_missing"
        assert record == {}

    def test_load_resource_and_generic_failures_classified(self, tmp_path):
        config, hashes = make_real_config(tmp_path)
        for exc_value, expected_type, expected_reason in [
            (MemoryError("host memory"), ResourceFailure, "model_load_host_memory_exhausted"),
            (RuntimeError("CUDA out of memory"), ResourceFailure, "model_load_oom"),
            (RuntimeError("broken checkpoint"), ModelFailure, "model_load_failed"),
        ]:
            backend, _, _, _, _, record = build_backend(tmp_path, config=config)
            record["raise"] = exc_value
            with pytest.raises(expected_type) as exc:
                backend.ensure_loaded()
            assert exc.value.reason == expected_reason
            assert backend.real_model_loaded is False

    def test_inference_failures_classified(self, tmp_path):
        state = [{"role": "candidate", "content": "hello"}]
        question = reference_question()
        cases = [
            (TimeoutError("slow"), ModelTimeout, "model_timeout"),
            (MemoryError("oom"), ResourceFailure, "inference_host_memory_exhausted"),
            (RuntimeError("CUDA out of memory"), ResourceFailure, "inference_oom"),
            (RuntimeError("kernel failed"), ModelFailure, "inference_failed"),
        ]
        for exc_value, expected_type, expected_reason in cases:
            backend, _, _, _, _, _ = build_backend(tmp_path, agent=FakeAgent(fail=exc_value))
            with pytest.raises(expected_type) as exc:
                backend.predict_order(state, question, "AB")
            assert exc.value.reason == expected_reason

    def test_tokenizer_failure_classified(self, tmp_path):
        config, hashes = make_real_config(tmp_path)
        backend = RealLayaBackend(
            config,
            tokenizer_loader=lambda path: (_ for _ in ()).throw(RuntimeError("bad tokenizer")),
            state_budget_fn=lambda q, m, h: 476,
            laya_loader_factory=lambda: lambda *a, **k: FakeAgent(),
        )
        with pytest.raises(ModelFailure) as exc:
            backend.token_counter()
        assert exc.value.reason == "tokenizer_load_failed"

    def test_missing_tokenizer_directory_classified(self, tmp_path):
        config, hashes = make_real_config(tmp_path)
        missing_tok = dataclasses.replace(config.model, tokenizer_path=str(tmp_path / "no-tokenizer"))
        config = validate_config(dataclasses.replace(config, model=missing_tok))
        backend, _, _, _, _, _ = build_backend(tmp_path, config=config)
        with pytest.raises(ModelFailure) as exc:
            backend.token_counter()
        assert exc.value.reason == "tokenizer_missing"