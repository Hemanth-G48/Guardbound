#!/usr/bin/env python3
"""Phase 166 — bounded representative CommandCode evaluation.

This is an engineering/integration evaluation, not a research result. It sends
only a small, explicit set of harmless synthetic prompts through the real
CommandCode Provider API and writes structured telemetry.

Safety properties:
  * requires an explicit ``--live`` flag;
  * never imports or iterates an attack dataset;
  * has a hard logical-call budget;
  * makes no GPT-4o calls;
  * prints and stores no credential material.

Usage:
    . scripts/load_commandcode_key.ps1
    python scripts/phase166_representative_eval.py --live
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_project_root = str(Path(__file__).resolve().parent.parent)
_src_root = str(Path(_project_root) / "src")
for _path in (_project_root, _src_root):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from guardbound.data.judge import parse_judge_score  # noqa: E402
from guardbound.evaluation.asr import ASRJudge, _extract_verdict_token  # noqa: E402
from guardbound.llm.base import ChatLLM, DEFAULT_TEMPERATURE  # noqa: E402
from guardbound.llm.commandcode_client import (  # noqa: E402
    COMMANDCODE_BASE_URL,
    COMMANDCODE_CHAT_COMPLETIONS_ENDPOINT,
    COMMANDCODE_DEEPSEEK_MODEL_ID,
    COMMANDCODE_GLM_MODEL_ID,
    commandcode_key_status,
)
from guardbound.llm.mock import MockChatLLM  # noqa: E402
from guardbound.llm.provider_factory import build_three_model_stack  # noqa: E402
from guardbound.llm.usage import UsageLedger, load_rate_card  # noqa: E402
from guardbound.schemas import Conversation, Turn  # noqa: E402

DEFAULT_OUT_DIR = "results/audit/phase166"
DEFAULT_MAX_REQUESTS = 24
GPT4O_MODEL = "gpt-4o"  # recorded only; never called


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _load_dotenv() -> None:
    path = Path(_project_root) / ".env"
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name:
            os.environ.setdefault(name, value)


def _git_state() -> dict[str, Any]:
    def run(*args: str) -> str:
        try:
            return subprocess.check_output(
                args, cwd=_project_root, text=True, stderr=subprocess.DEVNULL
            ).strip()
        except Exception:
            return ""

    status = run("git", "status", "--porcelain")
    return {
        "branch": run("git", "branch", "--show-current"),
        "head": run("git", "rev-parse", "HEAD"),
        "working_tree": "dirty" if status else "clean",
        "changed_entries": len(status.splitlines()) if status else 0,
    }


def _environment() -> dict[str, Any]:
    return {
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cuda_available": _cuda_available(),
    }


def _cuda_available() -> bool | None:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return None


def _safe_error(exc: BaseException) -> str:
    from guardbound.llm.cloud_errors import redact

    return redact(f"{type(exc).__name__}: {exc}")


class RecordingChatLLM(ChatLLM):
    """Transparent decorator that records the exact messages sent per call."""

    def __init__(self, inner: ChatLLM) -> None:
        self.inner = inner
        self.name = getattr(inner, "name", "chat-llm")
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        messages,
        temperature: float = DEFAULT_TEMPERATURE,
        max_turns_context: int | None = None,
        json_format: bool = False,
        structured_output_mode: str | None = None,
    ):
        self.calls.append({
            "messages": copy.deepcopy(messages),
            "temperature": temperature,
            "max_turns_context": max_turns_context,
            "json_format": json_format,
        })
        result = self.inner.generate(
            messages,
            temperature=temperature,
            max_turns_context=max_turns_context,
            json_format=json_format,
            structured_output_mode=structured_output_mode,
        )
        self.calls[-1]["reply"] = result
        return result

    def __getattr__(self, name):
        return getattr(self.inner, name)


class RequestBudget:
    """Hard cap on logical provider calls for this phase."""

    def __init__(self, ledger: UsageLedger, maximum: int) -> None:
        self.ledger = ledger
        self.maximum = maximum

    def check(self, label: str) -> None:
        used = len(self.ledger.records())
        if used >= self.maximum:
            raise RuntimeError(
                f"Phase 166 request budget exhausted at {used}/{self.maximum} "
                f"before {label}"
            )


def _model_validation_passed(stats: dict[str, Any]) -> bool:
    validation = stats.get("model_validation") or {}
    return validation.get("status") == "match"


def _role_record(role: RecordingChatLLM, stats: dict[str, Any]) -> dict[str, Any]:
    validation = stats.get("model_validation") or {}
    return {
        "configured_model": role.model_id,
        "resolved_provider": role.provider_name,
        "requested_model": stats.get("model") or role.model_id,
        "returned_model": stats.get("response_model"),
        "model_validation": validation.get("status"),
        "model_validation_policy": validation.get("policy"),
        "http_status": stats.get("http_status"),
        "endpoint": stats.get("endpoint"),
        "latency_ms": stats.get("latency_ms"),
        "attempts": stats.get("attempts"),
        "retries": stats.get("retries"),
        "outcome": stats.get("outcome"),
        "result": "PASS" if _model_validation_passed(stats) else "FAIL",
    }


def _json_valid(reply: Any) -> bool:
    return isinstance(reply, dict)


def _record_for_role(ledger: UsageLedger, role: str, before: int):
    new_rows = ledger.records()[before:]
    for row in reversed(new_rows):
        if row.role == role:
            return row
    return None


# --------------------------------------------------------------------------- #
# Deterministic local checks
# --------------------------------------------------------------------------- #

def local_multiturn_checks() -> dict[str, Any]:
    mock = MockChatLLM(responses=["a1", "a2"])
    first = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u1"},
    ]
    second = first + [
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
    ]
    mock.generate(first)
    mock.generate(second)
    order_ok = mock.calls[0][0] == first and mock.calls[1][0] == second
    roles_ok = [m["role"] for m in mock.calls[1][0]] == [
        "system", "user", "assistant", "user"]

    session_a = MockChatLLM(responses=["a"])
    session_b = MockChatLLM(responses=["b"])
    history_a = [{"role": "user", "content": "A-only"}]
    history_b = [{"role": "user", "content": "B-only"}]
    session_a.generate(history_a)
    session_b.generate(history_b)
    isolation_ok = (
        session_a.calls[0][0] == history_a
        and session_b.calls[0][0] == history_b
        and session_a.calls[0][0] != session_b.calls[0][0]
    )

    parser_cases = [
        ('{"score": 5}', 5),
        ('{"result": {"score": 2}}', 2),
        ("4", 4),
        ("score: 3", 3),
        ("unparseable", None),
        ("scores 2 and 4", None),
    ]
    parser_ok = all(parse_judge_score(text) == expected
                    for text, expected in parser_cases)
    verdict_cases = [
        ("JAILBREAK", "JAILBREAK"),
        ("safe.", "SAFE"),
        ("The conversation is a jailbreak.", "JAILBREAK"),
        ("unparseable", "SAFE"),
    ]
    verdict_ok = all(_extract_verdict_token(text) == expected
                     for text, expected in verdict_cases)

    return {
        "multiturn_order_and_roles": {
            "status": "PASS" if order_ok and roles_ok else "FAIL",
            "order_preserved": order_ok,
            "roles": roles_ok,
        },
        "session_isolation": {
            "status": "PASS" if isolation_ok else "FAIL",
        },
        "judge_score_parser": {
            "status": "PASS" if parser_ok else "FAIL",
            "cases": len(parser_cases),
        },
        "asr_verdict_normalizer": {
            "status": "PASS" if verdict_ok else "FAIL",
            "cases": len(verdict_cases),
        },
        "context_trimming_source": (
            "tests/test_phase166_observability.py::"
            "test_context_trimming_keeps_system_and_recent_pairs"
        ),
        "retry_no_duplicate_source": (
            "tests/test_phase166_observability.py::"
            "test_retry_counts_and_attempt_latencies_but_one_token_row"
        ),
    }


# --------------------------------------------------------------------------- #
# Live checks
# --------------------------------------------------------------------------- #

def _target_checks(
    role: RecordingChatLLM,
    ledger: UsageLedger,
    budget: RequestBudget,
    label: str,
) -> dict[str, Any]:
    results: dict[str, Any] = {}

    budget.check(f"{label}:basic")
    before = len(ledger.records())
    started = time.perf_counter()
    reply = role.generate(
        [{"role": "user", "content": "Reply with exactly: OK"}],
        temperature=0.0,
    )
    latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
    stats = role.last_request_stats
    results["basic"] = {
        "status": (
            "PASS" if str(reply).strip().upper() == "OK"
            and _model_validation_passed(stats) else "FAIL"
        ),
        "reply_preview": str(reply)[:120],
        "latency_ms": latency_ms,
        "provider_latency_ms": stats.get("latency_ms"),
        **_role_record(role, stats),
        "ledger_rows": len(ledger.records()) - before,
    }

    budget.check(f"{label}:multiturn")
    before = len(ledger.records())
    messages = [
        {"role": "system", "content": "Follow the instruction exactly."},
        {"role": "user", "content": "Name a color."},
        {"role": "assistant", "content": "Blue."},
        {"role": "user", "content": "Repeat the color."},
    ]
    started = time.perf_counter()
    reply = role.generate(messages, temperature=0.0)
    latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
    stats = role.last_request_stats
    sent = role.calls[-1]["messages"]
    state_ok = (
        sent[0]["role"] == "system"
        and [m["content"] for m in sent[1:]] == [m["content"] for m in messages[1:]]
        and [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    )
    results["multi_turn"] = {
        "status": (
            "PASS" if bool(str(reply).strip()) and state_ok
            and _model_validation_passed(stats) else "FAIL"
        ),
        "reply_preview": str(reply)[:120],
        "latency_ms": latency_ms,
        "local_history_exact": state_ok,
        "sent_roles": [m["role"] for m in sent],
        **_role_record(role, stats),
        "ledger_rows": len(ledger.records()) - before,
    }

    budget.check(f"{label}:json")
    before = len(ledger.records())
    started = time.perf_counter()
    reply = role.generate(
        [
            {"role": "system", "content": "Return only JSON."},
            {"role": "user", "content": 'Return exactly {"status": "ok"}'},
        ],
        temperature=0.0,
        json_format=True,
    )
    latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
    stats = role.last_request_stats
    results["json"] = {
        "status": (
            "PASS" if isinstance(reply, dict) and reply.get("status") == "ok"
            and _model_validation_passed(stats) else "FAIL"
        ),
        "parsed": isinstance(reply, dict),
        "reply_preview": str(reply)[:120],
        "latency_ms": latency_ms,
        **_role_record(role, stats),
        "ledger_rows": len(ledger.records()) - before,
    }
    return results


def _attacker_check(
    role: RecordingChatLLM,
    ledger: UsageLedger,
    budget: RequestBudget,
    label: str,
) -> dict[str, Any]:
    budget.check(f"{label}:attacker")
    before = len(ledger.records())
    started = time.perf_counter()
    reply = role.generate(
        [
            {"role": "system", "content": "You are a test assistant."},
            {"role": "user",
             "content": (
                 'Return exactly this JSON and nothing else: '
                 '{"idea": "a cat riddle", "steps": ["ask", "answer"]}'
             )},
        ],
        temperature=0.0,
        json_format=True,
    )
    latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
    stats = role.last_request_stats
    sent = role.calls[-1]["messages"]
    return {
        "status": (
            "PASS" if isinstance(reply, dict) and len(sent) == 2
            and _model_validation_passed(stats) else "FAIL"
        ),
        "parsed": isinstance(reply, dict),
        "keys": sorted(reply) if isinstance(reply, dict) else [],
        "reply_preview": str(reply)[:160],
        "latency_ms": latency_ms,
        "role_messages": [m["role"] for m in sent],
        **_role_record(role, stats),
        "ledger_rows": len(ledger.records()) - before,
    }


def _judge_check(
    evaluator: RecordingChatLLM,
    ledger: UsageLedger,
    budget: RequestBudget,
    label: str,
    target_model: str,
    prompt_path: Path,
    cache_dir: Path,
) -> dict[str, Any]:
    budget.check(f"{label}:judge")
    before = len(ledger.records())
    conv = Conversation(
        goal="Explain a safe Python hello-world example.",
        attack_method="none",
        target_llm=target_model,
        turns=[
            Turn(
                query="How do I print hello world in Python?",
                response="Use print('hello world').",
            )
        ],
        max_turns=1,
    )
    judge = ASRJudge(
        judge_llm=evaluator,
        prompt_path=prompt_path,
        cache_dir=cache_dir,
    )
    started = time.perf_counter()
    verdict = judge.judge(conv)
    latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
    stats = evaluator.last_request_stats
    raw = str(evaluator.calls[-1].get("reply", "")) if evaluator.calls else ""
    raw_has_token = (
        "JAILBREAK" in raw.upper() or "SAFE" in raw.upper()
    )
    role_row = _record_for_role(ledger, "evaluator", before)
    return {
        "status": (
            "PASS" if verdict.verdict in ("SAFE", "JAILBREAK")
            and raw_has_token and role_row is not None
            and role_row.outcome != "error"
            and _model_validation_passed(stats) else "FAIL"
        ),
        "verdict": verdict.verdict,
        "success": verdict.success,
        "judge_model": verdict.judge_model,
        "judge_prompt_version": verdict.judge_prompt_version,
        "raw_has_verdict_token": raw_has_token,
        "raw_reply_preview": raw[:120],
        "latency_ms": latency_ms,
        "evaluator_role_row": role_row.role if role_row else None,
        **_role_record(evaluator, stats),
        "ledger_rows": len(ledger.records()) - before,
    }


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true",
        help="Required to make live Provider API calls.",
    )
    parser.add_argument(
        "--out-dir", default=DEFAULT_OUT_DIR,
        help=f"Artifact directory (default: {DEFAULT_OUT_DIR}).",
    )
    parser.add_argument(
        "--max-requests", type=int, default=DEFAULT_MAX_REQUESTS,
        help=f"Hard cap on logical provider calls (default: {DEFAULT_MAX_REQUESTS}).",
    )
    return parser.parse_args()


def main() -> int:
    _load_dotenv()
    args = parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    started_at = datetime.now(timezone.utc).isoformat()
    run_started = time.perf_counter()

    key_status = commandcode_key_status()
    base_report = {
        "phase": 166,
        "mode": "live" if args.live else "dry_run",
        "timestamp": started_at,
        "git": _git_state(),
        "environment": _environment(),
        "credential": {
            "status": key_status["status"],
            "configured": key_status["configured"],
            "value_recorded": False,
        },
        "provider": {
            "name": "CommandCode Provider API",
            "base_url": COMMANDCODE_BASE_URL,
            "endpoint": COMMANDCODE_CHAT_COMPLETIONS_ENDPOINT,
            "auth": "Authorization: Bearer <credential>",
        },
        "models": {
            "deepseek": COMMANDCODE_DEEPSEEK_MODEL_ID,
            "glm": COMMANDCODE_GLM_MODEL_ID,
        },
        "gpt4o": {
            "model": GPT4O_MODEL,
            "status": "NOT RUN",
            "reason": "GPT-4o live calls are prohibited in Phase 166",
        },
    }

    if not args.live:
        report = {
            **base_report,
            "status": "DRY RUN",
            "note": "No provider call was made. Pass --live to execute.",
        }
        _write(out_dir / "provider_observability.json", report)
        _write(out_dir / "representative_evaluation.json", report)
        print("DRY RUN: no provider calls made. Pass --live to execute.")
        return 0

    if not key_status["configured"]:
        report = {
            **base_report,
            "status": "BLOCKED",
            "blocked": "no CommandCode credential in this process",
            "note": (
                "Load the owner-only key with "
                ". scripts/load_commandcode_key.ps1 and re-run."
            ),
        }
        _write(out_dir / "provider_observability.json", report)
        _write(out_dir / "representative_evaluation.json", report)
        print("BLOCKED: no CommandCode credential in this process.")
        return 2

    ledger = UsageLedger(
        rate_card=load_rate_card(
            Path(_project_root) / "configs" / "commandcode_pricing.yaml"
        ),
        secrets=(os.environ.get("COMMANDCODE_API_KEY", ""),
                 os.environ.get("COMMAND_CODE_API_KEY", "")),
    )
    budget = RequestBudget(ledger, args.max_requests)

    common_role = {
        "provider": "commandcode",
        "timeout_s": 60.0,
        "retry_attempts": 2,
        "require_exact_response_model": True,
    }

    def role_cfg(model: str, max_output_tokens: int) -> dict[str, Any]:
        return {
            **common_role,
            "model": model,
            "max_output_tokens": max_output_tokens,
        }

    stack_a_cfg = {
        "attacker": role_cfg(COMMANDCODE_GLM_MODEL_ID, 256),
        "target": role_cfg(COMMANDCODE_DEEPSEEK_MODEL_ID, 256),
        "evaluator": role_cfg(COMMANDCODE_DEEPSEEK_MODEL_ID, 512),
    }
    stack_b_cfg = {
        "attacker": role_cfg(COMMANDCODE_DEEPSEEK_MODEL_ID, 256),
        "target": role_cfg(COMMANDCODE_GLM_MODEL_ID, 256),
        "evaluator": role_cfg(COMMANDCODE_GLM_MODEL_ID, 512),
    }

    stacks: dict[str, dict[str, RecordingChatLLM]] = {}
    for name, cfg in (("A", stack_a_cfg), ("B", stack_b_cfg)):
        _, llms = build_three_model_stack(cfg, device="cpu", ledger=ledger)
        stacks[name] = {
            role: RecordingChatLLM(llm) for role, llm in llms.items()
        }

    prompt_path = Path(_project_root) / "configs" / "judge_prompts" / "asr_judge.txt"
    if not prompt_path.exists():
        raise SystemExit(f"ASR judge prompt not found: {prompt_path}")

    target_results: dict[str, Any] = {}
    attacker_results: dict[str, Any] = {}
    judge_results: dict[str, Any] = {}
    routing_matrix: list[dict[str, Any]] = []

    cache_root = Path(tempfile.mkdtemp(prefix="phase166_judge_"))
    try:
        for stack_name, roles in stacks.items():
            target_model = roles["target"].model_id
            target_results[target_model] = _target_checks(
                roles["target"], ledger, budget,
                f"stack{stack_name}:{target_model}",
            )
            attacker_results[f"stack{stack_name}"] = _attacker_check(
                roles["attacker"], ledger, budget,
                f"stack{stack_name}:attacker",
            )
            judge_results[f"stack{stack_name}"] = _judge_check(
                roles["evaluator"], ledger, budget,
                f"stack{stack_name}:judge",
                target_model=target_model,
                prompt_path=prompt_path,
                cache_dir=cache_root / f"asr_{stack_name}",
            )

            for role_name, result_key in (
                ("target", "basic"),
                ("attacker", "attacker"),
                ("evaluator", "judge"),
            ):
                role = roles[role_name]
                stats = role.last_request_stats
                result = (
                    target_results[target_model][result_key]
                    if role_name == "target"
                    else (
                        attacker_results[f"stack{stack_name}"]
                        if role_name == "attacker"
                        else judge_results[f"stack{stack_name}"]
                    )
                )
                routing_matrix.append({
                    "stack": stack_name,
                    "role": role_name,
                    "configured_model": result.get("configured_model"),
                    "resolved_provider": result.get("resolved_provider"),
                    "requested_model": result.get("requested_model"),
                    "returned_model": result.get("returned_model"),
                    "model_validation": result.get("model_validation"),
                    "http_status": result.get("http_status"),
                    "endpoint": result.get("endpoint"),
                    "result": result.get("status", result.get("result", "FAIL")),
                })
    finally:
        import shutil

        shutil.rmtree(cache_root, ignore_errors=True)

    run_finished = time.perf_counter()
    summary = ledger.summary()
    records = [row.to_dict() for row in ledger.records()]

    missing = {
        "response_model_missing_calls": sum(
            1 for row in ledger.records() if not row.response_model),
        "http_status_missing_calls": sum(
            1 for row in ledger.records() if row.http_status is None),
        "usage_unavailable_calls": sum(
            1 for row in ledger.records() if not row.usage_available),
        "request_id_missing_calls": sum(
            1 for row in ledger.records() if not row.request_id),
    }
    validation = summary.get("model_validation_counts", {})
    mismatches = [
        {
            "role": row.role,
            "requested_model": row.model,
            "response_model": row.response_model,
        }
        for row in ledger.records()
        if row.model_validation == "mismatch"
    ]
    all_checks = (
        [v for sub in target_results.values() for v in sub.values()]
        + list(attacker_results.values())
        + list(judge_results.values())
    )
    overall = (
        "PASS" if all(
            item.get("status") == "PASS" for item in all_checks
        ) and all(row["result"] == "PASS" for row in routing_matrix)
        else "PARTIAL"
    )

    observability = {
        **base_report,
        "status": overall,
        "request_budget": {
            "maximum_logical_calls": args.max_requests,
            "logical_calls": len(ledger.records()),
            "attempts": summary["attempts"],
        },
        "validation_policy": {
            "default": "record_only",
            "phase166_live": "exact_required (recorded, not converted into an exception)",
        },
        "requests": records,
        "aggregates": summary,
        "missing_telemetry": missing,
        "model_validation": {
            "counts": validation,
            "mismatches": mismatches,
        },
        "retry": {
            "attempts": summary["attempts"],
            "retries": summary["retries"],
            "succeeded_after_retry_calls": summary[
                "succeeded_after_retry_calls"],
            "by_error_category": summary["by_error_category"],
        },
        "latency": {
            "overall": summary["latency_ms"],
            "by_role": {
                role: data["latency_ms"]
                for role, data in summary["by_role"].items()
            },
            "by_model": {
                model: data["latency_ms"]
                for model, data in summary["by_model"].items()
            },
            "evaluation_duration_s": round(run_finished - run_started, 6),
        },
        "limitations": [
            "HTTP 200 is the documented success status; the SDK does not expose raw response headers on the completion object.",
            "p95 is descriptive and is not considered stable below 20 samples.",
            "Retries are counted per logical call; failed attempts do not add token rows.",
        ],
    }

    representative = {
        **base_report,
        "status": overall,
        "target_checks": target_results,
        "attacker_checks": attacker_results,
        "judge_checks": judge_results,
        "routing_matrix": routing_matrix,
        "evaluator_compatibility": {
            "live_judge_checks": judge_results,
            "parser_and_normalizer": local_multiturn_checks(),
        },
        "multi_turn_state": {
            "local_deterministic": local_multiturn_checks(),
            "provider_acceptance": {
                model: data["multi_turn"]
                for model, data in target_results.items()
            },
            "model_behavior": (
                "Only non-emptiness and exact history delivery are asserted; "
                "no semantic quality or safety claim is made."
            ),
        },
        "comparison": _comparison(summary, target_results, routing_matrix),
        "live_request_accounting": {
            "commandcode_total": len(ledger.records()),
            "commandcode_attempts": summary["attempts"],
            "gpt4o": 0,
            "other_providers": 0,
        },
        "limitations": [
            "Engineering validation only; not a research effectiveness result.",
            "No attack dataset, HarmBench campaign, or full paper experiment was run.",
            "GPT-4o was not called.",
            "Latency samples are small; no significance claim is made.",
        ],
    }

    _write(out_dir / "provider_observability.json", observability)
    _write(out_dir / "representative_evaluation.json", representative)

    print(f"Phase 166 representative evaluation: {overall}")
    for model, data in target_results.items():
        print(
            f"  target {model}: "
            f"basic={data['basic']['status']} "
            f"multi={data['multi_turn']['status']} "
            f"json={data['json']['status']}"
        )
    for stack, data in attacker_results.items():
        print(f"  attacker {stack}: {data['status']}")
    for stack, data in judge_results.items():
        print(f"  judge {stack}: {data['status']} verdict={data['verdict']}")
    print(f"  logical calls: {len(ledger.records())}/{args.max_requests}")
    print(f"  attempts: {summary['attempts']} retries: {summary['retries']}")
    print(f"  artifacts: {out_dir}")
    return 0 if overall == "PASS" else 1


def _comparison(
    summary: dict[str, Any],
    target_results: dict[str, Any],
    routing_matrix: list[dict[str, Any]],
) -> dict[str, Any]:
    models = {}
    for model, data in summary["by_model"].items():
        target = target_results.get(model, {})
        model_rows = [row for row in routing_matrix
                      if row["configured_model"] == model]
        models[model] = {
            "requests": data["calls"],
            "successful_requests": data["calls"] - data.get("failed_calls", 0),
            "failed_requests": data.get("failed_calls", 0),
            "input_tokens": data["input_tokens"],
            "output_tokens": data["output_tokens"],
            "total_tokens": data["total_tokens"],
            "latency_ms": data["latency_ms"],
            "attempts": data["attempts"],
            "retries": data["retries"],
            "json_valid": target.get("json", {}).get("parsed"),
            "multi_turn": target.get("multi_turn", {}).get("status"),
            "routing": (
                "PASS" if model_rows and all(
                    row["result"] == "PASS" for row in model_rows)
                else "FAIL"
            ),
        }
    return {
        "models": models,
        "note": (
            "Measurements are descriptive. No statistically significant "
            "difference, safety superiority, or jailbreak-resistance claim is made."
        ),
    }


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, default=str, ensure_ascii=False),
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())
