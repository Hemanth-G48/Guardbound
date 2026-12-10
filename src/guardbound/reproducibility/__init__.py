"""Offline reproducibility identities for the frozen R1 protocol."""
from __future__ import annotations

from .embedder import (
    identify_embedder,
    mark_runtime_loaded,
    verify_embedder_identity,
)
from .environment import identify_environment
from .manifest import (
    assert_arms_comparable,
    assert_manifest_reproducible,
    audit_manifest,
    validate_manifest_semantics,
)
from .work_identity import WORK_ITEM_IDENTITY_FIELDS, work_item_identity

__all__ = [
    "identify_embedder",
    "mark_runtime_loaded",
    "verify_embedder_identity",
    "identify_environment",
    "audit_manifest",
    "assert_arms_comparable",
    "assert_manifest_reproducible",
    "validate_manifest_semantics",
    "WORK_ITEM_IDENTITY_FIELDS",
    "work_item_identity",
]
