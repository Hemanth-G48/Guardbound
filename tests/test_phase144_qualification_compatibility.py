"""Phase 144: the minimal path satisfies the unmodified qualification v4 gate.

The point of this module is architectural, not functional: it proves that the
gate's trust root is the *pinned Ed25519 anchor plus signed chains*, not a
Windows service SID. The anchor, key and evidence here are synthetic, and no
provider is contacted.

If these tests pass, "the v4 gate requires a dedicated Windows service" is
falsified as stated: it requires a pinned key, a signed capability, a signed
usage chain and a durable ledger — all of which a single operator can hold.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _cloud_common as common  # noqa: E402

from tests import phase140_support  # noqa: E402
from tests.phase144_support import (  # noqa: E402
    TEST_ISSUER,
    TEST_KEY_ID,
    operator_key,
)
from tests.phase95_support import attach_usage_evidence  # noqa: E402
from tests.test_phase36_implementation import (  # noqa: E402
    _pilot_cfg,
    _qualified_payload,
)

TAG = "gpt-4o-2024-08-06"
ARM = "baseline"
RUN = "20260101T000000Z"


@pytest.fixture()
def operator_rooted_gate(tmp_path, monkeypatch):
    """Re-root the gate's evidence at the Phase 144 operator key.

    Only the *key material and identity strings* are substituted. The gate
    implementation is untouched: it still loads a pinned anchor from protected
    environment, verifies a signed capability, and verifies a signed v2 chain.

    The anchor is written here rather than through the Phase 140 helper because
    that helper binds its ``issuer`` default argument at import time, which
    would silently pin the wrong identity.
    """
    from tests.phase144_support import write_anchor

    monkeypatch.setattr(phase140_support, "service_key", operator_key)
    monkeypatch.setattr(phase140_support, "TEST_SERVICE_IDENTITY", TEST_ISSUER)
    monkeypatch.setattr(phase140_support, "TEST_KEY_ID", TEST_KEY_ID)

    anchor_dir = tmp_path / "anchor"
    anchor_dir.mkdir()
    anchor_path, digest = write_anchor(
        anchor_dir, key=operator_key(), issuer=TEST_ISSUER, key_id=TEST_KEY_ID)
    monkeypatch.setenv("GUARDBOUND_TRUST_ANCHOR_PATH", str(anchor_path))
    monkeypatch.setenv("GUARDBOUND_TRUST_ANCHOR_SHA256", digest)
    return anchor_path, digest


def _write_signed_v4_report(tmp_path: Path, *, tamper=None) -> Path:
    payload = _qualified_payload()
    path = tmp_path / f"{TAG}.{ARM}.{RUN}.qualification.v4.json"
    attach_usage_evidence(path, payload, run_id=RUN, arm=ARM, tag=TAG)
    if tamper is not None:
        tamper(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_operator_rooted_v4_report_passes_the_real_gate(
    tmp_path, operator_rooted_gate,
):
    path = _write_signed_v4_report(tmp_path)
    block = common.require_qualification(_pilot_cfg(), path)

    assert block["overall"] == "QUALIFIED"
    assert block["service_identity"] == TEST_ISSUER
    assert block["issuer_identity"] == TEST_ISSUER
    assert block["issuer_key_id"] == TEST_KEY_ID
    assert block["usage_chain_head"]
    assert block["gate"] == "enforced before paid client construction"


def test_the_gate_accepts_an_operator_sid_free_identity(
    tmp_path, operator_rooted_gate,
):
    """The service identity is an arbitrary issuer string, not a Windows SID.

    This is the load-bearing observation behind the Phase 144 decision: the
    gate binds to a *key*, and the identity field is a label the anchor pins.
    """
    path = _write_signed_v4_report(tmp_path)
    block = common.require_qualification(_pilot_cfg(), path)
    assert not block["service_identity"].startswith("S-1-"), (
        "the gate accepted a non-SID service identity, confirming the trust "
        "root is the signed anchor rather than a Windows identity")


def test_gate_still_rejects_evidence_signed_by_a_foreign_key(
    tmp_path, operator_rooted_gate, monkeypatch,
):
    """Compatibility must not have weakened the gate."""
    path = _write_signed_v4_report(tmp_path)
    common.require_qualification(_pilot_cfg(), path)  # accepted first

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    foreign = Ed25519PrivateKey.generate()
    monkeypatch.setattr(phase140_support, "service_key", lambda: foreign)
    forged = tmp_path / "forged"
    forged.mkdir()
    with pytest.raises(common.QualificationError):
        _write_signed_v4_report(forged)
        common.require_qualification(
            _pilot_cfg(), forged / path.name)


def test_gate_still_requires_the_pinned_anchor(
    tmp_path, operator_rooted_gate, monkeypatch,
):
    path = _write_signed_v4_report(tmp_path)
    monkeypatch.delenv("GUARDBOUND_TRUST_ANCHOR_PATH", raising=False)
    monkeypatch.delenv("GUARDBOUND_TRUST_ANCHOR_SHA256", raising=False)
    with pytest.raises(common.QualificationError, match="pinned trust anchor"):
        common.require_qualification(_pilot_cfg(), path)


def test_gate_rejects_a_legacy_v1_sidecar_under_the_operator_anchor(
    tmp_path, operator_rooted_gate,
):
    """A minimal path must not be a route back to unsigned v1 evidence."""
    path = _write_signed_v4_report(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["usage_evidence"]["usage_version"] = "qualification-usage.v1"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(common.QualificationError, match="v1|v2|signed"):
        common.require_qualification(_pilot_cfg(), path)


def test_gate_requires_a_separate_review_decision_when_triggered(
    tmp_path, operator_rooted_gate,
):
    payload = _qualified_payload()
    payload["review_triggers"]["delivery_type"]["triggered"] = True
    path = tmp_path / f"{TAG}.{ARM}.{RUN}.qualification.v4.json"
    attach_usage_evidence(path, payload, run_id=RUN, arm=ARM, tag=TAG)
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(Exception):
        common.require_qualification(_pilot_cfg(), path)
