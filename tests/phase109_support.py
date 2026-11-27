"""Test support: gate-validated, NON-AUTHORITATIVE R1 execution identity.

Phase 120 removed the signed ``R1ExecutionIdentity`` object, so these
helpers now return the identity bundle the central gate validated. The bundle
carries no signature, no seal and no reusable authority; provider execution is
owned by the trusted service (Phase 119) and the application cannot construct a
frozen-R1 SDK client at all.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from guardbound.llm.paid_authorization import (
    R1ExecutionIdentity,
    role_config_sha256,
)

R1_MODEL = "gpt-4o-2024-08-06"


def gate_authorization(role: str = "target") -> R1ExecutionIdentity:
    """The gate's validated execution identity (no authority)."""
    import _cloud_common as common
    from tests.test_phase45_authorization import _report_payload, _write

    tmp = Path(tempfile.mkdtemp(prefix="phase120_auth_"))
    report = _write(tmp, _report_payload())
    block = common.require_paid_authorization(
        R1_MODEL, role=role, qualification_report=report)
    return block["execution_identity"]


def gate_identity_bundle(role: str = "target") -> dict[str, Any]:
    """The gate's validated identity mapping (no signed object)."""
    import _cloud_common as common
    from tests.test_phase45_authorization import _report_payload, _write

    tmp = Path(tempfile.mkdtemp(prefix="phase120_gate_"))
    report = _write(tmp, _report_payload())
    block = common.require_paid_authorization(
        R1_MODEL, role=role, qualification_report=report)
    return dict(block["identity"])


def gate_identities(
    role: str = "target", *, include_role: bool = False,
) -> dict[str, Any]:
    identity = gate_authorization(role)
    values = identity_for(identity, include_role=include_role)
    return values


def identity_for(identity, *, include_role: bool = False) -> dict[str, Any]:
    values = {
        "r1_identity": identity,
        "r1_config_sha256": identity.config_sha256,
        "r1_role_config_sha256": identity.role_config_sha256,
        "r1_report_sha256": identity.qualification_report_sha256,
        "r1_review_sha256": identity.review_decision_sha256,
        "r1_run_id": identity.run_id,
    }
    if include_role:
        values["role"] = identity.role
    return values


def stack_identities() -> dict[str, Any]:
    import _cloud_common as common
    from tests.test_phase45_authorization import _report_payload, _write

    tmp = Path(tempfile.mkdtemp(prefix="phase120_stack_"))
    report = _write(tmp, _report_payload())
    identities = {
        role: common.require_paid_authorization(
            R1_MODEL, role=role, qualification_report=report
        )["execution_identity"]
        for role in ("attacker", "target", "evaluator")
    }
    first = identities["target"]
    return {
        "r1_identities": identities,
        "r1_config_sha256": first.config_sha256,
        "r1_role_config_sha256_by_role": {
            role: identity.role_config_sha256
            for role, identity in identities.items()
        },
        "r1_report_sha256": first.qualification_report_sha256,
        "r1_review_sha256": first.review_decision_sha256,
        "r1_run_id": first.run_id,
    }


def role_config_identity(role_cfg: dict[str, Any]) -> str:
    return role_config_sha256(role_cfg)


def qualification_capability(*, offline_mock: bool = True, confirmed: bool = False):
    """Phase 120: qualification capabilities are no longer issued.

    Kept as an explicit failure so any test still asking for a capability is
    reported loudly rather than silently granted one.
    """
    raise RuntimeError(
        "qualification capabilities were removed in Phase 120; the harness "
        "receives no reusable qualification authority")
