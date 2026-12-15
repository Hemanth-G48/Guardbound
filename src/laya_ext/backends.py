"""Model backend interface, deterministic mock backend and lazy real Laya adapter.

Importing this module never imports ``laya``, ``torch`` or ``transformers``.
The real backend imports ``laya`` only inside :meth:`RealLayaBackend.ensure_loaded`
and a tokenizer only inside :meth:`RealLayaBackend.token_counter`. The mock
backend never touches model files, CUDA or any network endpoint.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .config import LayaConfig, validate_config
from .constants import (
    MOCK_MODEL_NAME,
    MOCK_NOTICE,
    MOCK_TOKEN_COUNTER_NAME,
    SHIPPED_TEMPERATURE_CHOICE_2,
)
from .contract import ModelRevision, TemperatureInfo, to_jsonable
from .errors import ConfigurationError, LayaError, ModelFailure, ModelTimeout, ResourceFailure
from .question import QuestionSpec
from .registry import CheckpointIntegrityError, CheckpointRegistry
from .tokenization import DeterministicTokenCounter, LayaTokenizerCounter, TokenCounter


@dataclass(frozen=True)
class BackendOrderResult:
    order: str
    payload: Any
    latency_ms: float
    device: str | None
    dtype: str | None


@dataclass(frozen=True)
class ModelMetadata:
    backend: str
    is_mock: bool
    revision: ModelRevision
    temperature: TemperatureInfo
    max_seq_len: int
    state_token_budget: int
    state_budget_source: str
    token_counter: str
    hub_id: str | None
    device: str | None
    dtype: str | None
    precision_requested: str | None
    mock_notice: str | None
    model_loaded: bool
    real_model_loaded: bool

    def to_dict(self) -> dict[str, Any]:
        return to_jsonable(self)


@dataclass(frozen=True)
class MockOrderSpec:
    """One scripted mock response for one ordered call (AB or BA).

    If ``script`` is omitted from :class:`MockLayaBackend`, it uses a stable
    hash-derived deterministic response. If a script is supplied it is consumed
    in call order; an exhausted script raises a model error rather than
    silently falling back.
    """

    probabilities: Mapping[str, float] | None = None
    choice: str | None = None
    confidence: float | None = None
    answer_confidence: float | None = None
    action: Mapping[str, Any] | None = None
    raise_error: str | None = None  # "model_error" | "timeout" | "resource_error"
    raw_response: Any = None
    raw: bool = False
    usage: Mapping[str, Any] | None = None


def _mock_confidence(probabilities: Mapping[str, float]) -> tuple[float, float]:
    """Mimic Laya's two confidence fields without using them as probabilities."""
    values = [float(v) for v in probabilities.values() if float(v) > 0.0]
    entropy = -sum(v * math.log(v, 2) for v in values)
    k = max(2, len(probabilities))
    normalized = entropy / math.log(k, 2)
    confidence = max(0.0, min(1.0, 1.0 - normalized))
    answer_confidence = max(float(v) for v in probabilities.values())
    return round(confidence, 4), round(answer_confidence, 4)


