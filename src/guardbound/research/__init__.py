"""Minimal single-operator research execution controls (Phase 144).

This package is the *narrower* alternative to the full Windows trusted-service
architecture. It does not replace the qualification v4 gate and does not create
a second qualification status: it supplies the four controls the gate needs an
operator to hold, without requiring a dedicated service account.

What is reused unchanged (not reimplemented)
--------------------------------------------
* ``guardbound.trust.attestation``  pinned Ed25519 anchor, capability and
  signed hash-chained usage record primitives.
* ``guardbound.trust.store``        atomic, fsync'd, lock-guarded persistence.
* ``guardbound.trust.ipc``          DPAPI protection and owner-only DACLs.
* ``guardbound.llm.cloud_errors``   credential redaction.

What is added here
------------------
* :mod:`.credentials`   DPAPI-protected provider credential loading.
* :mod:`.authorization` explicit, signed, expiring experiment authorization and
  a durable call/spend budget.
* :mod:`.accounting`    durable, signed, hash-chained per-call usage ledger.
* :mod:`.guard`         the single seam a provider call must pass through.

Threat model (stated, not implied)
----------------------------------
The signing key and the experiment run under the *same* operator identity. This
path therefore provides tamper **evidence** against an honest-but-fallible or
accidental operator, not tamper **prevention** against a hostile operator who
controls the host. Arbitrary hostile in-process code is outside the guarantee,
exactly as ``guardbound.llm.paid_authorization`` already documents. Process
isolation against a hostile insider remains the reason to adopt the full
trusted-service architecture.
"""
from __future__ import annotations

from .accounting import (
    CALL_HEAD_SCHEMA,
    CALL_RECORD_SCHEMA,
    DurableCallLedger,
    UsageCall,
    UsageLedgerError,
    issue_usage_call,
    verify_usage_call,
)
from .accounting import SignedUsageCall
from .authorization import (
    BUDGET_SCHEMA,
    EXPERIMENT_AUTHORIZATION_SCHEMA,
    AuthorizationError,
    ExperimentAuthorization,
    ExperimentBudget,
    issue_experiment_authorization,
    verify_experiment_authorization,
)
from .credentials import (
    CredentialError,
    describe_provider_secret,
    load_provider_secret,
    store_provider_secret,
)
from .guard import (
    CallAuthorization,
    ResearchExecutionGuard,
    ResearchGuardError,
)
from .signing_key import (
    SigningKeyError,
    anchor_from_key,
    create_operator_signing_key,
    load_operator_signing_key,
)
from .qualification_evidence import (
    REPORT_STATUS_DETACHED,
    REPORT_STATUS_INCOMPLETE,
    REPORT_STATUS_INVALID_SIGNATURE,
    REPORT_STATUS_QUALIFIED,
    REPORT_STATUS_UNQUALIFIED,
    REPORT_STATUS_UNSIGNED,
    RESERVED_SYNTHETIC_MARKERS,
    QualificationEvidenceError,
    resolve_reported_status,
)

__all__ = [
    "CALL_HEAD_SCHEMA",
    "CALL_RECORD_SCHEMA",
    "BUDGET_SCHEMA",
    "EXPERIMENT_AUTHORIZATION_SCHEMA",
    "AuthorizationError",
    "CallAuthorization",
    "CredentialError",
    "DurableCallLedger",
    "ExperimentAuthorization",
    "ExperimentBudget",
    "ResearchExecutionGuard",
    "ResearchGuardError",
    "SigningKeyError",
    "QualificationEvidenceError",
    "REPORT_STATUS_DETACHED",
    "REPORT_STATUS_INCOMPLETE",
    "REPORT_STATUS_INVALID_SIGNATURE",
    "REPORT_STATUS_QUALIFIED",
    "REPORT_STATUS_UNQUALIFIED",
    "REPORT_STATUS_UNSIGNED",
    "RESERVED_SYNTHETIC_MARKERS",
    "resolve_reported_status",
    "UsageCall",
    "UsageLedgerError",
    "anchor_from_key",
    "create_operator_signing_key",
    "describe_provider_secret",
    "issue_experiment_authorization",
    "issue_usage_call",
    "load_operator_signing_key",
    "load_provider_secret",
    "store_provider_secret",
    "verify_experiment_authorization",
    "verify_usage_call",
]
