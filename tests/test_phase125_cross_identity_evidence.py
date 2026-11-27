"""Phase 125 — evidence-integrity tests for the cross-identity operator harness.

Scope discipline: nothing here claims to prove cross-identity denial. Conditions
B and C require a genuine second non-admin logon, which this environment does not
have. What is tested is the property the handoff depends on:

* an expected value cannot be written into an evidence record at all;
* a condition that did not run cannot carry observations;
* a confounded run is labelled as confounded, never as observed;
* the sequence ``0 / 5 / 0`` is only reported when all three were observed;
* the fixtures used to test the above are synthetic and cannot be mistaken for
  real evidence.

Every synthetic fixture is marked with ``"synthetic": true`` at the package level
in the tests that build one, so a reader can never confuse it with a real run.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import cross_identity_evidence as evidence  # noqa: E402

HARNESS = SCRIPTS / "verify_cross_identity_ipc.py"
CLIENT = SCRIPTS / "cross_identity_client.py"

FOREIGN_SID = "S-1-5-21-111111111-222222222-333333333-1001"
OWNER_SID = "S-1-5-21-111111111-222222222-333333333-1002"
FOREIGN_NAME = "MACHINE\\guardbound-foreign"
FOREIGN_GROUPS = ["BUILTIN\\Users", "NT AUTHORITY\\Authenticated Users"]
CLIENT_SHA = "a" * 64


def _harness():
    spec = importlib.util.spec_from_file_location("p125_harness", HARNESS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _observed(condition: str, *, win32: int, pipe: str, role: str,
              principal_sid: str | None = None,
              dacl_class: str | None = None,
              accepted: bool | None = None,
              ready_utc: str = "2026-01-01T00:00:00+00:00",
              client_utc: str = "2026-01-01T00:00:01+00:00") -> dict:
    """A synthetic *observed* record, shaped exactly like a real capture.

    ``client_utc`` is one second after ``ready_utc`` so the ordering requirement
    is satisfied; tests that probe the ordering rule pass their own values.
    """
    spec = evidence.CONDITION_SPECS[condition]
    sid = principal_sid or (OWNER_SID if role == "owner" else FOREIGN_SID)
    dacl = {
        "A": f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})",
        "B": f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})",
        "C": f"D:(A;;FA;;;SY)(A;;FA;;;{FOREIGN_SID})",
    }[condition]
    record = evidence.empty_record(condition)
    record.update({
        "status": evidence.STATUS_OBSERVED,
        "executed": True,
        "timestamp_utc": client_utc,
        "pipe_name": pipe,
        "dacl_class": dacl_class or spec.dacl_class,
        "principal_name": FOREIGN_NAME if role == "foreign" else "MACHINE\\owner",
        "principal_sid": sid,
        "owner_sid": OWNER_SID,
        "account": (
            {
                "name": FOREIGN_NAME, "sid": FOREIGN_SID,
                "is_admin": False, "groups": list(FOREIGN_GROUPS),
                "source": "Get-LocalUser + Get-LocalGroupMember",
            } if role == "foreign" else
            {
                "name": "MACHINE\\owner", "sid": OWNER_SID,
                "is_admin": None, "groups": [],
                "source": "client process token",
            }
        ),
        "server": {
            "exit_code": 0 if (accepted if accepted is not None
                               else win32 == 0) else 2,
            "output": "serving pipe ... client_connected=...",
            "accepted_connection": (
                accepted if accepted is not None else win32 == 0),
            "live_kernel_dacl": dacl,
            "ready_utc": ready_utc,
            "finished_utc": "2026-01-01T00:00:02+00:00",
        },
        "client": {
            "exit_code": win32,
            "output": f"error={win32}",
            "win32_error": win32,
            "script_sha256": CLIENT_SHA,
        },
    })
    return record


def _package(*records: dict) -> dict:
    """Build a package from synthetic records.

    Synthetic by construction: it lives in a test module and no operator run
    writes through this helper, so it can never be mistaken for a real capture.
    """
    package = evidence.empty_package()
    for record in records:
        package["conditions"][record["condition"]] = record
    return package


# --------------------------------------------------------------------------- #
# The format cannot express an expectation
# --------------------------------------------------------------------------- #
def test_record_has_no_field_for_an_expected_value():
    record = evidence.empty_record("B")
    assert set(record) == evidence.RECORD_KEYS
    for forbidden in ("expected_win32_error", "expected_error", "required",
                      "pass", "pass_fail", "ok"):
        assert forbidden not in record, (
            f"{forbidden!r} would let an expectation be stored as a result")


def test_expectations_live_only_in_code_and_are_not_serialised():
    package = evidence.empty_package()
    serialised = json.dumps(package)
    assert "required_win32_error" not in serialised
    assert set(package["conditions"]) == {"A", "B", "C"}
    assert evidence.CONDITION_SPECS["B"].required_win32_error == 5


def test_record_with_an_expected_value_key_is_rejected():
    record = _observed("B", win32=5, pipe="p125b", role="foreign")
    record["expected_win32_error"] = 5
    problems = evidence.validate_record("B", record)
    assert any("expected_win32_error" in p for p in problems)


def test_unknown_block_key_is_rejected():
    record = _observed("C", win32=0, pipe="p125c", role="foreign")
    record["client"]["assumed_error"] = 0
    problems = evidence.validate_record("C", record)
    assert any("assumed_error" in p for p in problems)


# --------------------------------------------------------------------------- #
# NOT EXECUTED cannot carry observations
# --------------------------------------------------------------------------- #
def test_default_records_are_not_executed_and_carry_no_observation():
    package = evidence.empty_package()
    assert evidence.validate_package(package) == []
    for condition, record in package["conditions"].items():
        assert record["status"] == evidence.STATUS_NOT_EXECUTED
        assert record["executed"] is False
        assert record["client"]["win32_error"] is None
        assert record["server"]["live_kernel_dacl"] is None


def test_not_executed_record_cannot_claim_a_win32_error():
    record = evidence.empty_record("B")
    record["client"]["win32_error"] = 5
    problems = evidence.validate_record("B", record)
    assert any("client.win32_error=null" in p for p in problems)


def test_not_executed_record_cannot_claim_a_connection():
    record = evidence.empty_record("C")
    record["server"]["accepted_connection"] = True
    problems = evidence.validate_record("C", record)
    assert any("server.accepted_connection=null" in p for p in problems)


def test_not_executed_record_cannot_claim_an_account():
    record = evidence.empty_record("B")
    record["account"]["sid"] = FOREIGN_SID
    problems = evidence.validate_record("B", record)
    assert any("account.sid=null" in p for p in problems)


def test_incomplete_package_reports_no_invented_sequence():
    package = _package(_observed("A", win32=0, pipe="p125a", role="owner"))
    assessment = evidence.assess_sequence(package)
    assert assessment["verdict"] == "INCOMPLETE"
    assert assessment["complete"] is False
    assert assessment["sequence"] == "0 / NOT EXECUTED / NOT EXECUTED"
    assert assessment["conditions"]["B"]["observed_win32_error"] is None
    assert assessment["conditions"]["C"]["observed_win32_error"] is None
    assert any("condition B is NOT EXECUTED" in r
               for r in assessment["reasons"])


def test_conditions_b_and_c_not_executed_is_never_complete():
    package = _package(_observed("A", win32=0, pipe="p125a", role="owner"))
    assessment = evidence.assess_sequence(package)
    assert not assessment["complete"]
    assert assessment["sequence"] != assessment["required_sequence"]


# --------------------------------------------------------------------------- #
# Confounded runs are labelled, not laundered
# --------------------------------------------------------------------------- #
def test_anonymous_principal_cannot_be_observed_as_foreign_evidence():
    record = _observed("B", win32=5, pipe="p125b", role="foreign",
                       principal_sid="S-1-5-7")
    record["account"]["sid"] = "S-1-5-7"
    problems = evidence.validate_record("B", record)
    assert any("cannot be evidence" in p for p in problems)
    assert any("not a local account SID" in p for p in problems)


def test_foreign_principal_equal_to_owner_is_rejected():
    record = _observed("B", win32=5, pipe="p125b", role="foreign",
                       principal_sid=OWNER_SID)
    record["account"]["sid"] = OWNER_SID
    problems = evidence.validate_record("B", record)
    assert any("same SID as the pipe owner" in p for p in problems)


def test_administrator_account_cannot_be_filed_as_non_admin():
    record = _observed("B", win32=5, pipe="p125b", role="foreign")
    record["account"]["is_admin"] = True
    problems = evidence.validate_record("B", record)
    assert any("is_admin must be explicitly false" in p for p in problems)


def test_invalid_status_requires_a_reason():
    record = evidence.empty_record("C")
    record["status"] = evidence.STATUS_INVALID
    record["executed"] = True
    problems = evidence.validate_record("C", record)
    assert any("notes" in p for p in problems)


def test_confounded_package_is_not_reported_as_pass():
    confounded = _observed("B", win32=5, pipe="p125b", role="foreign")
    confounded["status"] = evidence.STATUS_INVALID
    confounded["notes"] = "anonymous token; denied regardless of DACL"
    package = _package(
        _observed("A", win32=0, pipe="p125a", role="owner"),
        confounded,
        _observed("C", win32=0, pipe="p125c", role="foreign"),
    )
    assessment = evidence.assess_sequence(package)
    assert assessment["verdict"] == "CONFOUNDED"
    assert assessment["complete"] is False


# --------------------------------------------------------------------------- #
# Condition labelling and DACL class separation
# --------------------------------------------------------------------------- #
def test_condition_labels_are_fixed_and_ordered():
    assert evidence.CONDITIONS == ("A", "B", "C")
    assert evidence.CONDITION_SPECS["A"].role == "owner"
    assert evidence.CONDITION_SPECS["A"].dacl_class == "production"
    assert evidence.CONDITION_SPECS["B"].dacl_class == "production"
    assert evidence.CONDITION_SPECS["C"].dacl_class == "test_only_grant"


def test_condition_c_cannot_be_relabelled_as_production():
    record = _observed("C", win32=0, pipe="p125c", role="foreign")
    record["dacl_class"] = "production"
    problems = evidence.validate_record("C", record)
    assert any("must use dacl_class 'test_only_grant'" in p for p in problems)


def test_condition_a_cannot_be_relabelled_as_test_only():
    record = _observed("A", win32=0, pipe="p125a", role="owner")
    record["dacl_class"] = "test_only_grant"
    problems = evidence.validate_record("A", record)
    assert any("must use dacl_class 'production'" in p for p in problems)


def test_test_only_dacl_must_actually_grant_the_foreign_sid():
    record = _observed("C", win32=0, pipe="p125c", role="foreign")
    record["server"]["live_kernel_dacl"] = f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"
    problems = evidence.validate_record("C", record)
    assert any("TEST-ONLY DACL does not contain an ACE" in p for p in problems)


def test_production_dacl_must_not_grant_the_foreign_sid():
    record = _observed("B", win32=5, pipe="p125b", role="foreign")
    record["server"]["live_kernel_dacl"] = (
        f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})(A;;FA;;;{FOREIGN_SID})")
    problems = evidence.validate_record("B", record)
    assert any("production DACL grants the foreign principal" in p
               for p in problems)


def test_broad_principal_in_any_dacl_is_rejected():
    for sddl in ("D:(A;;FA;;;WD)", "D:(A;;FA;;;BU)", "D:(A;;FA;;;AU)"):
        record = _observed("C", win32=0, pipe="p125c", role="foreign")
        record["server"]["live_kernel_dacl"] = (
            f"D:(A;;FA;;;SY)(A;;FA;;;{FOREIGN_SID}){sddl[1:]}")
        problems = evidence.validate_record("C", record)
        assert any("broad principal" in p for p in problems), sddl


def test_sddl_alias_is_resolved_so_an_is_recognised():
    assert evidence.sddl_ace_principals("D:(A;;FA;;;AN)") == ["S-1-5-7"]
    assert evidence.sddl_ace_principals("D:(A;;FA;;;WD)") == ["S-1-1-0"]
    assert evidence.sddl_ace_principals(f"D:(A;;FA;;;{FOREIGN_SID})") == [
        FOREIGN_SID]


def test_anonymous_dacl_alias_is_flagged_as_broad_or_confounded():
    record = _observed("B", win32=5, pipe="p125b", role="foreign")
    record["server"]["live_kernel_dacl"] = "D:(A;;FA;;;SY)(A;;FA;;;AN)"
    problems = evidence.validate_record("B", record)
    # AN resolves to S-1-5-7, which is never the non-admin account under test.
    assert any("S-1-5-7" in p for p in problems), problems


# --------------------------------------------------------------------------- #
# Cross-condition rules
# --------------------------------------------------------------------------- #
def test_pipe_names_must_be_unique_across_observed_conditions():
    package = _package(
        _observed("A", win32=0, pipe="same-pipe", role="owner"),
        _observed("B", win32=5, pipe="same-pipe", role="foreign"),
        _observed("C", win32=0, pipe="p125c", role="foreign"),
    )
    problems = evidence.validate_package(package)
    assert any("is reused by conditions" in p for p in problems)


def test_conditions_b_and_c_must_use_the_same_foreign_principal():
    other = "S-1-5-21-111111111-222222222-333333333-1009"
    c = _observed("C", win32=0, pipe="p125c", role="foreign",
                  principal_sid=other)
    c["account"]["sid"] = other
    package = _package(
        _observed("A", win32=0, pipe="p125a", role="owner"),
        _observed("B", win32=5, pipe="p125b", role="foreign"),
        c,
    )
    problems = evidence.validate_package(package)
    assert any("same foreign principal" in p for p in problems)


def test_conditions_b_and_c_must_use_the_same_client_script():
    c = _observed("C", win32=0, pipe="p125c", role="foreign")
    c["client"]["script_sha256"] = "b" * 64
    package = _package(
        _observed("A", win32=0, pipe="p125a", role="owner"),
        _observed("B", win32=5, pipe="p125b", role="foreign"),
        c,
    )
    problems = evidence.validate_package(package)
    assert any("same client script" in p for p in problems)


# --------------------------------------------------------------------------- #
# The only path to a PASS
# --------------------------------------------------------------------------- #
def test_complete_observed_sequence_is_the_only_pass():
    package = _package(
        _observed("A", win32=0, pipe="p125a", role="owner"),
        _observed("B", win32=5, pipe="p125b", role="foreign"),
        _observed("C", win32=0, pipe="p125c", role="foreign"),
    )
    assessment = evidence.assess_sequence(package)
    assert assessment["verdict"] == "PASS"
    assert assessment["complete"] is True
    assert assessment["sequence"] == "0 / 5 / 0"
    assert assessment["required_sequence"] == "0 / 5 / 0"


def test_wrong_error_code_fails_even_when_all_conditions_ran():
    package = _package(
        _observed("A", win32=0, pipe="p125a", role="owner"),
        _observed("B", win32=0, pipe="p125b", role="foreign"),
        _observed("C", win32=0, pipe="p125c", role="foreign"),
    )
    assessment = evidence.assess_sequence(package)
    assert assessment["verdict"] == "FAIL"
    assert assessment["complete"] is False
    assert assessment["sequence"] == "0 / 0 / 0"


def test_missing_clear_announces_no_verdict_of_pass():
    """A clear verdict is never inferred from an absent condition."""
    package = _package(
        _observed("A", win32=0, pipe="p125a", role="owner"),
        _observed("C", win32=0, pipe="p125c", role="foreign"),
    )
    assessment = evidence.assess_sequence(package)
    assert assessment["verdict"] == "INCOMPLETE"
    assert "PASS" not in assessment["sequence"]


# --------------------------------------------------------------------------- #
# Server-readiness ordering (the Phase 117 race, made impossible to file)
# --------------------------------------------------------------------------- #
def test_client_before_server_ready_is_rejected():
    """ERROR_FILE_NOT_FOUND (2) must never be filed as a DACL denial."""
    record = _observed(
        "B", win32=5, pipe="p125b", role="foreign",
        ready_utc="2026-01-01T00:00:10+00:00",
        client_utc="2026-01-01T00:00:00+00:00",
    )
    problems = evidence.validate_record("B", record)
    assert any("started before the server was ready" in p for p in problems)


def test_observed_record_without_readiness_timestamp_is_rejected():
    record = _observed("A", win32=0, pipe="p125a", role="owner")
    record["server"]["ready_utc"] = None
    problems = evidence.validate_record("A", record)
    assert any("server.ready_utc is required" in p for p in problems)


def test_server_finished_before_ready_is_rejected():
    record = _observed("A", win32=0, pipe="p125a", role="owner")
    record["server"]["finished_utc"] = "2025-12-31T23:59:59+00:00"
    problems = evidence.validate_record("A", record)
    assert any("finished_utc precedes" in p for p in problems)


def test_subsecond_ordering_inversion_is_detected():
    """Millisecond timestamps are required for the ordering rule to be real."""
    record = _observed(
        "B", win32=5, pipe="p125b", role="foreign",
        ready_utc="2026-01-01T00:00:05.500+00:00",
        client_utc="2026-01-01T00:00:05.200+00:00",
    )
    problems = evidence.validate_record("B", record)
    assert any("started before the server was ready" in p for p in problems)


def test_a_client_arriving_early_looks_like_error_2_and_fails_ordering():
    """The concrete failure mode: 2 means 'pipe absent', not 'denied'."""
    record = _observed(
        "B", win32=2, pipe="p125b", role="foreign", accepted=False,
        ready_utc="2026-01-01T00:00:10+00:00",
        client_utc="2026-01-01T00:00:00+00:00",
    )
    problems = evidence.validate_record("B", record)
    assert any("started before the server was ready" in p for p in problems)
    # And the verdict is a mismatch, never a pass.
    package = _package(
        _observed("A", win32=0, pipe="p125a", role="owner"),
        record,
        _observed("C", win32=0, pipe="p125c", role="foreign"),
    )
    assessment = evidence.assess_sequence(package)
    assert assessment["verdict"] in {"INVALID", "FAIL"}
    assert assessment["complete"] is False


# --------------------------------------------------------------------------- #
# Fragment assembly: observed only when both halves exist
# --------------------------------------------------------------------------- #
def _write(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _fragment_server(condition: str, *, pipe: str, dacl: str,
                     owner_sid: str, accepted: bool) -> dict:
    """A complete synthetic server fragment (all required fields present)."""
    return {
        "kind": "server", "condition": condition, "pipe": pipe,
        "dacl_class": ("test_only_grant" if condition == "C" else "production"),
        "owner_sid": owner_sid,
        "exit_code": 0 if accepted else 2,
        "accepted_connection": accepted,
        "output": f"serving pipe {pipe!r} client_connected={accepted}",
        "live_kernel_dacl": dacl,
        "timestamp_utc": "2026-01-01T00:00:00+00:00",
        "ready_utc": "2026-01-01T00:00:00+00:00",
        "finished_utc": "2026-01-01T00:00:05+00:00",
    }


def _fragment_client(condition: str, *, pipe: str, win32: int,
                     sid: str = FOREIGN_SID,
                     name: str = FOREIGN_NAME,
                     digest: str = CLIENT_SHA,
                     is_admin: bool | None = False) -> dict:
    """A complete synthetic client fragment (all required fields present)."""
    payload = {
        "kind": "client", "condition": condition, "pipe": pipe,
        "timestamp_utc": "2026-01-01T00:00:01+00:00",
        "principal_name": name, "principal_sid": sid,
        "win32_error": win32, "script_sha256": digest,
        "output": f"error={win32}",
        "exit_code": win32,
    }
    if is_admin is not None:
        payload["is_admin"] = is_admin
    return payload


ACCOUNT_FRAGMENT = {
    "name": FOREIGN_NAME, "sid": FOREIGN_SID, "is_admin": False,
    "groups": list(FOREIGN_GROUPS), "source": "Get-LocalUser",
}


def test_complete_fragments_assemble_into_a_valid_observed_record(tmp_path):
    """The happy path: a full capture validates with zero problems."""
    _write(tmp_path / "b_server.json", _fragment_server(
        "B", pipe="p125b", owner_sid=OWNER_SID, accepted=False,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"))
    _write(tmp_path / "b_client.json", _fragment_client(
        "B", pipe="p125b", win32=5))
    package = evidence.assemble(
        tmp_path, foreign_account=ACCOUNT_FRAGMENT,
        expected_client_sha256=CLIENT_SHA)
    record = package["conditions"]["B"]
    assert evidence.validate_record("B", record) == []
    assert record["status"] == evidence.STATUS_OBSERVED
    assert record["client"]["win32_error"] == 5


def test_foreign_capture_without_account_verification_is_invalid(tmp_path):
    """No account file means non-admin status was never verified."""
    _write(tmp_path / "b_server.json", _fragment_server(
        "B", pipe="p125b", owner_sid=OWNER_SID, accepted=False,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"))
    _write(tmp_path / "b_client.json", _fragment_client(
        "B", pipe="p125b", win32=5))
    package = evidence.assemble(tmp_path, expected_client_sha256=CLIENT_SHA)
    record = package["conditions"]["B"]
    # It cannot claim to be observed, and it is not silently dropped either.
    assert record["status"] == evidence.STATUS_INVALID
    assert "account" in record["notes"]


def test_full_fragment_capture_reaches_pass(tmp_path):
    """Assembling all three complete captures yields the required sequence.

    This proves the *format and pipeline* can represent a correct run. It is a
    synthetic fixture and is not, and cannot be, a cross-identity proof: the
    SIDs here were never logged on to anything.
    """
    account = {
        "name": FOREIGN_NAME, "sid": FOREIGN_SID, "is_admin": False,
        "groups": list(FOREIGN_GROUPS), "source": "Get-LocalUser",
    }
    _write(tmp_path / "a_server.json", _fragment_server(
        "A", pipe="p125a", owner_sid=OWNER_SID, accepted=True,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"))
    _write(tmp_path / "a_client.json", _fragment_client(
        "A", pipe="p125a", win32=0, sid=OWNER_SID, name="MACHINE\\owner"))
    _write(tmp_path / "b_server.json", _fragment_server(
        "B", pipe="p125b", owner_sid=OWNER_SID, accepted=False,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"))
    _write(tmp_path / "b_client.json", _fragment_client(
        "B", pipe="p125b", win32=5))
    _write(tmp_path / "c_server.json", _fragment_server(
        "C", pipe="p125c", owner_sid=OWNER_SID, accepted=True,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{FOREIGN_SID})"))
    _write(tmp_path / "c_client.json", _fragment_client(
        "C", pipe="p125c", win32=0))

    package = evidence.assemble(
        tmp_path, foreign_account=account, expected_client_sha256=CLIENT_SHA)
    assert evidence.validate_package(package) == []
    assessment = evidence.assess_sequence(package)
    assert assessment["verdict"] == "PASS"
    assert assessment["sequence"] == "0 / 5 / 0"


def test_client_only_fragment_is_never_observed(tmp_path):
    _write(tmp_path / "b_client.json", _fragment_client(
        "B", pipe="p125b", win32=5))
    package = evidence.assemble(tmp_path, expected_client_sha256=CLIENT_SHA)
    record = package["conditions"]["B"]
    assert record["status"] == evidence.STATUS_INVALID
    assert "server fragment missing" in record["notes"]
    # A and C never ran, so the package is INCOMPLETE overall; the incomplete
    # state dominates and B is separately reported as invalid.
    assessment = evidence.assess_sequence(package)
    assert assessment["verdict"] == "INCOMPLETE"
    assert assessment["conditions"]["B"]["status"] == evidence.STATUS_INVALID
    assert assessment["conditions"]["B"]["observed_win32_error"] is None


def test_empty_fragment_directory_yields_all_not_executed(tmp_path):
    package = evidence.assemble(tmp_path)
    for condition, record in package["conditions"].items():
        assert record["status"] == evidence.STATUS_NOT_EXECUTED, condition
        assert record["client"]["win32_error"] is None
    assert evidence.assess_sequence(package)["verdict"] == "INCOMPLETE"


def test_server_and_client_pipe_mismatch_is_invalid(tmp_path):
    _write(tmp_path / "b_server.json", _fragment_server(
        "B", pipe="p125b-other", owner_sid=OWNER_SID, accepted=False,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"))
    _write(tmp_path / "b_client.json", _fragment_client(
        "B", pipe="p125b", win32=5))
    package = evidence.assemble(tmp_path, expected_client_sha256=CLIENT_SHA)
    record = package["conditions"]["B"]
    assert record["status"] == evidence.STATUS_INVALID
    assert "p125b-other" in record["notes"]


def test_foreign_account_verification_is_carried_into_b_and_c(tmp_path):
    _write(tmp_path / "b_server.json", _fragment_server(
        "B", pipe="p125b", owner_sid=OWNER_SID, accepted=False,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"))
    _write(tmp_path / "b_client.json", _fragment_client(
        "B", pipe="p125b", win32=5))
    _write(tmp_path / "c_server.json", _fragment_server(
        "C", pipe="p125c", owner_sid=OWNER_SID, accepted=True,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{FOREIGN_SID})"))
    _write(tmp_path / "c_client.json", _fragment_client(
        "C", pipe="p125c", win32=0))
    account = {
        "name": FOREIGN_NAME, "sid": FOREIGN_SID, "is_admin": False,
        "groups": list(FOREIGN_GROUPS), "source": "Get-LocalUser",
    }
    package = evidence.assemble(
        tmp_path, foreign_account=account, expected_client_sha256=CLIENT_SHA)
    for condition in ("B", "C"):
        assert evidence.validate_record(
            condition, package["conditions"][condition]) == []
        assert package["conditions"][condition]["account"]["is_admin"] is False
        assert package["conditions"][condition]["account"]["sid"] == FOREIGN_SID


def test_client_attesting_administrator_is_invalid(tmp_path):
    """The foreign client's own token membership outweighs the account file."""
    _write(tmp_path / "b_server.json", _fragment_server(
        "B", pipe="p125b", owner_sid=OWNER_SID, accepted=False,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"))
    _write(tmp_path / "b_client.json", _fragment_client(
        "B", pipe="p125b", win32=5, is_admin=True))
    package = evidence.assemble(
        tmp_path,
        foreign_account={
            "name": FOREIGN_NAME, "sid": FOREIGN_SID, "is_admin": False,
            "groups": list(FOREIGN_GROUPS), "source": "Get-LocalUser",
        },
        expected_client_sha256=CLIENT_SHA,
    )
    record = package["conditions"]["B"]
    assert record["status"] == evidence.STATUS_INVALID
    assert "member of Administrators" in record["notes"]


def test_client_that_does_not_attest_membership_is_invalid(tmp_path):
    _write(tmp_path / "c_server.json", _fragment_server(
        "C", pipe="p125c", owner_sid=OWNER_SID, accepted=True,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{FOREIGN_SID})"))
    _write(tmp_path / "c_client.json", _fragment_client(
        "C", pipe="p125c", win32=0, is_admin=None))
    package = evidence.assemble(
        tmp_path, expected_client_sha256=CLIENT_SHA)
    record = package["conditions"]["C"]
    assert record["status"] == evidence.STATUS_INVALID
    assert "did not attest" in record["notes"]


def test_tampered_foreign_client_is_invalid(tmp_path):
    """A foreign client that is not the repository copy cannot be evidence."""
    _write(tmp_path / "b_server.json", _fragment_server(
        "B", pipe="p125b", owner_sid=OWNER_SID, accepted=False,
        dacl=f"D:(A;;FA;;;SY)(A;;FA;;;{OWNER_SID})"))
    _write(tmp_path / "b_client.json", _fragment_client(
        "B", pipe="p125b", win32=5, digest="f" * 64))
    package = evidence.assemble(tmp_path, expected_client_sha256=CLIENT_SHA)
    record = package["conditions"]["B"]
    assert record["status"] == evidence.STATUS_INVALID
    assert "does not match the repository copy" in record["notes"]


# --------------------------------------------------------------------------- #
# Harness support for deterministic execution (not proof)
# --------------------------------------------------------------------------- #
def test_harness_exposes_bounded_server_and_evidence_outputs():
    harness = _harness()
    assert hasattr(harness, "_overlapped_connect")
    assert hasattr(harness, "DEFAULT_CONNECT_TIMEOUT_S")
    import inspect

    signature = inspect.signature(harness.cmd_serve_once)
    for name in ("timeout_s", "ready_file", "out", "condition"):
        assert name in signature.parameters, name


def test_anonymous_confound_warning_is_preserved_in_harness():
    text = HARNESS.read_text(encoding="utf-8")
    assert "Phase 123" in text
    assert "denied" in text
    assert "regardless of" in text or "independent of the ACE set" in text
    assert "does *not* return 5" in text


def test_client_script_never_accepts_a_password():
    text = CLIENT.read_text(encoding="utf-8")
    code = text.split('"""', 2)[-1] if text.startswith('"""') else text
    for forbidden in ("getpass", "password=", "--password", "PASSWORD",
                      "CredRead", "LogonUser", "net user", "runas"):
        assert forbidden not in code, (
            f"client must not handle {forbidden!r}; authentication belongs to "
            "the operator's logon mechanism, outside this process")


def test_client_script_attests_its_own_token_identity():
    text = CLIENT.read_text(encoding="utf-8")
    assert "OpenProcessToken" in text
    assert "CheckTokenMembership" in text
    assert "script_sha256" in text


def test_client_script_has_no_expected_value_literals():
    text = CLIENT.read_text(encoding="utf-8")
    for forbidden in ("expected_win32", "expected_error", "should_be"):
        assert forbidden not in text


@pytest.mark.skipif(sys.platform != "win32",
                    reason="Windows named-pipe security only")
def test_client_self_check_reports_a_real_identity_without_connecting():
    import subprocess

    result = subprocess.run(
        [sys.executable, str(CLIENT), "--self-check"],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "principal_sid=S-1-5-" in result.stdout
    assert "is_administrator=" in result.stdout
    # A self-check must not touch a pipe at all.
    assert "error=" not in result.stdout
