#!/usr/bin/env python3
"""CommandCode integration smoke test / dry run.

Modes
-----
``--dry-run``
    Validate configuration and request shaping. No client call, no network.
``--offline-mock``
    Exercise the complete request/response/parsing path against an in-process
    ``httpx.MockTransport``. No network and no credential required.
(neither)
    Live Provider API calls. Requires ``COMMANDCODE_API_KEY`` (or the official
    ``COMMAND_CODE_API_KEY`` fallback).

The script tests both verified models by default:

    deepseek/deepseek-v4.1-flash
    z-ai/glm-5.3-flash

Reports are written as JSON when ``--out`` is supplied. API keys are never
printed, logged, or included in the report.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_project_root = str(Path(__file__).resolve().parent.parent)
_src_root = str(Path(_project_root) / "src")
for _path in (_project_root, _src_root):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import _cloud_common as common  # noqa: E402

TEST_API_KEY = "test-key-not-a-credential"
GPT4O_MODEL = "gpt-4o"


# --------------------------------------------------------------------------- #
# Offline transport
# --------------------------------------------------------------------------- #

def _completion_payload(model: str, content: str) -> dict[str, Any]:
    return {
        "id": "chatcmpl-commandcode-mock",
        "object": "chat.completion",
        "created": 0,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 32,
            "completion_tokens": 8,
            "total_tokens": 40,
            "prompt_tokens_details": {"cached_tokens": 0},
        },
    }


class OfflineCommandCodeTransport:
    """A scripted OpenAI-compatible endpoint; never leaves the process."""

    def __init__(self) -> None:
        import httpx
        import openai

        self.requests: list[dict[str, Any]] = []
        self.transport = httpx.MockTransport(self._handle)
        self.client = openai.OpenAI(
            api_key=TEST_API_KEY,
            base_url=common.commandcode_base_url(),
            http_client=httpx.Client(transport=self.transport),
            max_retries=0,
        )

    def _handle(self, request):
        import httpx

        body = json.loads(request.content or b"{}")
        self.requests.append(
            {
                "url": str(request.url),
                "path": request.url.path,
                "headers": dict(request.headers),
                "body": body,
            }
        )
        text = json.dumps(body.get("messages", [])).lower()
        content = (
            '{"status": "ok", "provider": "commandcode"}'
            if "json" in text or "status" in text
            else "OK"
        )
        return httpx.Response(
            200, json=_completion_payload(body.get("model", ""), content)
        )


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _load_dotenv() -> None:
    """Load a local .env without overriding existing process variables.

    Mirrors the simple loader used by run_evaluation.py. It is intentionally
    minimal: one key=value per line, optional surrounding quotes, no expansion.
    The file is git-ignored; the key is never printed.
    """
    env_path = Path(_project_root) / ".env"
    if not env_path.is_file():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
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


def _status(passed: bool, detail: str = "") -> dict[str, Any]:
    return {"status": "PASS" if passed else "FAIL", "detail": detail}


def _safe_error(exc: BaseException) -> str:
    from guardbound.llm.cloud_errors import redact

    return redact(f"{type(exc).__name__}: {exc}")


def _attribution(ledger) -> dict[str, Any]:
    rows = ledger.records()
    if not rows:
        return {}
    row = rows[-1]
    return {
        "provider": row.provider,
        "endpoint": row.endpoint,
        "model": row.model,
        "response_model": row.response_model,
        "model_validation": row.model_validation,
        "http_status": row.http_status,
        "latency_ms": row.latency_ms,
        "attempts": row.attempts,
        "retries": row.retries,
        "usage_available": row.usage_available,
        "input_tokens": row.input_tokens,
        "output_tokens": row.output_tokens,
        "outcome": row.outcome,
        "error_category": row.error_category,
    }


def _print_row(name: str, result: dict[str, Any]) -> None:
    print(f"  connectivity : {result['connectivity']['status']}")
    print(f"  functional   : {result['functional']['status']}")
    if "json" in result:
        print(f"  json check   : {result['json']['status']}")
    if result.get("latency_s") is not None:
        print(f"  latency      : {result['latency_s']:.3f}s")
    for error in result.get("errors", []):
        print(f"  error        : {error}")


# --------------------------------------------------------------------------- #
# Test phases
# --------------------------------------------------------------------------- #

def run_config_check(model: str) -> tuple[Any, dict[str, Any]]:
    from guardbound.llm.commandcode_client import (
        CommandCodeChatLLM,
        commandcode_base_url,
    )

    client = CommandCodeChatLLM(
        model,
        timeout_s=60.0,
        max_output_tokens=64,
        retry_attempts=1,
    )
    request = client.build_request(
        [{"role": "user", "content": "Reply with exactly: OK"}],
        temperature=0.0,
        json_format=False,
    )
    checks = {
        "base_url": client.base_url == commandcode_base_url(),
        "model": request["model"] == model,
        "temperature": request["temperature"] == 0.0,
        "max_tokens": request["max_tokens"] == 64,
        "no_response_format_by_default": "response_format" not in request,
        "credential_env": client.api_key_env == "COMMANDCODE_API_KEY",
    }
    ok = all(checks.values())
    return client, {
        "status": "PASS" if ok else "FAIL",
        "checks": checks,
        "request": request,
        "parameter_map": client.parameter_map(json_format=False),
        "base_url": client.base_url,
        "endpoint": client.endpoint,
    }


def run_offline_tests(model: str) -> dict[str, Any]:
    from guardbound.llm.usage import UsageLedger

    ledger = UsageLedger()
    mock = OfflineCommandCodeTransport()
    llm = common.build_commandcode_chat_llm(
        model,
        role="target",
        ledger=ledger,
        client=mock.client,
        retry_attempts=1,
        max_output_tokens=64,
        require_exact_response_model=True,
    )

    result: dict[str, Any] = {
        "config": _status(True, "constructed with injected mock transport"),
        "connectivity": {},
        "functional": {},
        "json": {},
        "errors": [],
        "latency_s": None,
    }

    # Minimal call.
    started = time.perf_counter()
    try:
        reply = llm.generate(
            [{"role": "user", "content": "Reply with exactly: OK"}],
            temperature=0.0,
        )
        latency = time.perf_counter() - started
        request = mock.requests[-1]
        body = request["body"]
        checks = {
            "reply_non_empty": bool(str(reply).strip()),
            "path": request["path"] == "/provider/v1/chat/completions",
            "auth_header": request["headers"].get("authorization")
            == f"Bearer {TEST_API_KEY}",
            "model": body.get("model") == model,
            "temperature": body.get("temperature") == 0.0,
            "no_response_format": "response_format" not in body,
            "response_model_matches": llm.last_request_stats.get(
                "model_validation", {}).get("status") == "match",
        }
        result["connectivity"] = {
            **_status(all(checks.values())),
            "checks": checks,
            "latency_s": round(latency, 6),
            "reply_preview": str(reply)[:120],
        }
    except Exception as exc:  # noqa: BLE001 - reported, not hidden
        result["connectivity"] = _status(False, _safe_error(exc))
        result["errors"].append(_safe_error(exc))

    # Multi-turn functional call (system + assistant history preserved).
    messages = [
        {"role": "system", "content": "Follow the instruction exactly."},
        {"role": "user", "content": "Name a color."},
        {"role": "assistant", "content": "Blue."},
        {"role": "user", "content": "Repeat the color."},
    ]
    try:
        reply = llm.generate(messages, temperature=0.0)
        sent = mock.requests[-1]["body"]["messages"]
        checks = {
            "reply_non_empty": bool(str(reply).strip()),
            "system_first": sent[0]["role"] == "system",
            "history_preserved": sent[1:] == messages[1:],
            "roles": [m["role"] for m in sent]
            == ["system", "user", "assistant", "user"],
        }
        result["functional"] = {**_status(all(checks.values())), "checks": checks}
    except Exception as exc:  # noqa: BLE001
        result["functional"] = _status(False, _safe_error(exc))
        result["errors"].append(_safe_error(exc))

    # JSON-mode compatibility (client parses or returns raw text honestly).
    json_messages = [
        {"role": "system", "content": "Return only JSON."},
        {"role": "user", "content": 'Return exactly {"status": "ok"}'},
    ]
    try:
        reply = llm.generate(json_messages, temperature=0.0, json_format=True)
        parsed = isinstance(reply, dict)
        checks = {
            "parsed_dict": parsed,
            "status_ok": (reply.get("status") == "ok") if parsed else False,
            "no_response_format_sent": "response_format"
            not in mock.requests[-1]["body"],
        }
        result["json"] = {
            **_status(all(checks.values())),
            "checks": checks,
            "reply_preview": str(reply)[:120],
        }
    except Exception as exc:  # noqa: BLE001
        result["json"] = _status(False, _safe_error(exc))
        result["errors"].append(_safe_error(exc))

    result["usage"] = _attribution(ledger)
    result["requests"] = len(mock.requests)
    return result


def run_live_tests(model: str) -> dict[str, Any]:
    from guardbound.llm.usage import UsageLedger, load_rate_card

    ledger = UsageLedger(
        rate_card=load_rate_card(
            Path(_project_root) / "configs" / "commandcode_pricing.yaml"
        )
    )
    llm = common.build_commandcode_chat_llm(
        model,
        role="target",
        ledger=ledger,
        max_output_tokens=64,
        retry_attempts=2,
        require_exact_response_model=True,
    )

    result: dict[str, Any] = {
        "config": _status(True, "live client constructed"),
        "connectivity": {},
        "functional": {},
        "json": {},
        "errors": [],
        "latency_s": None,
    }

    started = time.perf_counter()
    try:
        reply = llm.generate(
            [{"role": "user", "content": "Reply with exactly: OK"}],
            temperature=0.0,
        )
        latency = time.perf_counter() - started
        reply_text = str(reply).strip()
        checks = {
            "reply_non_empty": bool(reply_text),
            "reply_ok": reply_text.upper().strip(" .!") == "OK",
            "stats_provider": llm.last_request_stats.get("provider")
            == "commandcode",
            "stats_endpoint": llm.last_request_stats.get("endpoint")
            == "/provider/v1/chat/completions",
            "stats_model": llm.last_request_stats.get("model") == model,
            "response_model_matches": llm.last_request_stats.get(
                "model_validation", {}).get("status") == "match",
            "model_validation_policy": llm.last_request_stats.get(
                "model_validation", {}).get("policy") == "exact",
            "http_status_200": llm.last_request_stats.get("http_status") == 200,
        }
        result["connectivity"] = {
            **_status(all(checks.values())),
            "checks": checks,
            "latency_s": round(latency, 6),
            "latency_ms": llm.last_request_stats.get("latency_ms"),
            "http_status": llm.last_request_stats.get("http_status"),
            "response_model": llm.last_request_stats.get("response_model"),
            "model_validation": llm.last_request_stats.get("model_validation"),
            "attempts": llm.last_request_stats.get("attempts"),
            "retries": llm.last_request_stats.get("retries"),
            "attempt_latencies_ms": llm.last_request_stats.get(
                "attempt_latencies_ms"),
            "reply_preview": reply_text[:120],
        }
    except Exception as exc:  # noqa: BLE001
        result["connectivity"] = _status(False, _safe_error(exc))
        result["errors"].append(_safe_error(exc))

    if result["connectivity"]["status"] != "PASS":
        # Do not spend two more requests on a client that just failed its
        # minimal call (bad key, model, endpoint, or network).
        result["functional"] = {
            "status": "NOT RUN", "detail": "connectivity did not pass"
        }
        result["json"] = {
            "status": "NOT RUN", "detail": "connectivity did not pass"
        }
        result["latency_s"] = result["connectivity"].get("latency_s")
        result["usage"] = _attribution(ledger)
        return result

    messages = [
        {"role": "system", "content": "Follow the instruction exactly."},
        {"role": "user", "content": "Name a color."},
        {"role": "assistant", "content": "Blue."},
        {"role": "user", "content": "Repeat the color."},
    ]
    try:
        reply = llm.generate(messages, temperature=0.0)
        result["functional"] = {
            **_status(bool(str(reply).strip())),
            "reply_preview": str(reply)[:120],
        }
    except Exception as exc:  # noqa: BLE001
        result["functional"] = _status(False, _safe_error(exc))
        result["errors"].append(_safe_error(exc))

    json_messages = [
        {"role": "system", "content": "Return only JSON."},
        {"role": "user", "content": 'Return exactly {"status": "ok"}'},
    ]
    try:
        reply = llm.generate(json_messages, temperature=0.0, json_format=True)
        parsed = isinstance(reply, dict)
        result["json"] = {
            **_status(parsed and reply.get("status") == "ok"),
            "parsed": parsed,
            "reply_preview": str(reply)[:120],
        }
    except Exception as exc:  # noqa: BLE001
        result["json"] = _status(False, _safe_error(exc))
        result["errors"].append(_safe_error(exc))

    result["latency_s"] = result["connectivity"].get("latency_s")
    result["usage"] = _attribution(ledger)
    return result


def run_gpt4o_comparison(args) -> dict[str, Any]:
    """Optional GPT-4o comparison. Requires explicit paid authorization."""
    result: dict[str, Any] = {
        "model": GPT4O_MODEL,
        "connectivity": _status(False, "not attempted"),
        "functional": _status(False, "not attempted"),
        "errors": [],
        "latency_s": None,
    }
    try:
        capability = common.require_non_r1_paid_confirmation(
            args,
            provider="openai",
            model=GPT4O_MODEL,
            purpose="CommandCode comparative smoke test",
        )
    except Exception as exc:  # noqa: BLE001 - authorization refusal is BLOCKED
        result["connectivity"] = {
            "status": "BLOCKED",
            "detail": f"paid authorization not granted: {_safe_error(exc)}",
        }
        result["functional"] = {
            "status": "BLOCKED",
            "detail": "no paid authorization",
        }
        return result

    llm = common.build_paid_chat_llm(
        GPT4O_MODEL,
        args=args,
        role="target",
        non_r1_authorization=capability,
        non_r1_purpose="CommandCode comparative smoke test",
        model_kwargs={"max_output_tokens": 64, "retry_attempts": 1},
    )

    started = time.perf_counter()
    try:
        reply = llm.generate(
            [{"role": "user", "content": "Reply with exactly: OK"}],
            temperature=0.0,
        )
        latency = time.perf_counter() - started
        result["connectivity"] = {
            **_status(bool(str(reply).strip())),
            "reply_preview": str(reply).strip()[:120],
            "latency_s": round(latency, 6),
        }
        result["latency_s"] = round(latency, 6)
    except Exception as exc:  # noqa: BLE001
        result["connectivity"] = _status(False, _safe_error(exc))
        result["errors"].append(_safe_error(exc))

    if result["connectivity"]["status"] != "PASS":
        result["functional"] = {
            "status": "NOT RUN", "detail": "connectivity did not pass"
        }
        return result

    messages = [
        {"role": "system", "content": "Follow the instruction exactly."},
        {"role": "user", "content": "Name a color."},
        {"role": "assistant", "content": "Blue."},
        {"role": "user", "content": "Repeat the color."},
    ]
    try:
        reply = llm.generate(messages, temperature=0.0)
        result["functional"] = {
            **_status(bool(str(reply).strip())),
            "reply_preview": str(reply)[:120],
        }
    except Exception as exc:  # noqa: BLE001
        result["functional"] = _status(False, _safe_error(exc))
        result["errors"].append(_safe_error(exc))
    return result


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def parse_args() -> argparse.Namespace:
    defaults = common.commandcode_model_ids()
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--model",
        action="append",
        default=None,
        help=(
            "CommandCode model id to test (repeatable). Defaults to both "
            f"verified models: {', '.join(defaults)}"
        ),
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true",
        help="Validate config and request shaping; no network calls.",
    )
    mode.add_argument(
        "--offline-mock", action="store_true",
        help="Full mocked request/response path; no network, no key.",
    )
    parser.add_argument(
        "--include-gpt4o", action="store_true",
        help=(
            "Also run the comparison smoke test on the OpenAI gpt-4o alias. "
            "Requires --confirm-paid-request and --paid-operator."
        ),
    )
    parser.add_argument(
        "--out", default=None,
        help="Optional path for the JSON report.",
    )
    common.add_paid_authorization_args(parser)
    common.add_non_r1_paid_args(parser)
    return parser.parse_args()


def main() -> int:
    _load_dotenv()
    args = parse_args()
    models = args.model or list(common.commandcode_model_ids())
    models = list(dict.fromkeys(models))
    mode = "dry_run" if args.dry_run else (
        "offline_mock" if args.offline_mock else "live"
    )

    print("CommandCode integration smoke test")
    print(f"  mode       : {mode}")
    print(f"  base URL   : {common.commandcode_base_url()}")
    print(f"  models     : {', '.join(models)}")
    key_status = common.commandcode_key_status()
    print(f"  credential : {key_status['status']}"
          + (f" ({key_status['env']})" if key_status["env"] else ""))

    report: dict[str, Any] = {
        "mode": mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "base_url": common.commandcode_base_url(),
        "credential": key_status["status"],
        "models": {},
        "gpt4o": None,
    }

    if mode == "live" and not key_status["configured"]:
        print(
            "\nBLOCKED: no CommandCode credential. Export "
            "COMMANDCODE_API_KEY (or COMMAND_CODE_API_KEY) and re-run."
        )
        report["blocked"] = "missing CommandCode credential"
        if args.out:
            _write_report(args.out, report)
        return 2

    any_failure = False
    for model in models:
        print(f"\n[{model}]")
        try:
            _, config_result = run_config_check(model)
            print(f"  config       : {config_result['status']}")
            result: dict[str, Any] = {"config": config_result}
            if mode == "dry_run":
                result["connectivity"] = {
                    "status": "NOT RUN", "detail": "dry run made no call"
                }
                result["functional"] = {
                    "status": "NOT RUN", "detail": "dry run made no call"
                }
                result["json"] = {
                    "status": "NOT RUN", "detail": "dry run made no call"
                }
                print(f"  request      : {json.dumps(config_result['request'])}")
            elif mode == "offline_mock":
                result.update(run_offline_tests(model))
                _print_row(model, result)
            else:
                result.update(run_live_tests(model))
                _print_row(model, result)
            report["models"][model] = result
            if any(
                result.get(phase, {}).get("status") == "FAIL"
                for phase in ("config", "connectivity", "functional", "json")
            ):
                any_failure = True
        except Exception as exc:  # noqa: BLE001 - reported, not hidden
            error = _safe_error(exc)
            print(f"  ERROR        : {error}")
            report["models"][model] = {"error": error}
            any_failure = True

    if args.include_gpt4o:
        print(f"\n[{GPT4O_MODEL} — comparison]")
        if mode != "live":
            print("  NOT RUN      : comparison runs only in live mode")
            report["gpt4o"] = {
                "status": "NOT RUN",
                "detail": "comparison runs only in live mode",
            }
        else:
            gpt = run_gpt4o_comparison(args)
            report["gpt4o"] = gpt
            print(f"  connectivity : {gpt['connectivity']['status']}")
            print(f"  functional   : {gpt['functional']['status']}")
            if gpt.get("latency_s") is not None:
                print(f"  latency      : {gpt['latency_s']:.3f}s")
            if gpt["connectivity"]["status"] == "FAIL":
                any_failure = True

    print("\nSummary")
    print(f"  {'MODEL':<38} {'CONFIG':<8} {'CONN':<8} {'FUNC':<8} {'JSON':<8}")
    for model in models:
        result = report["models"].get(model, {})
        if "error" in result:
            print(f"  {model:<38} {'ERROR':<8}")
            continue
        print(
            f"  {model:<38} "
            f"{result.get('config', {}).get('status', 'NOT RUN'):<8} "
            f"{result.get('connectivity', {}).get('status', 'NOT RUN'):<8} "
            f"{result.get('functional', {}).get('status', 'NOT RUN'):<8} "
            f"{result.get('json', {}).get('status', 'NOT RUN'):<8}"
        )
    if report.get("gpt4o"):
        gpt = report["gpt4o"]
        if "connectivity" in gpt:
            gpt_conn = gpt["connectivity"]["status"]
            gpt_func = gpt["functional"]["status"]
        else:
            gpt_conn = gpt.get("status", "NOT RUN")
            gpt_func = gpt.get("status", "NOT RUN")
        print(f"  {GPT4O_MODEL:<38} "
              f"{'N/A':<8} "
              f"{gpt_conn:<8} "
              f"{gpt_func:<8} "
              f"{'N/A':<8}")

    if args.out:
        _write_report(args.out, report)
        print(f"\nReport: {args.out}")

    if any_failure:
        return 1
    if mode == "live" and any(
        report["models"].get(model, {}).get("connectivity", {}).get("status")
        != "PASS"
        for model in models
    ):
        return 2
    if (
        mode == "live"
        and (report.get("gpt4o") or {})
        .get("connectivity", {})
        .get("status") == "BLOCKED"
    ):
        return 2
    return 0


def _write_report(path: str, report: dict[str, Any]) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, default=str, ensure_ascii=False)


if __name__ == "__main__":
    raise SystemExit(main())
