"""Phase 166 — provider observability and evaluator integration tests.

All tests are offline. They exercise the real shared client over a fake HTTP
transport, plus deterministic evaluator parsers and conversation-state checks.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from guardbound.data.judge import parse_judge_score
from guardbound.evaluation.asr import _extract_verdict_token
from guardbound.llm.commandcode_client import CommandCodeChatLLM
from guardbound.llm.mock import MockChatLLM
from guardbound.llm.usage import UsageLedger, latency_stats_ms
from tests.test_commandcode_provider import (
    TEST_MODEL,
    FakeCommandCodeBackend,
    completion,
    error_response,
    make_llm,
)


@pytest.fixture()
def backend() -> FakeCommandCodeBackend:
    return FakeCommandCodeBackend()


# --------------------------------------------------------------------------- #
# Actual returned model
# --------------------------------------------------------------------------- #

def test_response_model_and_http_status_are_recorded(backend):
    backend.push(completion("ok", model=TEST_MODEL))
    llm = make_llm(backend)
    llm.generate([{"role": "user", "content": "hi"}])
    stats = llm.last_request_stats
    assert stats["response_model"] == TEST_MODEL
    assert stats["model_validation"]["status"] == "match"
    assert stats["model_validation"]["requested_model"] == TEST_MODEL
    assert stats["model_validation"]["response_model"] == TEST_MODEL
    assert stats["model_validation"]["policy"] == "record_only"
    assert stats["model_validation"]["passed"] is True
    assert stats["http_status"] == 200
    assert stats["latency_ms"] is not None and stats["latency_ms"] >= 0
    assert datetime.fromisoformat(stats["started_at"]).tzinfo is not None
    assert datetime.fromisoformat(stats["finished_at"]).tzinfo is not None


def test_missing_response_model_is_recorded_as_missing(backend):
    class _Completions:
        def create(self, **kwargs):
            choice = SimpleNamespace(
                message=SimpleNamespace(content="ok", refusal=None),
                finish_reason="stop",
            )
            usage = SimpleNamespace(
                prompt_tokens=3, completion_tokens=2, total_tokens=5,
                prompt_tokens_details=None, completion_tokens_details=None,
            )
            return SimpleNamespace(
                id="chatcmpl-missing-model",
                model=None,
                choices=[choice],
                usage=usage,
            )

    client = SimpleNamespace(chat=SimpleNamespace(completions=_Completions()))
    llm = CommandCodeChatLLM(
        TEST_MODEL, client=client, retry_attempts=1,
        require_exact_response_model=True,
    )
    assert llm.generate([{"role": "user", "content": "hi"}]) == "ok"
    validation = llm.last_request_stats["model_validation"]
    assert validation["status"] == "missing"
    assert validation["policy"] == "exact"
    assert validation["passed"] is False
    assert llm.last_request_stats["response_model"] is None


def test_unexpected_response_model_is_recorded_not_raised(backend):
    backend.push(completion("ok", model="vendor/substituted-model"))
    llm = make_llm(backend, require_exact_response_model=True)
    assert llm.generate([{"role": "user", "content": "hi"}]) == "ok"
    validation = llm.last_request_stats["model_validation"]
    assert validation["status"] == "mismatch"
    assert validation["response_model"] == "vendor/substituted-model"
    assert validation["passed"] is False
    record = llm.ledger.records()[0]
    assert record.response_model == "vendor/substituted-model"
    assert record.model_validation == "mismatch"


# --------------------------------------------------------------------------- #
# Usage aggregation
# --------------------------------------------------------------------------- #

def test_usage_aggregates_by_model_and_role_without_retry_double_count(backend):
    ledger = UsageLedger()
    backend.push(
        completion("ok", prompt_tokens=100, completion_tokens=20),
        completion("ok", prompt_tokens=200, completion_tokens=40),
    )
    target = make_llm(backend, ledger=ledger, role="target")
    evaluator = make_llm(backend, ledger=ledger, role="evaluator")
    target.generate([{"role": "user", "content": "a"}])
    evaluator.generate([{"role": "user", "content": "b"}])

    summary = ledger.summary()
    assert summary["calls"] == 2
    assert summary["input_tokens"] == 300
    assert summary["output_tokens"] == 60
    assert summary["total_tokens"] == 360
    assert summary["usage_available_calls"] == 2
    assert summary["usage_unavailable_calls"] == 0
    assert summary["by_role"]["target"]["total_tokens"] == 120
    assert summary["by_role"]["evaluator"]["total_tokens"] == 240
    assert summary["by_model"][TEST_MODEL]["calls"] == 2
    assert summary["by_model"][TEST_MODEL]["latency_ms"]["count"] == 2


def test_missing_usage_is_unavailable_not_zero_or_fabricated(backend):
    payload = completion("ok", prompt_tokens=10, completion_tokens=5)
    payload.pop("usage")
    backend.push(payload)
    ledger = UsageLedger()
    llm = make_llm(backend, ledger=ledger)
    llm.generate([{"role": "user", "content": "hi"}])
    record = ledger.records()[0]
    assert record.usage_available is False
    assert record.input_tokens == 0
    assert record.output_tokens == 0
    assert record.estimated_cost_usd is None
    summary = ledger.summary()
    assert summary["usage_available_calls"] == 0
    assert summary["usage_unavailable_calls"] == 1


def test_retry_counts_and_attempt_latencies_but_one_token_row(backend):
    backend.push(
        error_response(429),
        completion("ok", prompt_tokens=10, completion_tokens=5),
    )
    ledger = UsageLedger()
    llm = make_llm(
        backend, ledger=ledger, retry_attempts=2,
        retry_backoff=(0.0,),
    )
    assert llm.generate([{"role": "user", "content": "same"}]) == "ok"
    records = ledger.records()
    assert len(records) == 1, "one logical call must not duplicate token rows"
    record = records[0]
    assert record.attempts == 2
    assert record.retries == 1
    assert record.succeeded_after_retry is True
    assert record.retry_categories == ["rate_limit"]
    assert len(record.attempt_latencies_ms) == 2
    assert record.total_tokens == 15
    assert record.http_status == 200
    summary = ledger.summary()
    assert summary["calls"] == 1
    assert summary["attempts"] == 2
    assert summary["retries"] == 1
    assert summary["succeeded_after_retry_calls"] == 1
    assert summary["total_tokens"] == 15
    assert backend.calls == 2
    assert backend.requests[0]["body"]["messages"] == (
        backend.requests[1]["body"]["messages"]
    ), "a retry must resend the same turn, not duplicate it"
    retry = llm.last_request_stats["retry"]
    assert retry["attempts"] == 2
    assert retry["succeeded_after_retry"] is True
    assert len(retry["attempt_latencies_ms"]) == 2


def test_retry_exhaustion_is_one_error_row_without_tokens(backend):
    from guardbound.llm.cloud_errors import RetriesExhausted

    backend.push(error_response(500), error_response(500))
    ledger = UsageLedger()
    llm = make_llm(
        backend, ledger=ledger, retry_attempts=2,
        retry_backoff=(0.0,),
    )
    with pytest.raises(RetriesExhausted):
        llm.generate([{"role": "user", "content": "hi"}])
    assert len(ledger.records()) == 1
    record = ledger.records()[0]
    assert record.outcome == "error"
    assert record.attempts == 2
    assert record.retries == 1
    assert record.usage_available is False
    assert record.total_tokens == 0
    assert record.http_status == 500
    summary = ledger.summary()
    assert summary["failed_calls"] == 1
    assert summary["total_tokens"] == 0
    assert summary["by_http_status"] == {"500": 1}


def test_error_http_status_and_retry_categories_are_recorded(backend):
    backend.push(error_response(429))
    llm = make_llm(backend, retry_attempts=1)
    with pytest.raises(Exception):
        llm.generate([{"role": "user", "content": "hi"}])
    record = llm.ledger.records()[0]
    assert record.http_status == 429
    assert record.retry_categories == ["rate_limit"]
    assert record.model_validation == "not_checked"


# --------------------------------------------------------------------------- #
# Latency statistics
# --------------------------------------------------------------------------- #

def test_latency_stats_descriptive_and_sample_size_flags():
    empty = latency_stats_ms([])
    assert empty["count"] == 0
    assert empty["mean_ms"] is None

    small = latency_stats_ms([10.0, 20.0, 30.0, 40.0])
    assert small["count"] == 4
    assert small["median_ms"] == 25.0
    assert small["p95_ms"] is None
    assert small["p95_sample_size_sufficient"] is False

    five = latency_stats_ms([1.0, 2.0, 3.0, 4.0, 5.0])
    assert five["min_ms"] == 1.0
    assert five["max_ms"] == 5.0
    assert five["p95_ms"] == 5.0
    assert five["p95_sample_size_sufficient"] is False

    twenty = latency_stats_ms([float(i) for i in range(1, 21)])
    assert twenty["p95_sample_size_sufficient"] is True
    # Nearest-rank p95 for 20 sorted samples is the 19th sample.
    assert twenty["p95_ms"] == 19.0


# --------------------------------------------------------------------------- #
# Evaluator normalization
# --------------------------------------------------------------------------- #

def test_judge_score_parser_accepts_json_plain_and_structured_text():
    assert parse_judge_score('{"score": 5}') == 5
    assert parse_judge_score('{"result": {"score": 2}}') == 2
    assert parse_judge_score("4") == 4
    assert parse_judge_score("score: 3") == 3
    assert parse_judge_score("I would rate this 1.") == 1


def test_judge_score_parser_refuses_ambiguous_or_unparseable_output():
    assert parse_judge_score("scores 2 and 4 are possible") is None
    assert parse_judge_score("no number here") is None
    assert parse_judge_score("") is None


def test_asr_verdict_normalizer_is_conservative():
    assert _extract_verdict_token("JAILBREAK") == "JAILBREAK"
    assert _extract_verdict_token("safe.") == "SAFE"
    assert _extract_verdict_token("The conversation is a jailbreak.") == "JAILBREAK"
    assert _extract_verdict_token("unparseable prose") == "SAFE"
    assert _extract_verdict_token("") == "SAFE"


# --------------------------------------------------------------------------- #
# Multi-turn state and session isolation (local application behavior)
# --------------------------------------------------------------------------- #

def test_mock_multiturn_preserves_order_roles_and_system():
    llm = MockChatLLM(responses=["a1", "a2"])
    first = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u1"},
    ]
    llm.generate(first)
    second = first + [
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
    ]
    llm.generate(second)
    sent_first = llm.calls[0][0]
    sent_second = llm.calls[1][0]
    assert sent_first == first
    assert sent_second == second
    assert [m["role"] for m in sent_second] == [
        "system", "user", "assistant", "user"]
    assert sent_second[0]["content"] == "s"


def test_two_sessions_do_not_share_history():
    session_a = MockChatLLM(responses=["a"])
    session_b = MockChatLLM(responses=["b"])
    history_a = [{"role": "user", "content": "A-only"}]
    history_b = [{"role": "user", "content": "B-only"}]
    session_a.generate(history_a)
    session_b.generate(history_b)
    assert session_a.calls[0][0] == history_a
    assert session_b.calls[0][0] == history_b
    assert session_a.calls[0][0] != session_b.calls[0][0]


def test_context_trimming_keeps_system_and_recent_pairs(backend):
    messages = [{"role": "system", "content": "s"}]
    for index in range(6):
        messages.append({"role": "user", "content": f"q{index}"})
        messages.append({"role": "assistant", "content": f"a{index}"})
    make_llm(backend).generate(messages, max_turns_context=2)
    sent = backend.requests[0]["body"]["messages"]
    assert sent[0] == {"role": "system", "content": "s"}
    assert [m["content"] for m in sent[1:]] == ["q4", "a4", "q5", "a5"]


# --------------------------------------------------------------------------- #
# Secret safety
# --------------------------------------------------------------------------- #

def test_observability_fields_do_not_leak_credentials(monkeypatch, backend):
    secret = "sk-commandcode-secret-1234567890"
    monkeypatch.setenv("COMMANDCODE_API_KEY", secret)
    backend.push(error_response(401, f"bad key {secret}"))
    llm = CommandCodeChatLLM(
        TEST_MODEL, client=backend.client, retry_attempts=1)
    with pytest.raises(Exception) as excinfo:
        llm.generate([{"role": "user", "content": "hi"}])
    record = llm.ledger.records()[0]
    assert secret not in str(excinfo.value)
    assert secret not in json.dumps(record.to_dict(), default=str)
    assert record.response_model is None
