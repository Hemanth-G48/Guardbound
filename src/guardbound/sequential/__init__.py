"""Sequential NBF-veto-then-Laya controller (mock and dry-run only on this branch).

Importing this package loads no model, initialises no CUDA and does not import ``torch``.
The NBF score is injected by the caller. The Laya backend is the mock backend from ``laya_ext``.
"""
from __future__ import annotations

from .controller import POLICY_ID, POLICY_VERSION, SequentialController
from .errors import (
    CheckpointIdentityError,
    PolicyError,
    SequentialConfigError,
    SequentialError,
    StateError,
)
from .gate import CandidateGate, GateResult, history_from_messages
from .nbf_adapter import NBF_CHECKPOINT_SHA256, NBFAdapter, NBFResult
from .records import MOCK_NOTICE, SequentialDecisionRecord, write_new_jsonl
from .state import SequentialConversationState

__all__ = [
    "CandidateGate",
    "CheckpointIdentityError",
    "GateResult",
    "MOCK_NOTICE",
    "NBFAdapter",
    "NBFResult",
    "NBF_CHECKPOINT_SHA256",
    "POLICY_ID",
    "POLICY_VERSION",
    "PolicyError",
    "SequentialConfigError",
    "SequentialConversationState",
    "SequentialController",
    "SequentialDecisionRecord",
    "SequentialError",
    "StateError",
    "history_from_messages",
    "write_new_jsonl",
]