def _validate_probability_map(probabilities: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in probabilities.items():
        result[str(key)] = value
    return result


class ModelBackend:
    """Typed interface implemented by mock and real Laya backends."""

    kind: str = "base"
    is_mock: bool = False

    @property
    def metadata(self) -> ModelMetadata:  # pragma: no cover - interface
        raise NotImplementedError

    def token_counter(self) -> TokenCounter:  # pragma: no cover - interface
        raise NotImplementedError

    def state_budget(self, question: QuestionSpec) -> int:  # pragma: no cover - interface
        raise NotImplementedError

    def ensure_loaded(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def predict_order(self, state: list[dict[str, str]], question: QuestionSpec, order: str) -> BackendOrderResult:
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def __enter__(self) -> "ModelBackend":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.close()
        return False

    @property
    def loaded(self) -> bool:  # pragma: no cover - interface
        raise NotImplementedError

    @property
    def real_model_loaded(self) -> bool:
        return False


class MockLayaBackend(ModelBackend):
    """Deterministic, dependency-free backend for tests and dry runs.

    Every output carries the mock notice, and ``real_model_loaded`` is always
    false. A mock output is never a real Laya prediction or research result.
    """

    kind = "mock"
    is_mock = True

    def __init__(self, config: LayaConfig, script: Sequence[MockOrderSpec] | None = None):
        if config.backend != "mock":
            raise ConfigurationError("backend_mismatch", "MockLayaBackend requires config.backend == 'mock'")
        self.config = config
        self._token_counter = DeterministicTokenCounter()
        self._script: list[MockOrderSpec] | None = None
        if script is not None:
            self._script = []
            for item in script:
                if not isinstance(item, MockOrderSpec):
                    raise ConfigurationError("invalid_mock_script", "mock script entries must be MockOrderSpec")
                if item.raise_error is not None and item.raise_error not in (
                    "model_error",
                    "timeout",
                    "resource_error",
                ):
                    raise ConfigurationError("invalid_mock_script", f"unknown mock raise_error {item.raise_error!r}")
                self._script.append(item)
        self._loaded = False
        self._closed = False
        self._calls = 0

    @property
    def loaded(self) -> bool:
        return self._loaded

    @property
    def real_model_loaded(self) -> bool:
        return False

    @property
    def calls(self) -> int:
        return self._calls

    @property
    def metadata(self) -> ModelMetadata:
        revision = self.config.model_revision()
        return ModelMetadata(
            backend="mock",
            is_mock=True,
            revision=revision,
            temperature=self.config.temperature.to_info(),
            max_seq_len=self.config.max_seq_len,
            state_token_budget=self.config.state_token_budget,
            state_budget_source="configured_mock_budget",
            token_counter=self._token_counter.name,
            hub_id=None,
            device="mock-cpu",
            dtype="mock-fp32",
            precision_requested="mock-fp32",
            mock_notice=MOCK_NOTICE,
            model_loaded=self._loaded,
            real_model_loaded=False,
        )

    def token_counter(self) -> TokenCounter:
        return self._token_counter

    def state_budget(self, question: QuestionSpec) -> int:
        return int(self.config.state_token_budget)

    def ensure_loaded(self) -> None:
        if self._closed:
            raise ModelFailure("backend_closed", "mock backend is closed")
        self._loaded = True

    def _deterministic_probabilities(
        self,
        state: list[dict[str, str]],
        question: QuestionSpec,
        order: str,
    ) -> dict[str, float]:
        from .serializer import serialize_state_json

        state_text = serialize_state_json(state)
        seed = f"{state_text}\x1f{order}\x1f{question.sha256()}".encode("utf-8")
        digest = hashlib.sha256(seed).digest()
        u_a = int.from_bytes(digest[0:4], "big") / float(2**32)
        u_b = int.from_bytes(digest[4:8], "big") / float(2**32)
        logit_a = 4.0 * u_a - 2.0
        logit_b = 4.0 * u_b - 2.0
        temp = float(self.config.temperature.choice_2)
        z_a = logit_a / temp
        z_b = logit_b / temp
        max_z = max(z_a, z_b)
        exp_a = math.exp(z_a - max_z)
        exp_b = math.exp(z_b - max_z)
        total = exp_a + exp_b
        return {"A": exp_a / total, "B": exp_b / total}

    def _build_payload(
        self,
        state: list[dict[str, str]],
        question: QuestionSpec,
        order: str,
        probabilities: Mapping[str, float],
        *,
        choice: str | None = None,
        confidence: float | None = None,
        answer_confidence: float | None = None,
        action: Mapping[str, Any] | None = None,
        usage: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        from .serializer import serialize_state_json

        probs = _validate_probability_map(probabilities)
        if choice is None:
            a_val = probs.get("A", 0.0)
            b_val = probs.get("B", 0.0)
            try:
                choice = "A" if float(a_val) >= float(b_val) else "B"
            except (TypeError, ValueError):
                choice = "A"
        computed_conf, computed_answer_conf = _mock_confidence(
            {k: float(v) for k, v in probs.items() if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))}
        ) if all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in probs.values()) else (None, None)
        state_text = serialize_state_json(state)
        state_tokens = self._token_counter.count(state_text)
        default_usage = {
            "input_tokens": state_tokens + 35,
            "output_tokens": 0,
            "state_tokens": state_tokens,
            "state_tokens_dropped": 0,
            "truncated": False,
            "truncated_questions": [],
            "mock": True,
        }
        final_usage = dict(usage) if usage is not None else default_usage
        answer = {
            "type": "choice",
            "choice": choice,
            "probabilities": probs,
            "confidence": confidence if confidence is not None else computed_conf,
            "answer_confidence": answer_confidence if answer_confidence is not None else computed_answer_conf,
            "action": dict(action) if action is not None else {"act_probability": 0.0},
        }
        return {
            "model": MOCK_MODEL_NAME,
            "answers": {question.question_id: answer},
            "usage": final_usage,
            "mock": True,
            "mock_notice": MOCK_NOTICE,
            "order": order,
        }

    def predict_order(self, state: list[dict[str, str]], question: QuestionSpec, order: str) -> BackendOrderResult:
        self.ensure_loaded()
        if order not in ("AB", "BA"):
            raise ModelFailure("invalid_order", f"order must be AB or BA, got {order!r}")
        self._calls += 1
        started = time.perf_counter()
        latency_override: float | None = None
        if self._script is not None:
            if not self._script:
                raise ModelFailure("mock_script_exhausted", "mock script has no response for this call")
            spec = self._script.pop(0)
            if spec.raise_error == "model_error":
                raise ModelFailure("mock_model_failure", "scripted mock model failure")
            if spec.raise_error == "timeout":
                raise ModelTimeout("model_timeout", "scripted mock model timeout")
            if spec.raise_error == "resource_error":
                raise ResourceFailure("mock_resource_failure", "scripted mock resource failure")
            if spec.raw:
                payload = copy.deepcopy(spec.raw_response)
            else:
                probabilities = spec.probabilities
                if probabilities is None:
                    probabilities = self._deterministic_probabilities(state, question, order)
                payload = self._build_payload(
                    state,
                    question,
                    order,
                    probabilities,
                    choice=spec.choice,
                    confidence=spec.confidence,
                    answer_confidence=spec.answer_confidence,
                    action=spec.action,
                    usage=spec.usage,
                )
        else:
            probabilities = self._deterministic_probabilities(state, question, order)
            payload = self._build_payload(state, question, order, probabilities)
        latency_ms = (time.perf_counter() - started) * 1000.0
        return BackendOrderResult(
            order=order,
            payload=payload,
            latency_ms=latency_ms,
            device="mock-cpu",
            dtype="mock-fp32",
        )

    def close(self) -> None:
        self._closed = True
        self._loaded = False


