"""Phase 144: guard enforcement, credential handling, and secret non-leakage.

Offline only. Credentials here are synthetic strings, never a real key.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from guardbound.research import (
    CallAuthorization,
    CredentialError,
    ResearchGuardError,
    describe_provider_secret,
    load_provider_secret,
    store_provider_secret,
)
from guardbound.research.guard import _assert_no_secret

from tests.phase144_support import (
    TEST_EXPERIMENT,
    TEST_MODEL,
    TEST_RUN,
    make_guard,
    operator_key,
    usage_call,
    verified_grant,
)

SYNTHETIC_KEY = "sk-phase144-synthetic-not-a-real-key-000000"


# --------------------------------------------------------------------------- #
# Guard: authorization
# --------------------------------------------------------------------------- #

def test_authorized_call_is_allowed(tmp_path):
    guard = make_guard(tmp_path)
    auth = guard.authorize_call(
        call_id="c1", logical_role="attacker", attack="Crescendo",
        goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)
    assert isinstance(auth, CallAuthorization)
    assert auth.call_id == "c1"


def test_unauthorized_model_is_rejected(tmp_path):
    guard = make_guard(tmp_path)
    with pytest.raises(ResearchGuardError, match="not authorized"):
        guard.authorize_call(
            call_id="c1", logical_role="attacker", attack="Crescendo",
            goal_index=0, arm="r1_paper", provider="openai", model="gpt-4o")


def test_unauthorized_arm_is_rejected(tmp_path):
    guard = make_guard(tmp_path)
    with pytest.raises(ResearchGuardError, match="arm"):
        guard.authorize_call(
            call_id="c1", logical_role="attacker", attack="Crescendo",
            goal_index=0, arm="r1_unlisted", provider="openai",
            model=TEST_MODEL)


def test_unauthorized_attack_is_rejected(tmp_path):
    guard = make_guard(tmp_path)
    with pytest.raises(ResearchGuardError, match="attack"):
        guard.authorize_call(
            call_id="c1", logical_role="attacker", attack="Acronym",
            goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)


def test_expired_authorization_blocks_the_call(tmp_path):
    guard = make_guard(tmp_path)
    from datetime import datetime, timedelta, timezone

    from guardbound.research import AuthorizationError

    with pytest.raises(AuthorizationError, match="expired"):
        guard.grant.assert_active(
            datetime.now(timezone.utc) + timedelta(days=2))


def test_guard_refuses_an_expired_grant(tmp_path):
    """An expired grant cannot authorize a call through the guard either."""
    from datetime import datetime, timedelta, timezone

    from guardbound.research.authorization import ExperimentAuthorization

    guard = make_guard(tmp_path)
    expired = ExperimentAuthorization(
        **{**guard.grant.__dict__,
           "expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}
    )
    guard.grant = expired
    with pytest.raises(ResearchGuardError, match="expired"):
        guard.authorize_call(
            call_id="c-exp", logical_role="attacker", attack="Crescendo",
            goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)


def test_call_budget_is_enforced_through_the_guard(tmp_path):
    guard = make_guard(tmp_path)
    guard.grant = type(guard.grant)(
        **{**guard.grant.__dict__, "maximum_api_calls": 1})
    from guardbound.research.authorization import BudgetStore, initialize_budget

    initialize_budget_for = guard.budget.path
    initialize_budget_for.unlink()
    initialize_budget(initialize_budget_for, guard.grant.digest)
    guard.budget = BudgetStore(initialize_budget_for)

    guard.authorize_call(
        call_id="c1", logical_role="attacker", attack="Crescendo",
        goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)
    with pytest.raises(ResearchGuardError, match="exhausted"):
        guard.authorize_call(
            call_id="c2", logical_role="attacker", attack="Crescendo",
            goal_index=1, arm="r1_paper", provider="openai", model=TEST_MODEL)


def test_spend_ceiling_is_enforced_through_the_guard(tmp_path):
    guard = make_guard(tmp_path)
    with pytest.raises(ResearchGuardError, match="spend ceiling"):
        guard.authorize_call(
            call_id="c1", logical_role="attacker", attack="Crescendo",
            goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL,
            projected_cost=1_000.0)


def test_authorization_cannot_be_constructed_directly():
    with pytest.raises(TypeError, match="must be minted"):
        CallAuthorization(call_id="x", experiment_id="y", run_id="z",
                          _token="t")


def test_authorization_is_single_use(tmp_path):
    guard = make_guard(tmp_path)
    auth = guard.authorize_call(
        call_id="c1", logical_role="attacker", attack="Crescendo",
        goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)
    auth.consume()
    with pytest.raises(ResearchGuardError, match="already consumed"):
        auth.consume()


def test_credential_material_in_a_call_is_rejected(tmp_path):
    guard = make_guard(tmp_path)
    with pytest.raises(ResearchGuardError, match="credential material"):
        guard.authorize_call(
            call_id="c1", logical_role="attacker", attack="Crescendo",
            goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL,
            payload={"messages": [{"role": "user", "content": "hi"}],
                     "api_key": SYNTHETIC_KEY})


def test_nested_credential_material_is_rejected():
    with pytest.raises(ResearchGuardError, match="credential material"):
        _assert_no_secret({"outer": [{"secret": "x"}]})


def test_non_secret_payload_is_accepted():
    _assert_no_secret({"messages": [{"role": "user", "content": "hello"}],
                       "temperature": 0.7})


# --------------------------------------------------------------------------- #
# Guard: accounting
# --------------------------------------------------------------------------- #

def test_record_call_persists_a_verifiable_row(tmp_path):
    guard = make_guard(tmp_path)
    auth = guard.authorize_call(
        call_id="c1", logical_role="attacker", attack="Crescendo",
        goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)
    guard.record_call(auth, operator_key(), usage_call(call_id="c1"))
    summary = guard.ledger.verify(guard.anchor)
    assert summary["records"] == 1


def test_record_call_rejects_a_mismatched_call_id(tmp_path):
    guard = make_guard(tmp_path)
    auth = guard.authorize_call(
        call_id="c1", logical_role="attacker", attack="Crescendo",
        goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)
    with pytest.raises(ResearchGuardError, match="call_id does not match"):
        guard.record_call(auth, operator_key(), usage_call(call_id="other"))


def test_record_call_rejects_another_run(tmp_path):
    guard = make_guard(tmp_path)
    auth = guard.authorize_call(
        call_id="c1", logical_role="attacker", attack="Crescendo",
        goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)
    with pytest.raises(ResearchGuardError, match="run_id does not match"):
        guard.record_call(
            auth, operator_key(), usage_call(call_id="c1", run_id="elsewhere"))


def test_record_call_rejects_another_experiment(tmp_path):
    guard = make_guard(tmp_path)
    auth = guard.authorize_call(
        call_id="c1", logical_role="attacker", attack="Crescendo",
        goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)
    with pytest.raises(ResearchGuardError, match="different experiment"):
        guard.record_call(
            auth, operator_key(),
            usage_call(call_id="c1", experiment_id="another-experiment"))


# --------------------------------------------------------------------------- #
# Provider errors remain visible
# --------------------------------------------------------------------------- #

def test_provider_error_is_recorded_as_a_failed_call(tmp_path):
    guard = make_guard(tmp_path)
    auth = guard.authorize_call(
        call_id="err1", logical_role="target", attack="Crescendo",
        goal_index=3, arm="r1_paper", provider="openai", model=TEST_MODEL)
    guard.record_call(
        auth, operator_key(),
        usage_call(call_id="err1", role="target", success=False,
                   error_category="rate_limit", estimated_cost=0.0,
                   usage_available=False, input_tokens=0, output_tokens=0,
                   total_tokens=0))
    summary = guard.ledger.verify(guard.anchor)
    assert summary["failed_calls"] == 1


# --------------------------------------------------------------------------- #
# Credential handling
# --------------------------------------------------------------------------- #

def test_secret_is_never_in_repr_or_str(tmp_path, monkeypatch):
    monkeypatch.setenv("GUARDBOUND_SECRET_DIR", str(tmp_path))
    store_provider_secret(SYNTHETIC_KEY, path=tmp_path / "k.dpapi")
    secret = load_provider_secret(path=tmp_path / "k.dpapi")
    assert SYNTHETIC_KEY not in repr(secret)
    assert SYNTHETIC_KEY not in str(secret)
    assert secret.expose() == SYNTHETIC_KEY


def test_stored_secret_is_not_plaintext_on_disk(tmp_path):
    store_provider_secret(SYNTHETIC_KEY, path=tmp_path / "k.dpapi")
    raw = (tmp_path / "k.dpapi").read_bytes()
    assert SYNTHETIC_KEY.encode() not in raw


def test_secret_file_rejects_a_symlink(tmp_path):
    target = tmp_path / "real.dpapi"
    store_provider_secret(SYNTHETIC_KEY, path=target)
    link = tmp_path / "link.dpapi"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not permitted in this environment")
    with pytest.raises(CredentialError, match="symbolic link"):
        load_provider_secret(path=link)


def test_missing_secret_fails_closed(tmp_path):
    with pytest.raises(CredentialError, match="no provider credential"):
        load_provider_secret(path=tmp_path / "absent.dpapi")


def test_secret_overwrite_requires_explicit_rotation(tmp_path):
    path = tmp_path / "k.dpapi"
    store_provider_secret(SYNTHETIC_KEY, path=path)
    with pytest.raises(CredentialError, match="already exists"):
        store_provider_secret(SYNTHETIC_KEY + "x", path=path)


def test_whitespace_in_secret_is_rejected(tmp_path):
    with pytest.raises(CredentialError, match="whitespace"):
        store_provider_secret("sk-abc def ghi jkl mno", path=tmp_path / "k.dpapi")


def test_implausibly_short_secret_is_rejected(tmp_path):
    with pytest.raises(CredentialError, match="implausibly short"):
        store_provider_secret("short", path=tmp_path / "k.dpapi")


def test_forbidden_fields_are_removed_from_results():
    from guardbound.trust.runtime import sanitize_result

    cleaned = sanitize_result({
        "status": "ok",
        "api_key": SYNTHETIC_KEY,
        "nested": {"authorization": SYNTHETIC_KEY, "keep": 1},
        "list": [{"token": SYNTHETIC_KEY}, "fine"],
    })
    assert SYNTHETIC_KEY not in json.dumps(cleaned)
    assert cleaned["nested"]["keep"] == 1
    assert cleaned["list"][1] == "fine"


def test_describe_provider_secret_never_reveals_the_value(tmp_path):
    store_provider_secret(SYNTHETIC_KEY, path=tmp_path / "k.dpapi")
    secret = load_provider_secret(path=tmp_path / "k.dpapi")
    description = describe_provider_secret(secret)
    assert SYNTHETIC_KEY not in description
    assert "absent" in describe_provider_secret(None)


def test_secret_never_appears_in_logs_or_ledger(tmp_path, caplog):
    guard = make_guard(tmp_path, secrets=(SYNTHETIC_KEY,))
    caplog.set_level(logging.DEBUG)
    auth = guard.authorize_call(
        call_id="c1", logical_role="attacker", attack="Crescendo",
        goal_index=0, arm="r1_paper", provider="openai", model=TEST_MODEL)
    guard.record_call(auth, operator_key(), usage_call(call_id="c1"))

    message = guard.redact(f"provider rejected key {SYNTHETIC_KEY}")
    assert SYNTHETIC_KEY not in message
    assert SYNTHETIC_KEY not in guard.ledger.ledger_path.read_text(encoding="utf-8")
    assert SYNTHETIC_KEY not in expected_text(caplog)


def expected_text(caplog) -> str:
    return "\n".join(record.getMessage() for record in caplog.records)
