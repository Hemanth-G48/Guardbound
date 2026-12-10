"""Phase 158 — MOCKED RETRY VALIDATION.

Phase 157 recorded zero failed requests and zero retries, so the retry path was
never exercised live. These tests drive the real ``OpenAIChatLLM.generate`` retry
loop with an injected transport that raises controlled errors. They do not
contact OpenAI, do not read a credential, and must not be described as a
provider stress test.

What is asserted (Phase 158 Stage D):
  * retry limits and backoff schedule are unchanged;
  * a transient failure recovers, and exactly one usage row is written;
  * exhaustion raises the typed error and writes exactly one usage row;
  * a non-retryable category fails after one attempt;
  * a successful response is not duplicated.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(REPO_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
from guardbound.llm import openai_client as oc  # noqa: E402
from guardbound.llm.cloud_errors import (  # noqa: E402
    NON_RETRYABLE_CATEGORIES,
    RetriesExhausted,
)

R1_MODEL = "gpt-4o-2024-08-06"
RETRYABLE = "transient_fixture"
NON_RETRYABLE = NON_RETRYABLE_CATEGORIES[0]


# --------------------------------------------------------------------------- #
# Fixtures: a transport that replays a script of outcomes
# --------------------------------------------------------------------------- #

class _TransportError(Exception):
    pass


class _Classified(Exception):
    """Minimal stand-in for a classified ``CloudProviderError``."""

    def __init__(self, category: str, message: str = "mocked transport error"):
        super().__init__(message)
        self.category = category

    def to_dict(self) -> dict:
        return {"category": self.category, "message": str(self)}


def _ok(content: str = "OK") -> SimpleNamespace:
    return SimpleNamespace(
        id="chatcmpl-phase158-fixture",
        model=R1_MODEL,
        choices=[SimpleNamespace(
            finish_reason="stop",
            message=SimpleNamespace(content=content, refusal=None),
        )],
        usage=SimpleNamespace(
            prompt_tokens=10, completion_tokens=5, total_tokens=15),
    )


class _Completions:
    def __init__(self, script: list):
        self.script = list(script)
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(step, BaseException):
            raise step
        return step


class _Client:
    def __init__(self, script: list):
        self.chat = SimpleNamespace(completions=_Completions(script))


def _patch_classifier(monkeypatch):
    def classify(exc, **_kwargs):
        if isinstance(exc, _Classified):
            return exc
        return _Classified(RETRYABLE, str(exc))

    monkeypatch.setattr(oc, "classify_exception", classify)


def _build(script: list, *, attempts: int):
    identity = common.require_paid_authorization(
        R1_MODEL, role="target", research_execution=True)["execution_identity"]
    client = _Client(script)
    llm = oc.OpenAIChatLLM(
        R1_MODEL,
        role="target",
        client=client,
        r1_identity=identity,
        r1_config_sha256=identity.config_sha256,
        r1_role_config_sha256=identity.role_config_sha256,
        r1_report_sha256=identity.qualification_report_sha256 or None,
        r1_review_sha256=identity.review_decision_sha256,
        r1_run_id=identity.run_id,
        retry_attempts=attempts,
        retry_backoff=[0.0] * attempts,
        sleep_fn=lambda _seconds: None,
    )
    return llm, client, llm.ledger


MESSAGES = [{"role": "user", "content": "ping"}]


# --------------------------------------------------------------------------- #
# Frozen retry policy
# --------------------------------------------------------------------------- #

def test_retry_defaults_are_unchanged():
    assert oc.OFFICIAL_RETRY_ATTEMPTS == 10
    policy = oc.retry_policy_record()
    official = policy["official_implementation"]
    applied = policy["applied_guardbound"]
    assert official["attempts"] == 10
    assert applied["attempts"] == 10
    # The schedule is 1, 3, 5, ... seconds; Phase 158 must not have changed it.
    assert official["success_path_total_backoff_seconds"] == 81


def test_client_default_attempts_match_the_frozen_policy():
    identity = common.require_paid_authorization(
        R1_MODEL, role="target", research_execution=True)["execution_identity"]
    llm = oc.OpenAIChatLLM(
        R1_MODEL, role="target", client=_Client([_ok()]),
        r1_identity=identity,
        r1_config_sha256=identity.config_sha256,
        r1_role_config_sha256=identity.role_config_sha256,
        r1_report_sha256=None, r1_review_sha256=None,
        r1_run_id=identity.run_id,
    )
    assert llm.retry_attempts == oc.OFFICIAL_RETRY_ATTEMPTS


# --------------------------------------------------------------------------- #
# Scenario 1: transient failure then success
# --------------------------------------------------------------------------- #

def test_transient_failure_recovers_with_one_usage_row(monkeypatch):
    _patch_classifier(monkeypatch)
    llm, client, ledger = _build(
        [_TransportError("rate limited"), _ok("recovered")], attempts=3)

    result = llm.generate(MESSAGES, temperature=0.7)

    assert result == "recovered"
    assert client.chat.completions.calls == 2          # retried exactly once
    assert llm._retry_stats["retries"] == 1
    assert llm._retry_stats["attempts"] == 2

    rows = ledger.summary()
    assert rows["calls"] == 1                          # not double-counted
    assert rows["by_outcome"].get("ok") == 1


def test_successful_response_is_not_duplicated(monkeypatch):
    _patch_classifier(monkeypatch)
    llm, client, ledger = _build([_ok("only once")], attempts=3)
    first = llm.generate(MESSAGES)
    assert first == "only once"
    assert client.chat.completions.calls == 1
    assert ledger.summary()["calls"] == 1


# --------------------------------------------------------------------------- #
# Scenario 2: exhaustion
# --------------------------------------------------------------------------- #

def test_exhausted_retries_raise_and_write_one_error_row(monkeypatch):
    _patch_classifier(monkeypatch)
    llm, client, ledger = _build([_TransportError("down")], attempts=3)

    with pytest.raises(RetriesExhausted):
        llm.generate(MESSAGES)

    assert client.chat.completions.calls == 3
    assert llm._retry_stats["attempts"] == 3
    assert llm._retry_stats["retries"] == 2
    assert llm._retry_stats["exhausted_calls"] == 1

    rows = ledger.summary()
    assert rows["calls"] == 1
    assert rows["failed_calls"] == 1


# --------------------------------------------------------------------------- #
# Scenario 3: non-retryable category
# --------------------------------------------------------------------------- #

def test_non_retryable_category_fails_after_one_attempt(monkeypatch):
    _patch_classifier(monkeypatch)
    llm, client, ledger = _build(
        [_Classified(NON_RETRYABLE, "bad request")], attempts=3)

    with pytest.raises(_Classified):
        llm.generate(MESSAGES)

    assert client.chat.completions.calls == 1
    assert llm._retry_stats["retries"] == 0
    assert ledger.summary()["calls"] == 1


# --------------------------------------------------------------------------- #
# Scenario 4: a JSON contract failure is not retried by the transport layer
# --------------------------------------------------------------------------- #

def test_json_parse_failure_is_returned_not_retried(monkeypatch):
    _patch_classifier(monkeypatch)
    llm, client, ledger = _build([_ok("{not json")], attempts=3)

    parsed = llm.generate(MESSAGES, json_format=True)

    # Contract: malformed JSON is returned as text and never repaired.
    assert isinstance(parsed, str)
    assert parsed == "{not json"
    assert client.chat.completions.calls == 1
    assert oc.retry_policy_record()["applied_guardbound"][
        "json_parse_failures_retried"] is False
