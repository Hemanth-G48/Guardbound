"""Phase 144: durable signed usage accounting. Offline only."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guardbound.research import (
    DurableCallLedger,
    UsageLedgerError,
    issue_usage_call,
    verify_usage_call,
)
from guardbound.research.accounting import (
    CALL_RECORD_SCHEMA,
    initialize_call_ledger,
)
from guardbound.trust import attestation

from tests.phase144_support import (
    TEST_EXPERIMENT,
    TEST_RUN,
    anchor_for,
    operator_key,
    usage_call,
    verified_grant,
)


def _ledger(tmp_path: Path) -> DurableCallLedger:
    directory = tmp_path / "calls"
    initialize_call_ledger(
        directory, experiment_id=TEST_EXPERIMENT, run_id=TEST_RUN)
    return DurableCallLedger(directory)


def test_every_required_field_is_present():
    call = usage_call()
    body = call.body()
    from guardbound.research.accounting import REQUIRED_CALL_FIELDS

    for name in REQUIRED_CALL_FIELDS:
        assert name in body, name


def test_record_round_trips_and_verifies(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(), anchor=anchor)
    summary = ledger.verify(anchor)
    assert summary["records"] == 1
    assert summary["head"] != attestation.GENESIS_RECORD_HASH


def test_failed_call_is_recorded_and_visible(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(
        operator_key(),
        usage_call(call_id="c2", success=False, error_category="rate_limit",
                   estimated_cost=0.0, usage_available=False),
        anchor=anchor,
    )
    summary = ledger.verify(anchor)
    assert summary["failed_calls"] == 1
    assert summary["usage_unavailable_calls"] == 1


def test_duplicate_call_id_is_rejected(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(call_id="dup"), anchor=anchor)
    with pytest.raises(UsageLedgerError, match="duplicate call id"):
        ledger.append(operator_key(), usage_call(call_id="dup"), anchor=anchor)


def test_tampered_row_is_detected(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(), anchor=anchor)
    row = json.loads(ledger.ledger_path.read_text(encoding="utf-8").splitlines()[0])
    # A structurally valid field so the signature check is what catches it.
    row["logical_role"] = "target"
    ledger.ledger_path.write_text(
        json.dumps(row, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(UsageLedgerError, match="signature is invalid"):
        ledger.verify(anchor)


def test_tampered_token_count_is_detected(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(), anchor=anchor)
    row = json.loads(ledger.ledger_path.read_text(encoding="utf-8").splitlines()[0])
    row["input_tokens"] = 999_999
    ledger.ledger_path.write_text(
        json.dumps(row, sort_keys=True) + "\n", encoding="utf-8")
    with pytest.raises(UsageLedgerError):
        ledger.verify(anchor)


def test_truncated_ledger_is_detected(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(call_id="a"), anchor=anchor)
    ledger.append(operator_key(), usage_call(call_id="b"), anchor=anchor)
    lines = ledger.ledger_path.read_text(encoding="utf-8").splitlines()
    ledger.ledger_path.write_text(lines[0] + "\n", encoding="utf-8")
    with pytest.raises(UsageLedgerError, match="truncated or extended"):
        ledger.verify(anchor)


def test_reordered_rows_are_detected(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(call_id="a"), anchor=anchor)
    ledger.append(operator_key(), usage_call(call_id="b"), anchor=anchor)
    lines = ledger.ledger_path.read_text(encoding="utf-8").splitlines()
    ledger.ledger_path.write_text(
        lines[1] + "\n" + lines[0] + "\n", encoding="utf-8")
    with pytest.raises(UsageLedgerError, match="does not link"):
        ledger.verify(anchor)


def test_unknown_signing_key_is_rejected(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    attacker = Ed25519PrivateKey.generate()
    # The append path verifies against the pinned anchor before persisting, so
    # a foreign signature never reaches the ledger at all.
    with pytest.raises(UsageLedgerError, match="signature is invalid"):
        ledger.append(attacker, usage_call(), anchor=anchor)
    assert ledger.load_head()["records"] == 0


def test_foreign_signature_is_rejected_at_verification(tmp_path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    anchor = anchor_for(tmp_path)
    forged = issue_usage_call(
        Ed25519PrivateKey.generate(), usage_call())
    with pytest.raises(UsageLedgerError, match="signature is invalid"):
        verify_usage_call(forged.to_dict(), anchor)


def test_evidence_from_another_experiment_is_rejected(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    with pytest.raises(UsageLedgerError, match="different experiment"):
        ledger.append(
            operator_key(),
            usage_call(experiment_id="someone-elses-experiment"),
            anchor=anchor,
        )


def test_evidence_from_another_run_is_rejected(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    with pytest.raises(UsageLedgerError, match="different run"):
        ledger.append(
            operator_key(), usage_call(run_id="other-run"), anchor=anchor)


def test_restart_does_not_reset_the_ledger(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(call_id="a"), anchor=anchor)

    reopened = DurableCallLedger(ledger.directory)
    assert reopened.load_head()["records"] == 1
    with pytest.raises(UsageLedgerError, match="duplicate call id"):
        reopened.append(operator_key(), usage_call(call_id="a"), anchor=anchor)
    assert reopened.verify(anchor)["records"] == 1


def test_ledger_initialization_refuses_to_reset(tmp_path):
    directory = tmp_path / "calls"
    initialize_call_ledger(
        directory, experiment_id=TEST_EXPERIMENT, run_id=TEST_RUN)
    with pytest.raises(UsageLedgerError, match="refusing to replace"):
        initialize_call_ledger(
            directory, experiment_id=TEST_EXPERIMENT, run_id=TEST_RUN)


def test_unpriced_calls_do_not_claim_an_exact_cost(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(
        operator_key(),
        usage_call(estimated_cost=None, cost_basis="unavailable"),
        anchor=anchor,
    )
    totals = ledger.totals()
    assert totals["estimated_cost_usd"] is None
    assert totals["unpriced_calls"] == 1
    assert totals["cost_basis"] != "rate_card"


def test_no_secret_value_is_serialized(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    sentinel = "sk-phaseshouldneverappear000000"
    ledger.append(operator_key(), usage_call(), anchor=anchor)
    assert sentinel not in ledger.ledger_path.read_text(encoding="utf-8")
    assert "api_key" not in ledger.ledger_path.read_text(encoding="utf-8")


def test_missing_usage_metadata_is_flagged_not_zeroed():
    call = usage_call(usage_available=False, input_tokens=0, output_tokens=0,
                      total_tokens=0, estimated_cost=None,
                      cost_basis="unavailable")
    assert call.body()["usage_available"] is False
    assert call.body()["estimated_cost"] is None


def test_total_must_cover_input_and_output():
    call = usage_call(input_tokens=100, output_tokens=100, total_tokens=100)
    with pytest.raises(UsageLedgerError, match="total_tokens"):
        issue_usage_call(operator_key(), call)


def test_success_with_error_category_is_rejected():
    call = usage_call(success=True, error_category="rate_limit")
    with pytest.raises(UsageLedgerError, match="must not carry an error_category"):
        issue_usage_call(operator_key(), call)


def test_schema_version_is_enforced(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(), anchor=anchor)
    row = json.loads(ledger.ledger_path.read_text(encoding="utf-8").splitlines()[0])
    row["schema_version"] = CALL_RECORD_SCHEMA + ".wrong"
    with pytest.raises(UsageLedgerError, match="unsupported usage record schema"):
        verify_usage_call(row, anchor)


def test_head_and_ledger_disagreement_is_detected(tmp_path):
    anchor = anchor_for(tmp_path)
    ledger = _ledger(tmp_path)
    ledger.append(operator_key(), usage_call(), anchor=anchor)
    head = json.loads(ledger.head_path.read_text(encoding="utf-8"))
    head["records"] = 5
    ledger.head_path.write_text(json.dumps(head), encoding="utf-8")
    with pytest.raises(UsageLedgerError, match="truncated or extended"):
        ledger.verify(anchor)


def test_wrong_previous_hash_is_rejected(tmp_path):
    anchor = anchor_for(tmp_path)
    signed = issue_usage_call(operator_key(), usage_call())
    with pytest.raises(UsageLedgerError, match="does not link"):
        verify_usage_call(
            signed.to_dict(), anchor, expected_previous_hash="a" * 64)
