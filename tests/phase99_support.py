"""Test-only non-R1 paid capabilities for offline fake-client tests."""
from __future__ import annotations

from guardbound.llm.paid_authorization import (
    NonR1PaidCapability,
    _issue_non_r1_paid_capability,
)


def openai_capability(
    model: str = "gpt-4o-mini",
    purpose: str = "test OpenAI fake client",
) -> NonR1PaidCapability:
    return _issue_non_r1_paid_capability(
        provider="openai",
        model=model,
        purpose=purpose,
        confirmed=True,
    )
