"""Test support: non-authoritative R1 execution identity."""
from __future__ import annotations

R1_MODEL = "gpt-4o-2024-08-06"


def r1_identity(
    model: str = R1_MODEL, role: str = "target",
):
    from tests.phase109_support import gate_authorization

    return gate_authorization(role)


def r1_identity(
    model: str = R1_MODEL, role: str = "target",
) -> dict:
    from tests.phase109_support import gate_identities

    return gate_identities(role)