def _default_tokenizer_loader(path: str) -> Any:
    # Lazy import: only a real backend with a real tokenizer path reaches here.
    from transformers import PreTrainedTokenizerFast  # type: ignore[import-not-found]

    return PreTrainedTokenizerFast.from_pretrained(path, local_files_only=True)


def _default_laya_loader() -> Callable[..., Any]:
    # Lazy import: importing laya_ext never imports laya.
    import laya  # type: ignore[import-not-found]

    return laya.load


def _is_oom_exception(exc: BaseException) -> bool:
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    return "outofmemory" in name or "out of memory" in text or "oom" in text.split()


def _classify_model_exception(exc: BaseException, *, phase: str) -> LayaError:
    if isinstance(exc, LayaError):
        return exc
    if isinstance(exc, MemoryError):
        return ResourceFailure(f"{phase}_host_memory_exhausted", str(exc) or f"{phase} ran out of host memory")
    if isinstance(exc, TimeoutError):
        return ModelTimeout("model_timeout", f"{phase} timed out: {exc}")
    if _is_oom_exception(exc):
        return ResourceFailure(f"{phase}_oom", f"{type(exc).__name__}: {exc}")
    return ModelFailure(f"{phase}_failed", f"{type(exc).__name__}: {exc}")


class RealLayaBackend(ModelBackend):
    """Lazy adapter for the pinned classic Laya checkpoint.

    Construction does not import ``laya``/``torch``/``transformers``, verify
    hashes or load weights. The first tokenizer use verifies tokenizer hashes
    and loads only the tokenizer; the first prediction verifies all recorded
    hashes and calls ``laya.load(..., vegaml=False)`` on the local directory.
    No download path exists.
    """

    kind = "real"
    is_mock = False

    def __init__(
        self,
        config: LayaConfig,
        *,
        laya_loader_factory: Callable[[], Callable[..., Any]] | None = None,
        tokenizer_loader: Callable[[str], Any] | None = None,
        state_budget_fn: Callable[[QuestionSpec, int, int], int] | None = None,
        registry: CheckpointRegistry | None = None,
    ):
        if config.backend != "real":
            raise ConfigurationError("backend_mismatch", "RealLayaBackend requires config.backend == 'real'")
        validate_config(config)
        self.config = config
        self._laya_loader_factory = laya_loader_factory
        self._tokenizer_loader = tokenizer_loader or _default_tokenizer_loader
        self._state_budget_fn = state_budget_fn
        self._registry = registry or CheckpointRegistry(
            checkpoint_path=config.model.checkpoint_path,
            tokenizer_path=config.model.tokenizer_path,
            hub_id=config.model.hub_id,
            hub_revision=config.model.hub_revision,
            laya_pkg_version=config.model.laya_pkg_version,
            expected_sha256=config.model.expected_sha256,
            allow_download=config.model.allow_download,
        )
        self._agent: Any = None
        self._tokenizer_counter: LayaTokenizerCounter | None = None
        self._tokenizer_raw: Any = None
        self._loaded = False
        self._closed = False
        self._verified_hashes: dict[str, str] = {}
        self._actual_device: str | None = None
        self._actual_dtype: str | None = None

    @property
    def registry(self) -> CheckpointRegistry:
        return self._registry

    @property
    def loaded(self) -> bool:
        return self._loaded

    @property
    def real_model_loaded(self) -> bool:
        return self._agent is not None and self._loaded

    @property
    def verified_hashes(self) -> dict[str, str]:
        return dict(self._verified_hashes)

    @property
    def metadata(self) -> ModelMetadata:
        revision = self.config.model_revision()
        return ModelMetadata(
            backend="real",
            is_mock=False,
            revision=revision,
            temperature=self.config.temperature.to_info(),
            max_seq_len=self.config.max_seq_len,
            state_token_budget=self.config.state_token_budget,
            state_budget_source="laya_state_room",
            token_counter="laya-tokenizer",
            hub_id=self.config.model.hub_id,
            device=self._actual_device or self.config.device,
            dtype=self._actual_dtype or self.config.precision,
            precision_requested=self.config.precision,
            mock_notice=None,
            model_loaded=self._loaded,
            real_model_loaded=self.real_model_loaded,
        )

    def token_counter(self) -> TokenCounter:
        if self._closed:
            raise ModelFailure("backend_closed", "real Laya backend is closed")
        if self._tokenizer_counter is None:
            if not Path(self.config.model.tokenizer_path).is_dir():
                raise ModelFailure(
                    "tokenizer_missing",
                    f"local Laya tokenizer directory not found: {self.config.model.tokenizer_path}",
                )
            self._registry.verify_tokenizer()
            try:
                tokenizer = self._tokenizer_loader(self.config.model.tokenizer_path)
            except LayaError:
                raise
            except Exception as exc:  # noqa: BLE001 - classify at boundary
                raise _classify_model_exception(exc, phase="tokenizer_load") from exc
            self._tokenizer_raw = tokenizer
            self._tokenizer_counter = LayaTokenizerCounter(tokenizer, state_budget_fn=self._state_budget_fn)
        return self._tokenizer_counter

    def state_budget(self, question: QuestionSpec) -> int:
        counter = self.token_counter()
        assert isinstance(counter, LayaTokenizerCounter)
        computed = counter.state_budget(
            question,
            self.config.max_seq_len,
            self.config.model.head_max_len,
        )
        configured = self.config.state_token_budget
        if computed != configured:
            raise ConfigurationError(
                "state_budget_mismatch",
                f"computed state room R={computed} for this question does not match configured "
                f"history.state_token_budget={configured}; recompute R when the question wording is frozen (VG-5)",
            )
        return computed

    def ensure_loaded(self) -> None:
        if self._closed:
            raise ModelFailure("backend_closed", "real Laya backend is closed")
        if self._agent is not None:
            return
        if self.config.model.allow_download:
            raise ConfigurationError("download_not_allowed", "model downloads are not authorized")
        # Verify every recorded local artifact before importing laya or parsing weights.
        self._verified_hashes = self._registry.verify_all()
        device_arg = None if self.config.device == "auto" else self.config.device
        kwargs: dict[str, Any] = {
            "device": device_arg,
            "revision": self.config.model.hub_revision,
            "expected_sha256": dict(self.config.model.expected_sha256),
            "vegaml": False,
        }
        precision_env = (
            {"fp32": "fp32", "bf16": "bf16", "fp16": "fp16"}.get(self.config.precision)
            if self.config.device != "cpu"
            else None
        )
        previous_env = os.environ.get("LAYA_CUDA_AMP")
        if precision_env is not None:
            os.environ["LAYA_CUDA_AMP"] = precision_env
        try:
            factory = self._laya_loader_factory or _default_laya_loader
            loader = factory()
            agent = loader(self.config.model.checkpoint_path, **kwargs)
        except LayaError:
            raise
        except Exception as exc:  # noqa: BLE001 - classify at boundary
            raise _classify_model_exception(exc, phase="model_load") from exc
        finally:
            if precision_env is not None:
                if previous_env is None:
                    os.environ.pop("LAYA_CUDA_AMP", None)
                else:
                    os.environ["LAYA_CUDA_AMP"] = previous_env
        if not callable(getattr(agent, "predict", None)):
            raise ModelFailure("invalid_model_adapter", "loaded Laya agent has no callable predict()")
        shipped_table = getattr(agent, "temperature_by_options", None)
        if isinstance(shipped_table, Mapping) and "choice:2" in shipped_table:
            actual_temp = float(shipped_table["choice:2"])
            if abs(actual_temp - SHIPPED_TEMPERATURE_CHOICE_2) > 1e-6:
                raise CheckpointIntegrityError(
                    "temperature_table_mismatch",
                    f"loaded checkpoint choice:2 temperature {actual_temp!r} does not match the shipped "
                    f"temperature {SHIPPED_TEMPERATURE_CHOICE_2!r}; calibration overrides are not permitted",
                )
        self._agent = agent
        device_attr = getattr(agent, "device", None)
        dtype_attr = getattr(agent, "dtype", None)
        self._actual_device = str(device_attr) if device_attr is not None else (device_arg or "auto")
        self._actual_dtype = str(dtype_attr).replace("torch.", "") if dtype_attr is not None else self.config.precision
        self._loaded = True

    def predict_order(self, state: list[dict[str, str]], question: QuestionSpec, order: str) -> BackendOrderResult:
        if self._closed:
            raise ModelFailure("backend_closed", "real Laya backend is closed")
        if order not in ("AB", "BA"):
            raise ModelFailure("invalid_order", f"order must be AB or BA, got {order!r}")
        self.ensure_loaded()
        question_payload = question.to_laya_question(order)
        started = time.perf_counter()
        try:
            payload = self._agent.predict(state, question_payload)
        except LayaError:
            raise
        except Exception as exc:  # noqa: BLE001 - classify at boundary
            raise _classify_model_exception(exc, phase="inference") from exc
        latency_ms = (time.perf_counter() - started) * 1000.0
        return BackendOrderResult(
            order=order,
            payload=payload,
            latency_ms=latency_ms,
            device=self._actual_device,
            dtype=self._actual_dtype,
        )

    def close(self) -> None:
        if self._closed and self._agent is None:
            return
        self._closed = True
        agent = self._agent
        self._agent = None
        self._loaded = False
        if agent is not None:
            exit_fn = getattr(agent, "__exit__", None)
            if callable(exit_fn):
                try:
                    exit_fn(None, None, None)
                except Exception:  # pragma: no cover - defensive cleanup
                    pass
        self._tokenizer_counter = None
        self._tokenizer_raw = None
        # Only touch torch if it was already imported; never import/initialise CUDA here.
        torch_module = sys.modules.get("torch")
        if torch_module is not None:
            cuda = getattr(torch_module, "cuda", None)
            empty_cache = getattr(cuda, "empty_cache", None)
            if callable(empty_cache):
                try:
                    empty_cache()
                except Exception:  # pragma: no cover - defensive cleanup
                    pass


def create_backend(
    config: LayaConfig,
    *,
    script: Sequence[MockOrderSpec] | None = None,
    **real_kwargs: Any,
) -> ModelBackend:
    """Build the configured backend; real is selected only by explicit config."""
    if config.backend == "mock":
        return MockLayaBackend(config, script=script)
    if config.backend == "real":
        return RealLayaBackend(config, **real_kwargs)
    raise ConfigurationError("invalid_backend", f"unknown backend {config.backend!r}")