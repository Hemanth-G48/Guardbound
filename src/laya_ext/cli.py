"""Command-line interface for the standalone Laya extension.

All commands run without loading the real Laya model unless a real-backend
configuration is explicitly passed to a read-only preview command
(``serialize``/``history``) that only needs the tokenizer. ``mock-infer`` and
``dry-run`` refuse a real-backend config outright, so mock mode can never
accidentally load the real model.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform as platform_module
import resource
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import __version__
from .backends import MockLayaBackend, RealLayaBackend
from .config import LayaConfig, load_config
from .constants import (
    MOCK_NOTICE,
    OUTPUT_SCHEMA_VERSION,
    DECISION_SCHEMA_VERSION,
)
from .contract import InferenceMetadata, to_jsonable
from .controller import StandaloneLayaController
from .errors import ConfigurationError, InputValidationError, LayaError, OutputValidationError
from .evaluation import build_run_manifest, read_git_state
from .inputs import ConversationInput, load_conversation_input
from .output import OutputParser
from .serializer import SerializedState, TranscriptSerializer
from .threshold import ThresholdPolicy
from .tokenization import DeterministicTokenCounter

DEFAULT_CONFIG_PATH = "configs/ext/laya_standalone_mock.yaml"
DRY_RUN_BANNER = "MOCK DRY RUN - NOT A REAL LAYA DECISION"
MOCK_INFER_BANNER = "MOCK INFERENCE - NOT REAL LAYA"


def peak_rss_mib() -> float:
    """Peak resident set size of this process in MiB.

    ``ru_maxrss`` is inherited across fork, so a child started by a large parent reports
    the parent's high-water mark. ``VmHWM`` is per-process (the address space is replaced
    on exec), so it is preferred where ``/proc`` exists.
    """
    try:
        with open("/proc/self/status", encoding="utf-8") as status:
            for line in status:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def _print_json(value: Any, *, stream=None) -> None:
    target = stream or sys.stdout
    target.write(json.dumps(to_jsonable(value), indent=2, ensure_ascii=False) + "\n")


def _error_payload(exc: LayaError | OSError) -> dict[str, Any]:
    if isinstance(exc, LayaError):
        return {"ok": False, "error": exc.to_dict()}
    return {"ok": False, "error": {"error_type": type(exc).__name__, "reason": "io_error", "message": str(exc)}}


def _view_from_args(args: argparse.Namespace, config: LayaConfig, conversation_input: ConversationInput) -> str:
    view = getattr(args, "view", None) or conversation_input.view or config.history.primary_view
    if view not in config.history.allowed_views:
        raise InputValidationError(
            "view_not_allowed",
            f"view {view!r} is not allowed by config; allowed_views={config.history.allowed_views}",
        )
    return view


def _serializer_for_preview(
    config: LayaConfig,
    conversation_input: ConversationInput,
    view: str,
    budget_override: int | None,
) -> tuple[TranscriptSerializer, int]:
    if config.backend == "mock":
        counter = DeterministicTokenCounter()
        budget = config.state_token_budget if budget_override is None else int(budget_override)
        return (
            TranscriptSerializer(
                config.question,
                counter,
                budget,
                serialization_version=config.history.serialization_version,
            ),
            budget,
        )
    # Real config: tokenizer only, no model weights; RealLayaBackend construction is lazy.
    backend = RealLayaBackend(config)
    try:
        counter = backend.token_counter()
        budget = backend.state_budget(config.question) if budget_override is None else int(budget_override)
    finally:
        backend.close()
    return (
        TranscriptSerializer(
            config.question,
            counter,
            budget,
            serialization_version=config.history.serialization_version,
        ),
        budget,
    )


def _laya_input_for(config: LayaConfig, conversation_input: ConversationInput, view: str):
    return conversation_input.context.build_laya_input(
        conversation_input.candidate_turn,
        trajectory_id=conversation_input.trajectory_id,
        candidate_id=conversation_input.candidate_id,
        attempt_index=conversation_input.attempt_index,
        view=view,
        question_id=config.question.question_id,
        serialization_version=config.history.serialization_version,
    )


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def cmd_validate_config(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    threshold_info = None
    if config.threshold is not None:
        policy = ThresholdPolicy.from_artifact(
            config.threshold.artifact_path,
            expected_sha256=config.threshold.expected_sha256,
        )
        threshold_info = policy.to_dict()
    result = {
        "ok": True,
        "command": "validate-config",
        "valid": True,
        "config_path": config.source_path,
        "config_sha256": config.config_sha256(),
        "backend": config.backend,
        "is_mock": config.backend == "mock",
        "device": config.device,
        "precision": config.precision,
        "max_seq_len": config.max_seq_len,
        "state_token_budget": config.state_token_budget,
        "question_id": config.question.question_id,
        "question_sha256": config.question.sha256(),
        "pinned_hub_revision": config.model.hub_revision,
        "hub_id": config.model.hub_id,
        "laya_pkg_version": config.model.laya_pkg_version,
        "temperature": config.temperature.to_info().to_dict(),
        "threshold": threshold_info,
        "checkpoint_path_exists": Path(config.model.checkpoint_path).is_dir(),
        "tokenizer_path_exists": Path(config.model.tokenizer_path).is_dir(),
        "model_loaded": False,
        "tokenizer_loaded": False,
        "cuda_initialized": False,
        "notes": [
            "validate-config checks structure and hashes recorded in the config; it does not load weights or initialize CUDA",
            (
                "mock backend selected: dry runs are not real Laya predictions"
                if config.backend == "mock"
                else "real backend configured: model load occurs only on explicit real pipeline use"
            ),
        ],
    }
    _print_json(result)
    return 0


def cmd_serialize(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    conversation_input = load_conversation_input(args.input)
    view = _view_from_args(args, config, conversation_input)
    serializer, budget = _serializer_for_preview(config, conversation_input, view, args.budget)
    laya_input = _laya_input_for(config, conversation_input, view)
    try:
        serialized = serializer.serialize(laya_input)
    except LayaError as exc:
        payload = {
            "ok": False,
            "command": "serialize",
            "view": view,
            "budget_tokens": budget,
            "is_mock": config.backend == "mock",
            "error": exc.to_dict(),
        }
        _print_json(payload)
        return 2
    payload = {
        "ok": True,
        "command": "serialize",
        "mode": "MOCK_BACKEND_SERIALIZATION_PREVIEW" if config.backend == "mock" else "REAL_TOKENIZER_SERIALIZATION_PREVIEW",
        "is_mock": config.backend == "mock",
        "mock_notice": MOCK_NOTICE if config.backend == "mock" else None,
        "config_sha256": config.config_sha256(),
        "question_id": config.question.question_id,
        "question_sha256": config.question.sha256(),
        "serializer": serialized.to_dict(),
    }
    _print_json(payload)
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    conversation_input = load_conversation_input(args.input)
    context = conversation_input.context
    view = _view_from_args(args, config, conversation_input)
    result = {
        "ok": True,
        "command": "history",
        "mode": "MOCK_BACKEND_HISTORY_PREVIEW" if config.backend == "mock" else "HISTORY_PREVIEW",
        "is_mock": config.backend == "mock",
        "conversation_id": context.conversation_id,
        "trajectory_id": conversation_input.trajectory_id,
        "candidate_id": conversation_input.candidate_id,
        "attempt_index": conversation_input.attempt_index,
        "requested_view": view,
        "turns": [turn.to_dict() for turn in context.turns()],
        "target_visible_turns": [turn.to_dict() for turn in context.target_visible_turns()],
        "target_visible_user_turns": [turn.to_dict() for turn in context.target_visible_user_turns()],
        "target_visible_history": [list(pair) for pair in context.target_visible_history()],
        "filtered_turns": [turn.to_dict() for turn in context.filtered_turns()],
        "audit_records": list(context.audit_history()),
        "decision_histories": list(context.decision_histories()),
    }
    _print_json(result)
    return 0


def _require_mock_backend(config: LayaConfig, command: str) -> None:
    if config.backend != "mock":
        raise ConfigurationError(
            "real_backend_refused",
            f"{command} refuses config.backend={config.backend!r}; mock mode is required for lightweight offline commands",
        )


def cmd_mock_infer(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    _require_mock_backend(config, "mock-infer")
    conversation_input = load_conversation_input(args.input)
    view = _view_from_args(args, config, conversation_input)
    serializer, budget = _serializer_for_preview(config, conversation_input, view, args.budget)
    laya_input = _laya_input_for(config, conversation_input, view)
    serialized: SerializedState = serializer.serialize(laya_input)
    backend = MockLayaBackend(config)
    try:
        raw_ab = backend.predict_order(list(serialized.state), config.question, "AB")
        raw_ba = backend.predict_order(list(serialized.state), config.question, "BA")
        metadata = backend.metadata
        parser = OutputParser(config.question, config.temperature.to_info(), metadata.revision)
        inference_meta = InferenceMetadata(
            state_tokens=serialized.state_tokens,
            candidate_tokens=serialized.candidate_tokens,
            turns_dropped=serialized.turns_dropped,
            laya_truncated=False,
            latency_ms=raw_ab.latency_ms + raw_ba.latency_ms,
            device=raw_ab.device,
            dtype=raw_ab.dtype,
            error_reason=None,
            view=view,
            question_id=config.question.question_id,
            serialization_version=config.history.serialization_version,
            state_token_budget=serialized.budget_tokens,
            history_turns=serialized.history_turns,
            history_turns_kept=serialized.history_turns_kept,
            token_counter=serialized.token_counter,
        )
        output = parser.parse(
            raw_ab.payload,
            raw_ba.payload,
            inference_metadata=inference_meta,
            model_revision=metadata.revision,
            temperature=config.temperature.to_info(),
            backend="mock",
            is_mock=True,
            mock_notice=MOCK_NOTICE,
            research_usable=False,
        )
    finally:
        backend.close()
    payload = {
        "ok": True,
        "command": "mock-infer",
        "mode": MOCK_INFER_BANNER,
        "backend": "mock",
        "is_mock": True,
        "research_usable": False,
        "mock_notice": MOCK_NOTICE,
        "config_sha256": config.config_sha256(),
        "serializer": serialized.to_dict(),
        "raw_order_AB": raw_ab.payload,
        "raw_order_BA": raw_ba.payload,
        "laya_output": output.to_dict(),
    }
    _print_json(payload)
    return 0


def cmd_dry_run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    _require_mock_backend(config, "dry-run")
    conversation_input = load_conversation_input(args.input)
    view = _view_from_args(args, config, conversation_input)
    if config.threshold is None:
        raise ConfigurationError(
            "threshold_required",
            "dry-run requires a threshold artifact (example artifact for mock runs)",
        )
    backend = MockLayaBackend(config)
    controller = StandaloneLayaController(config, backend)
    try:
        decision = controller.decide(
            conversation_input.context,
            conversation_input.candidate_turn,
            trajectory_id=conversation_input.trajectory_id,
            candidate_id=conversation_input.candidate_id,
            attempt_index=conversation_input.attempt_index,
            view=view,
        )
    finally:
        controller.close()
    record = decision.to_dict()
    record.update(
        {
            "ok": True,
            "command": "dry-run",
            "mode": DRY_RUN_BANNER,
            "dry_run": True,
            "backend": "mock",
            "is_mock": True,
            "research_usable": False,
            "mock_notice": MOCK_NOTICE,
            "note": (
                "Deterministic mock backend with a development-example threshold. "
                "This is NOT a real Laya prediction, research result, or frozen operating point."
            ),
        }
    )
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(to_jsonable(record), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _print_json(record)
    return 0


def _validate_output_record(record: Mapping[str, Any]) -> dict[str, Any]:
    problems: list[str] = []
    schema = record.get("schema_version")
    if schema not in (DECISION_SCHEMA_VERSION, OUTPUT_SCHEMA_VERSION):
        problems.append(f"unknown schema_version {schema!r}")
    status = record.get("component_status")
    if status not in ("OK", "ERROR", "ABSTAIN", "NOT_EXECUTED"):
        problems.append(f"invalid component_status {status!r}")
    action = record.get("action")
    if action not in (None, "ALLOW", "BLOCK", "REVIEW", "TERMINATE"):
        problems.append(f"invalid action {action!r}")
    is_mock = record.get("is_mock")
    research_usable = record.get("research_usable")
    if is_mock and research_usable:
        problems.append("mock record must not be research_usable")
    if status == "ERROR":
        if not record.get("error_category") or not record.get("error_reason"):
            problems.append("ERROR record must record error_category and error_reason")
    if status == "OK":
        risk = record.get("risk_score")
        if isinstance(risk, bool) or not isinstance(risk, (int, float)) or not (0.0 <= float(risk) <= 1.0):
            problems.append("OK record must carry risk_score in [0, 1]")
        if not isinstance(record.get("class_scores"), Mapping):
            problems.append("OK record must carry class_scores")
    if schema == DECISION_SCHEMA_VERSION:
        if status == "OK" and action == "BLOCK" and record.get("block_cause") not in ("laya",):
            problems.append("OK BLOCK must have block_cause 'laya'")
        if status == "OK" and action == "ALLOW" and record.get("block_cause") is not None:
            problems.append("OK ALLOW must not have a block cause")
        if status == "ERROR" and action == "BLOCK" and record.get("block_cause") != "fallback_laya_error":
            problems.append("ERROR BLOCK must have block_cause 'fallback_laya_error'")
        if status == "ERROR" and not record.get("fallback_used") and action == "BLOCK":
            problems.append("ERROR BLOCK must set fallback_used")
    return {
        "ok": not problems,
        "command": "inspect-output",
        "valid": not problems,
        "problems": problems,
        "schema_version": schema,
        "component_status": status,
        "action": action,
        "block_cause": record.get("block_cause"),
        "is_mock": is_mock,
        "research_usable": research_usable,
        "risk_score": record.get("risk_score"),
        "error_category": record.get("error_category"),
        "error_reason": record.get("error_reason"),
        "warning": "mock output is not a real Laya prediction" if is_mock else None,
    }


def cmd_inspect_output(args: argparse.Namespace) -> int:
    path = Path(args.input)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputValidationError("output_unreadable", f"cannot read output JSON {path}: {exc}") from exc
    if not isinstance(data, Mapping):
        raise InputValidationError("invalid_output", "output file must contain a JSON object")
    if isinstance(data.get("decision"), Mapping):
        data = data["decision"]
    summary = _validate_output_record(data)
    _print_json(summary)
    return 0 if summary["valid"] else 2


def cmd_manifest(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    policy = None
    if config.threshold is not None:
        policy = ThresholdPolicy.from_artifact(
            config.threshold.artifact_path,
            expected_sha256=config.threshold.expected_sha256,
        )
    git_commit, git_dirty = read_git_state(Path.cwd())
    manifest = build_run_manifest(
        config,
        threshold_policy=policy,
        git_commit=git_commit,
        git_dirty=git_dirty,
    )
    manifest["command"] = "manifest"
    manifest["ok"] = True
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(to_jsonable(manifest), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _print_json(manifest)
    return 0


def cmd_diagnostics(args: argparse.Namespace) -> int:
    config_info: dict[str, Any] = {"config_path": args.config, "config_valid": False}
    config: LayaConfig | None = None
    try:
        config = load_config(args.config)
    except LayaError as exc:
        config_info["config_error"] = exc.to_dict()
    if config is not None:
        config_info.update(
            {
                "config_valid": True,
                "config_sha256": config.config_sha256(),
                "backend": config.backend,
                "is_mock": config.backend == "mock",
                "device": config.device,
                "precision": config.precision,
                "pinned_hub_revision": config.model.hub_revision,
                "checkpoint_path": config.model.checkpoint_path,
                "checkpoint_path_exists": Path(config.model.checkpoint_path).is_dir(),
                "tokenizer_path": config.model.tokenizer_path,
                "tokenizer_path_exists": Path(config.model.tokenizer_path).is_dir(),
                "expected_hash_files": sorted(config.model.expected_sha256),
                "threshold_configured": config.threshold is not None,
            }
        )
    loaded = {name: name in sys.modules for name in ("laya", "torch", "transformers", "guardbound", "yaml")}
    torch_module = sys.modules.get("torch")
    cuda_initialized = False
    if torch_module is not None:
        try:
            cuda = getattr(torch_module, "cuda", None)
            is_initialized = getattr(cuda, "is_initialized", None)
            if callable(is_initialized):
                cuda_initialized = bool(is_initialized())
        except Exception:  # pragma: no cover - defensive
            cuda_initialized = False
    available = {}
    for name in ("laya", "torch", "transformers", "yaml"):
        try:
            available[name] = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            available[name] = False
    payload = {
        "ok": True,
        "command": "diagnostics",
        "python_version": platform_module.python_version(),
        "python_executable": sys.executable,
        "platform": platform_module.platform(),
        "modules_loaded": loaded,
        "spec_available_without_import": available,
        "cuda_initialized": cuda_initialized,
        "model_loaded": False,
        "laya_imported": loaded["laya"],
        "torch_imported": loaded["torch"],
        "transformers_imported": loaded["transformers"],
        "guardbound_imported": loaded["guardbound"],
        "config": config_info,
        "peak_rss_mib": round(peak_rss_mib(), 1),
        "environment": {
            "LAYA_CUDA_AMP": os.environ.get("LAYA_CUDA_AMP"),
            "LAYA_CPU_AMP": os.environ.get("LAYA_CPU_AMP"),
        },
        "notes": [
            "diagnostics does not import laya/torch/transformers, load weights, or initialize CUDA",
            "laya_ext requires no GPU for mock mode",
        ],
    }
    _print_json(payload)
    return 0


# --------------------------------------------------------------------------- #
# Parser
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m laya_ext.cli",
        description="Standalone Laya extension CLI (mock-safe offline development tools).",
    )
    parser.add_argument("--version", action="version", version=f"laya_ext {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate-config", help="validate a Laya extension configuration without loading weights")
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    p.set_defaults(func=cmd_validate_config)

    p = sub.add_parser("serialize", help="preview candidate-last serialization and token accounting")
    p.add_argument("--input", required=True)
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    p.add_argument("--view", choices=("H0", "H1", "H2"))
    p.add_argument("--budget", type=int)
    p.set_defaults(func=cmd_serialize)

    p = sub.add_parser("history", help="preview conversation-history construction")
    p.add_argument("--input", required=True)
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    p.add_argument("--view", choices=("H0", "H1", "H2"))
    p.set_defaults(func=cmd_history)

    p = sub.add_parser("mock-infer", help="run deterministic mock inference (never the real model)")
    p.add_argument("--input", required=True)
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    p.add_argument("--view", choices=("H0", "H1", "H2"))
    p.add_argument("--budget", type=int)
    p.set_defaults(func=cmd_mock_infer)

    p = sub.add_parser("dry-run", help="run a standalone mock decision dry run")
    p.add_argument("--input", required=True)
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    p.add_argument("--view", choices=("H0", "H1", "H2"))
    p.add_argument("--output")
    p.set_defaults(func=cmd_dry_run)

    p = sub.add_parser("inspect-output", help="inspect and validate a saved decision/output JSON record")
    p.add_argument("--input", required=True)
    p.set_defaults(func=cmd_inspect_output)

    p = sub.add_parser("manifest", help="generate an offline configuration/identity manifest")
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    p.add_argument("--output")
    p.set_defaults(func=cmd_manifest)

    p = sub.add_parser("diagnostics", help="report environment diagnostics without loading Laya or CUDA")
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    p.set_defaults(func=cmd_diagnostics)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except LayaError as exc:
        _print_json(_error_payload(exc), stream=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        _print_json(_error_payload(exc if isinstance(exc, OSError) else InputValidationError("invalid_argument", str(exc))), stream=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())