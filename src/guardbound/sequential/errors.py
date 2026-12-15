"""Typed errors for the sequential NBF + Laya controller.

Component failures (NBF or Laya ERROR) are *not* exceptions: they are recorded as
``ERROR`` statuses and handled by the sequential policy. These exceptions cover
configuration, checkpoint identity and state misuse, which must stop the run.
"""
from __future__ import annotations


class SequentialError(Exception):
    """Base class for sequential-controller errors."""

    def __init__(self, reason: str, message: str | None = None):
        self.reason = reason
        self.message = message or reason
        super().__init__(f"{reason}: {self.message}")


class SequentialConfigError(SequentialError):
    """Invalid or unsupported sequential configuration."""


class CheckpointIdentityError(SequentialError):
    """The NBF checkpoint is missing or its SHA-256 differs from the expected value."""


class StateError(SequentialError):
    """A conversation-state transition was requested with invalid inputs."""


class PolicyError(SequentialError):
    """A component returned a status the sequential policy does not handle."""
