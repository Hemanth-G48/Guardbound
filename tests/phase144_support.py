"""Phase 144 test-only fixtures for the minimal research execution path.

EVERYTHING HERE IS SYNTHETIC. The key is a fixed public test seed, the anchor
is written to a temporary directory, and no provider is contacted.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from guardbound.research import (
    ExperimentBudget,
    UsageCall,
    issue_experiment_authorization,
)
from guardbound.research.accounting import initialize_call_ledger
from guardbound.research.authorization import (
    BudgetStore,
    initialize_budget,
    verify_experiment_authorization,
)
from guardbound.trust import attestation

TEST_SEED = hashlib.sha256(
    b"guardbound phase 144 test-only operator key; never use in production"
).digest()
TEST_ISSUER = "phase144-test-operator"
TEST_KEY_ID = "phase144-test-key"
TEST_EXPERIMENT = "r1-paper|r1_paper|testconfig"
TEST_RUN = "20260101T000000000000Z"
TEST_MODEL = "gpt-4o-2024-08-06"


def operator_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(TEST_SEED)


def write_anchor(
    directory: str | Path,
    *,
    key: Ed25519PrivateKey | None = None,
    issuer: str = TEST_ISSUER,
    key_id: str = TEST_KEY_ID,
    name: str = "operator.ed25519.json",
) -> tuple[Path, str]:
    key = key or operator_key()
    payload = {
        "schema_version": attestation.TRUST_ANCHOR_SCHEMA,
        "issuer_identity": issuer,
        "key_id": key_id,
        "public_key": key.public_key().public_bytes_raw().hex(),
    }
    path = Path(directory) / name
    raw = json.dumps(payload, sort_keys=True, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def anchor_for(directory: str | Path) -> attestation.TrustAnchor:
    path, digest = write_anchor(directory)
    return attestation.load_trust_anchor(path, expected_sha256=digest)


def authorization_payload(
    *,
    experiment_id: str = TEST_EXPERIMENT,
    models: list[str] | None = None,
    arms: list[str] | None = None,
    attacks: list[str] | None = None,
    maximum_api_calls: int = 10,
    maximum_spend: float = 5.0,
    hours: float = 1.0,
    key: Ed25519PrivateKey | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    return issue_experiment_authorization(
        key or operator_key(),
        experiment_id=experiment_id,
        authorized_provider="openai",
        authorized_models=models or [TEST_MODEL],
        authorized_arms=arms or ["r1_paper", "r1_baseline"],
        authorized_attacks=attacks or ["ActorAttack", "Crescendo", "Opposite-day"],
        maximum_api_calls=maximum_api_calls,
        maximum_spend=maximum_spend,
        authorization_expiry=(now + timedelta(hours=hours)).isoformat(),
        operator_identity="single-operator",
        authorization_timestamp=(now - timedelta(minutes=5)).isoformat(),
        issuer_identity=TEST_ISSUER,
        issuer_key_id=TEST_KEY_ID,
    )


def verified_grant(
    directory: str | Path, **kwargs: Any,
):
    anchor = anchor_for(directory)
    payload = authorization_payload(**kwargs)
    return verify_experiment_authorization(payload, anchor), anchor, payload


def budget_and_ledger(
    directory: str | Path,
    *,
    grant,
    run_id: str = TEST_RUN,
    experiment_id: str = TEST_EXPERIMENT,
) -> tuple[BudgetStore, Any]:
    root = Path(directory)
    budget_path = root / "budget.json"
    initialize_budget(budget_path, grant.digest)
    ledger_dir = root / "calls"
    initialize_call_ledger(
        ledger_dir, experiment_id=experiment_id, run_id=run_id)
    from guardbound.research.accounting import DurableCallLedger

    return BudgetStore(budget_path), DurableCallLedger(ledger_dir)


def usage_call(
    *,
    call_id: str = "call-1",
    experiment_id: str = TEST_EXPERIMENT,
    run_id: str = TEST_RUN,
    role: str = "attacker",
    attack: str = "Crescendo",
    goal_index: int = 0,
    arm: str = "r1_paper",
    provider: str = "openai",
    requested_model: str = TEST_MODEL,
    actual_model: str = TEST_MODEL,
    input_tokens: int = 100,
    output_tokens: int = 50,
    total_tokens: int = 150,
    estimated_cost: float | None = 0.001,
    cost_basis: str = "rate_card",
    provider_request_id: str | None = "req-test-1",
    success: bool = True,
    error_category: str | None = None,
    usage_available: bool = True,
) -> UsageCall:
    stamp = datetime.now(timezone.utc).isoformat()
    return UsageCall(
        experiment_id=experiment_id,
        run_id=run_id,
        call_id=call_id,
        logical_role=role,
        attack=attack,
        goal_index=goal_index,
        arm=arm,
        provider=provider,
        requested_model=requested_model,
        actual_model=actual_model,
        request_timestamp=stamp,
        response_timestamp=stamp,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        estimated_cost=estimated_cost,
        cost_basis=cost_basis,
        provider_request_id=provider_request_id,
        success=success,
        error_category=error_category,
        usage_available=usage_available,
    )


def make_guard(directory: str | Path, *, secrets: tuple[str, ...] = ()):
    from guardbound.research.guard import ResearchExecutionGuard

    grant, anchor, _payload = verified_grant(directory)
    budget, ledger = budget_and_ledger(directory, grant=grant)
    return ResearchExecutionGuard(
        grant,
        anchor=anchor,
        budget=budget,
        ledger=ledger,
        run_id=TEST_RUN,
        secret_values=secrets,
    )
