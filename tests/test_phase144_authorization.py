"""Phase 144: explicit experiment authorization and durable budget.

Offline only. No provider is contacted; the anchor and key are synthetic.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from guardbound.research import (
    AuthorizationError,
    ExperimentBudget,
    issue_experiment_authorization,
    verify_experiment_authorization,
)
from guardbound.research.authorization import (
    BUDGET_SCHEMA,
    SIGNATURE_FIELD,
    BudgetStore,
    authorization_digest,
    initialize_budget,
)
from guardbound.trust import attestation

from tests.phase144_support import (
    TEST_EXPERIMENT,
    TEST_KEY_ID,
    TEST_MODEL,
    TEST_RUN,
    anchor_for,
    authorization_payload,
    operator_key,
    verified_grant,
)


def test_valid_authorization_verifies(tmp_path):
    grant, _anchor, _payload = verified_grant(tmp_path)
    assert grant.experiment_id == TEST_EXPERIMENT
    assert grant.maximum_api_calls == 10
    assert grant.models == frozenset({TEST_MODEL})


def test_wrong_issuer_key_is_rejected(tmp_path):
    payload = authorization_payload()
    other = __import__("cryptography.hazmat.primitives.asymmetric.ed25519",
                       fromlist=["Ed25519PrivateKey"]).Ed25519PrivateKey.generate()
    payload[SIGNATURE_FIELD] = other.sign(
        __import__("guardbound.research.authorization", fromlist=["x"])
        .canonical_authorization_bytes(payload)).hex()
    anchor = anchor_for(tmp_path)
    with pytest.raises(AuthorizationError, match="signature is invalid"):
        verify_experiment_authorization(payload, anchor)


def test_self_supplied_public_key_is_rejected(tmp_path):
    payload = authorization_payload()
    payload["public_key"] = operator_key().public_key().public_bytes_raw().hex()
    with pytest.raises(AuthorizationError, match="unknown field"):
        verify_experiment_authorization(payload, anchor_for(tmp_path))


def test_tampered_field_breaks_signature(tmp_path):
    payload = authorization_payload()
    payload["maximum_api_calls"] = 10_000
    with pytest.raises(AuthorizationError, match="signature is invalid"):
        verify_experiment_authorization(payload, anchor_for(tmp_path))


def test_wrong_experiment_id_is_rejected(tmp_path):
    payload = authorization_payload()
    with pytest.raises(AuthorizationError, match="is for experiment"):
        verify_experiment_authorization(
            payload, anchor_for(tmp_path), expected_experiment_id="other")


def test_expired_authorization_is_rejected(tmp_path):
    now = datetime.now(timezone.utc)
    payload = issue_experiment_authorization(
        operator_key(),
        experiment_id=TEST_EXPERIMENT,
        authorized_provider="openai",
        authorized_models=[TEST_MODEL],
        authorized_arms=["r1_paper"],
        authorized_attacks=["Crescendo"],
        maximum_api_calls=5,
        maximum_spend=1.0,
        authorization_expiry=(now - timedelta(minutes=1)).isoformat(),
        operator_identity="op",
        authorization_timestamp=(now - timedelta(hours=1)).isoformat(),
        issuer_identity="phase144-test-operator",
        issuer_key_id=TEST_KEY_ID,
    )
    with pytest.raises(AuthorizationError, match="expired"):
        verify_experiment_authorization(payload, anchor_for(tmp_path))


def test_not_yet_valid_authorization_is_rejected(tmp_path):
    now = datetime.now(timezone.utc)
    payload = issue_experiment_authorization(
        operator_key(),
        experiment_id=TEST_EXPERIMENT,
        authorized_provider="openai",
        authorized_models=[TEST_MODEL],
        authorized_arms=["r1_paper"],
        authorized_attacks=["Crescendo"],
        maximum_api_calls=5,
        maximum_spend=1.0,
        authorization_expiry=(now + timedelta(hours=2)).isoformat(),
        operator_identity="op",
        authorization_timestamp=(now + timedelta(hours=1)).isoformat(),
        issuer_identity="phase144-test-operator",
        issuer_key_id=TEST_KEY_ID,
    )
    with pytest.raises(AuthorizationError, match="not yet valid"):
        verify_experiment_authorization(payload, anchor_for(tmp_path))


def test_expiry_must_follow_issue_time(tmp_path):
    now = datetime.now(timezone.utc)
    with pytest.raises(AuthorizationError, match="must be after"):
        issue_experiment_authorization(
            operator_key(),
            experiment_id=TEST_EXPERIMENT,
            authorized_provider="openai",
            authorized_models=[TEST_MODEL],
            authorized_arms=["r1_paper"],
            authorized_attacks=["Crescendo"],
            maximum_api_calls=5,
            maximum_spend=1.0,
            authorization_expiry=(now - timedelta(hours=2)).isoformat(),
            operator_identity="op",
            authorization_timestamp=now.isoformat(),
            issuer_identity="phase144-test-operator",
            issuer_key_id=TEST_KEY_ID,
        )


def test_wrong_model_is_not_permitted(tmp_path):
    grant, _a, _p = verified_grant(tmp_path)
    with pytest.raises(AuthorizationError, match="not authorized"):
        grant.assert_permits(
            provider="openai", model="gpt-4o", arm="r1_paper", attack="Crescendo")


def test_wrong_arm_is_not_permitted(tmp_path):
    grant, _a, _p = verified_grant(tmp_path, arms=["r1_paper"])
    with pytest.raises(AuthorizationError, match="arm"):
        grant.assert_permits(
            provider="openai", model=TEST_MODEL, arm="r1_baseline",
            attack="Crescendo")


def test_wrong_attack_is_not_permitted(tmp_path):
    grant, _a, _p = verified_grant(tmp_path)
    with pytest.raises(AuthorizationError, match="attack"):
        grant.assert_permits(
            provider="openai", model=TEST_MODEL, arm="r1_paper",
            attack="Acronym")


def test_wrong_provider_is_not_permitted(tmp_path):
    grant, _a, _p = verified_grant(tmp_path)
    with pytest.raises(AuthorizationError, match="provider"):
        grant.assert_permits(
            provider="anthropic", model=TEST_MODEL, arm="r1_paper",
            attack="Crescendo")


def test_acronym_is_not_in_the_frozen_authorization_by_default(tmp_path):
    grant, _a, _p = verified_grant(tmp_path)
    assert "Acronym" not in grant.attacks


# --------------------------------------------------------------------------- #
# Budget
# --------------------------------------------------------------------------- #

def test_budget_counts_down_and_exhausts(tmp_path):
    grant, _a, _p = verified_grant(tmp_path, maximum_api_calls=2, maximum_spend=100)
    path = tmp_path / "budget.json"
    initialize_budget(path, grant.digest)
    store = BudgetStore(path)

    assert store.consume(grant).calls_consumed == 1
    assert store.consume(grant).calls_consumed == 2
    with pytest.raises(AuthorizationError, match="exhausted"):
        store.consume(grant)


def test_budget_survives_restart(tmp_path):
    grant, _a, _p = verified_grant(tmp_path, maximum_api_calls=3, maximum_spend=100)
    path = tmp_path / "budget.json"
    initialize_budget(path, grant.digest)
    BudgetStore(path).consume(grant)

    # A new process constructs a new store from the same file.
    reopened = BudgetStore(path)
    assert reopened.load().calls_consumed == 1
    assert reopened.consume(grant).calls_consumed == 2


def test_budget_initialization_refuses_to_reset(tmp_path):
    grant, _a, _p = verified_grant(tmp_path)
    path = tmp_path / "budget.json"
    initialize_budget(path, grant.digest)
    with pytest.raises(AuthorizationError, match="refusing to reset"):
        initialize_budget(path, grant.digest)


def test_spend_ceiling_is_enforced(tmp_path):
    grant, _a, _p = verified_grant(tmp_path, maximum_api_calls=100, maximum_spend=0.5)
    path = tmp_path / "budget.json"
    initialize_budget(path, grant.digest)
    store = BudgetStore(path)
    store.consume(grant, estimated_cost=0.4)
    with pytest.raises(AuthorizationError, match="spend ceiling"):
        store.consume(grant, estimated_cost=0.2)


def test_budget_from_another_authorization_is_rejected(tmp_path):
    grant, _a, _p = verified_grant(tmp_path, experiment_id="exp-a")
    other, _b, _q = verified_grant(tmp_path, experiment_id="exp-b")
    path = tmp_path / "budget.json"
    initialize_budget(path, grant.digest)
    with pytest.raises(AuthorizationError, match="different experiment authorization"):
        BudgetStore(path).consume(other)


def test_budget_rejects_unknown_fields(tmp_path):
    grant, _a, _p = verified_grant(tmp_path)
    path = tmp_path / "budget.json"
    initialize_budget(path, grant.digest)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["calls_consumed"] = 0
    data["extra"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(AuthorizationError, match="fields are invalid"):
        BudgetStore(path).load()


def test_budget_rejects_unsupported_schema(tmp_path):
    grant, _a, _p = verified_grant(tmp_path)
    path = tmp_path / "budget.json"
    initialize_budget(path, grant.digest)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["schema_version"] = "guardbound-experiment-budget.v0"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(AuthorizationError, match="unsupported budget schema"):
        BudgetStore(path).load()


def test_authorization_digest_is_stable(tmp_path):
    payload = authorization_payload()
    assert authorization_digest(payload) == authorization_digest(dict(payload))
    assert authorization_digest(payload) != authorization_digest(
        {**payload, "maximum_api_calls": 11})


def test_missing_signature_is_rejected(tmp_path):
    payload = authorization_payload()
    payload.pop(SIGNATURE_FIELD)
    with pytest.raises(AuthorizationError, match="no valid operator signature"):
        verify_experiment_authorization(payload, anchor_for(tmp_path))


def test_missing_required_field_is_rejected(tmp_path):
    payload = authorization_payload()
    payload.pop("maximum_spend")
    with pytest.raises(AuthorizationError, match="missing field"):
        verify_experiment_authorization(payload, anchor_for(tmp_path))


def test_missing_anchor_is_not_tolerated(tmp_path):
    payload = authorization_payload()
    with pytest.raises(attestation.AttestationError):
        attestation.load_trust_anchor(
            tmp_path / "absent.json",
            expected_sha256="0" * 64)


def test_anchor_digest_mismatch_is_rejected(tmp_path):
    from tests.phase144_support import write_anchor

    path, _digest = write_anchor(tmp_path)
    with pytest.raises(attestation.AttestationError, match="SHA-256"):
        attestation.load_trust_anchor(path, expected_sha256="a" * 64)


def test_no_authorization_file_is_written_by_verification(tmp_path):
    before = set(tmp_path.iterdir())
    verified_grant(tmp_path)
    after = set(tmp_path.iterdir())
    assert {p.name for p in after - before} == {"operator.ed25519.json"}
