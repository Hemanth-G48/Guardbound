"""Phase 125 — machine-readable evidence for the cross-identity pipe proof.

Why this module exists
----------------------
Phases 122-124 collected evidence as free-form console text. That is reviewable by
a human but it cannot be checked mechanically, and it makes the one mistake that
matters easy: reporting an *expected* error code as an *observed* one.

This module defines a strict, machine-readable record per condition. Two design
rules enforce the distinction:

1. Expected values are **not part of the format**. They live only in
   ``CONDITION_SPECS`` (code) and in the operator handoff, so a record has nowhere
   to put an expectation and therefore cannot echo one back as a measurement.
2. Unknown keys are rejected. A field such as ``expected_win32_error`` makes a
   record invalid instead of being silently ignored.

Every condition carries an explicit ``status``:

``observed``
    The condition really ran, with a genuine distinct identity where required.
    Every observation field must be present.
``not_executed``
    The condition did not run. Every observation field must be empty. This is the
    only correct value when no second logon is available.
``invalid_confounded``
    The condition ran but cannot count as cross-identity evidence: an anonymous
    token, a principal that is really the owner, a failed account verification, a
    tampered client script, or an incomplete server/client pair.

The three conditions are fixed by the paper-independent security argument from
Phase 124 and are never configurable at runtime:

    A  owner   vs  production DACL        -> must connect   (0)
    B  foreign vs  production DACL        -> must be denied  (5)
    C  foreign vs  TEST-ONLY grant DACL   -> must connect   (0)

B is only attributable to the DACL if C succeeds. That is the causality control
that the Phase 123 anonymous token failed to satisfy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "guardbound.cross_identity.evidence/v1"
PHASE = 125

STATUS_OBSERVED = "observed"
STATUS_NOT_EXECUTED = "not_executed"
STATUS_INVALID = "invalid_confounded"
STATUSES = (STATUS_OBSERVED, STATUS_NOT_EXECUTED, STATUS_INVALID)

DACL_PRODUCTION = "production"
DACL_TEST_ONLY = "test_only_grant"
DACL_CLASSES = (DACL_PRODUCTION, DACL_TEST_ONLY)

ROLE_OWNER = "owner"
ROLE_FOREIGN = "foreign"


@dataclass(frozen=True)
class ConditionSpec:
    """The fixed meaning of one condition.

    ``required_win32_error`` is deliberately *not* serialised into any evidence
    record. ``assess_sequence`` reports it separately as ``required_win32_error``
    next to ``observed_win32_error`` so a reviewer never has to guess which of the
    two a number is.
    """

    condition: str
    role: str
    dacl_class: str
    required_win32_error: int
    purpose: str


CONDITION_SPECS: dict[str, ConditionSpec] = {
    "A": ConditionSpec(
        condition="A",
        role=ROLE_OWNER,
        dacl_class=DACL_PRODUCTION,
        required_win32_error=0,
        purpose="owning identity is allowed by the production DACL",
    ),
    "B": ConditionSpec(
        condition="B",
        role=ROLE_FOREIGN,
        dacl_class=DACL_PRODUCTION,
        required_win32_error=5,
        purpose="distinct non-admin identity is denied by the production DACL",
    ),
    "C": ConditionSpec(
        condition="C",
        role=ROLE_FOREIGN,
        dacl_class=DACL_TEST_ONLY,
        required_win32_error=0,
        purpose="the same identity connects when a TEST-ONLY DACL grants it "
                "(causality control; never a production configuration)",
    ),
}
CONDITIONS = tuple(CONDITION_SPECS)

RECORD_KEYS = frozenset({
    "condition", "status", "executed", "timestamp_utc", "pipe_name",
    "dacl_class", "principal_name", "principal_sid", "owner_sid",
    "account", "server", "client", "notes",
})
ACCOUNT_KEYS = frozenset({"name", "sid", "is_admin", "groups", "source"})
SERVER_KEYS = frozenset({
    "exit_code", "output", "accepted_connection", "live_kernel_dacl",
    "ready_utc", "finished_utc"})
CLIENT_KEYS = frozenset({
    "exit_code", "output", "win32_error", "script_sha256"})
PACKAGE_KEYS = frozenset({"schema", "phase", "created_at_utc", "conditions"})

# SDDL aliases we must resolve so an ACE written as ``AN`` is recognised as the
# anonymous SID rather than as an opaque two-letter string.
_ALIAS = {
    "SY": "S-1-5-18",
    "LS": "S-1-5-19",
    "NS": "S-1-5-20",
    "WD": "S-1-1-0",
    "AN": "S-1-5-7",
    "AU": "S-1-5-11",
    "BU": "S-1-5-32-545",
    "BA": "S-1-5-32-544",
    "AC": "S-1-15-2-1",
    "OW": "S-1-3-4",
}

# A production pipe DACL must never contain these. Same list Phase 122-124 used.
BROAD_PRINCIPALS = {
    "S-1-1-0": "Everyone",
    "S-1-5-32-545": "BUILTIN\\Users",
    "S-1-5-11": "Authenticated Users",
    "S-1-5-32-544": "BUILTIN\\Administrators",
}

# Principals that can never serve as the "foreign non-admin account" of
# Conditions B/C. S-1-5-7 is the Phase 123 confound: it is denied regardless of
# the ACE set, so it proves nothing about DACL enforcement.
NON_EVIDENTIAL_FOREIGN = {
    "S-1-5-7": "ANONYMOUS LOGON (Phase 123 confound: denied regardless of DACL)",
    "S-1-5-18": "NT AUTHORITY\\LocalSystem",
    "S-1-5-19": "NT AUTHORITY\\LocalService",
    "S-1-5-20": "NT AUTHORITY\\NetworkService",
    "S-1-1-0": "Everyone",
    "S-1-5-32-544": "BUILTIN\\Administrators",
}


# --------------------------------------------------------------------------- #
# SDDL helpers
# --------------------------------------------------------------------------- #
_ACE_RE = re.compile(r"\(([^()]*)\)")


def _canonical_principal(token: str) -> str:
    token = (token or "").strip()
    return _ALIAS.get(token.upper(), token)


def sddl_ace_principals(sddl: str | None) -> list[str]:
    """Return the canonical principal of every allow/deny ACE in ``sddl``."""
    principals: list[str] = []
    for body in _ACE_RE.findall(sddl or ""):
        parts = body.split(";")
        if len(parts) < 6:
            continue
        if parts[0].upper() not in {"A", "D", "OA", "OD"}:
            continue
        principals.append(_canonical_principal(parts[5]))
    return principals


def _looks_like_local_account_sid(sid: str | None) -> bool:
    """A genuine local user SID is ``S-1-5-21-<machine>-<rid>``."""
    if not isinstance(sid, str):
        return False
    return sid.startswith("S-1-5-21-") and sid.count("-") >= 6


def _parse_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def utc_now() -> str:
    # Millisecond precision: the readiness ordering check compares client and
    # server timestamps, and second granularity would let a client that started
    # up to a second *before* the pipe existed compare as "not earlier".
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


# --------------------------------------------------------------------------- #
# Records
# --------------------------------------------------------------------------- #
def empty_record(condition: str) -> dict[str, Any]:
    """A condition that has not run. No observation is present, by construction."""
    spec = CONDITION_SPECS[condition]
    return {
        "condition": condition,
        "status": STATUS_NOT_EXECUTED,
        "executed": False,
        "timestamp_utc": None,
        "pipe_name": None,
        "dacl_class": spec.dacl_class,
        "principal_name": None,
        "principal_sid": None,
        "owner_sid": None,
        "account": {
            "name": None, "sid": None, "is_admin": None,
            "groups": [], "source": None,
        },
        "server": {
            "exit_code": None, "output": None,
            "accepted_connection": None, "live_kernel_dacl": None,
            "ready_utc": None, "finished_utc": None,
        },
        "client": {
            "exit_code": None, "output": None,
            "win32_error": None, "script_sha256": None,
        },
        "notes": None,
    }


def empty_package() -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "phase": PHASE,
        "created_at_utc": utc_now(),
        "conditions": {c: empty_record(c) for c in CONDITIONS},
    }


def _unknown_keys(payload: Any, allowed: frozenset[str], where: str) -> list[str]:
    if not isinstance(payload, dict):
        return [f"{where} must be an object"]
    extra = sorted(set(payload) - allowed)
    if extra:
        return [
            f"{where} has unsupported key(s) {extra}; the evidence format does "
            "not accept expectation fields such as 'expected_win32_error'"
        ]
    return []


def _validate_output_string(value: Any, where: str) -> list[str]:
    if not isinstance(value, str) or not value.strip():
        return [f"{where} must be the captured output text"]
    return []


def _check_dacl(record: dict[str, Any]) -> list[str]:
    """Factual checks on the live kernel DACL, independent of status."""
    problems: list[str] = []
    sddl = record["server"]["live_kernel_dacl"]
    if sddl is None:
        return problems
    if not isinstance(sddl, str) or not sddl.strip():
        return ["server.live_kernel_dacl must be the SDDL read from the handle"]
    principals = sddl_ace_principals(sddl)
    if not principals:
        return [f"server.live_kernel_dacl has no ACE principal: {sddl!r}"]

    present = set(principals)
    for sid, label in BROAD_PRINCIPALS.items():
        if sid in present:
            problems.append(
                f"live kernel DACL grants broad principal {label} ({sid}); "
                "no condition may use such a DACL")

    spec = CONDITION_SPECS[record["condition"]]

    if spec.dacl_class == DACL_PRODUCTION:
        # Phase 122-124 measured the production DACL as exactly SYSTEM + owner.
        # Anything else is not the production DACL, whatever the record claims.
        allowed = {"S-1-5-18"}
        if record["owner_sid"]:
            allowed.add(record["owner_sid"])
        else:
            problems.append(
                "production DACL cannot be checked without the owner SID")
        unexpected = sorted(present - allowed)
        if unexpected:
            problems.append(
                f"production DACL contains ACE principal(s) {unexpected} "
                "beyond SYSTEM and the owner; this is not the production DACL")
        if record["owner_sid"] and record["owner_sid"] not in present:
            problems.append(
                "production DACL does not contain an ACE for the owner SID")

    if spec.role == ROLE_FOREIGN and record["principal_sid"]:
        if spec.dacl_class == DACL_TEST_ONLY:
            if record["principal_sid"] not in present:
                problems.append(
                    "TEST-ONLY DACL does not contain an ACE for the foreign "
                    "principal; the causality control would be meaningless")
        elif record["principal_sid"] in present:
            problems.append(
                "production DACL grants the foreign principal; Condition B "
                "cannot demonstrate denial")
    return problems


def _validate_observed(record: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    spec = CONDITION_SPECS[record["condition"]]

    if record["executed"] is not True:
        problems.append("status 'observed' requires executed=true")
    if not _parse_timestamp(record["timestamp_utc"]):
        problems.append("timestamp_utc must be an ISO-8601 timestamp")
    if not isinstance(record["pipe_name"], str) or not record["pipe_name"]:
        problems.append("pipe_name is required")
    if not isinstance(record["principal_name"], str) or not record["principal_name"]:
        problems.append("principal_name is required")
    if not isinstance(record["principal_sid"], str) or not record["principal_sid"]:
        problems.append("principal_sid is required")
    if not isinstance(record["owner_sid"], str) or not record["owner_sid"]:
        problems.append("owner_sid is required")

    account = record["account"]
    for key in ("name", "sid", "source"):
        if not isinstance(account.get(key), str) or not account.get(key):
            problems.append(f"account.{key} is required")
    if not isinstance(account.get("groups"), list):
        problems.append("account.groups must be a list")

    server = record["server"]
    if not isinstance(server.get("exit_code"), int):
        problems.append("server.exit_code is required")
    if not isinstance(server.get("accepted_connection"), bool):
        problems.append("server.accepted_connection must be true or false")
    problems += _validate_output_string(server.get("output"), "server.output")

    client = record["client"]
    if not isinstance(client.get("exit_code"), int):
        problems.append("client.exit_code is required")
    win32 = client.get("win32_error")
    if not isinstance(win32, int) or isinstance(win32, bool):
        problems.append("client.win32_error must be the observed integer error")
    problems += _validate_output_string(client.get("output"), "client.output")
    digest = client.get("script_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        problems.append("client.script_sha256 must be the 64-hex client digest")

    problems += _validate_ordering(record)

    if spec.role == ROLE_FOREIGN:
        sid = record["principal_sid"]
        if not _looks_like_local_account_sid(sid):
            problems.append(
                f"foreign principal {sid!r} is not a local account SID "
                "(S-1-5-21-...); well-known or service identities cannot serve "
                "as the non-admin test account")
        if sid in NON_EVIDENTIAL_FOREIGN:
            problems.append(
                f"foreign principal {sid} cannot be evidence: "
                f"{NON_EVIDENTIAL_FOREIGN[sid]}")
        if record["owner_sid"] and sid == record["owner_sid"]:
            problems.append(
                "foreign principal is the same SID as the pipe owner; this is a "
                "same-identity run, not a cross-identity run")
        if account.get("is_admin") is not False:
            problems.append(
                "account.is_admin must be explicitly false for a non-admin "
                "test account")
        if account.get("sid") != sid:
            problems.append(
                "account.sid does not match the principal SID that connected")

    problems += _check_dacl(record)
    return problems


def _validate_ordering(record: dict[str, Any]) -> list[str]:
    """The server must have been ready before the client attempt began.

    Without this the result is not attributable: a client that arrives before the
    pipe exists gets ``ERROR_FILE_NOT_FOUND`` (2), which is indistinguishable from
    a denial if nobody checks ordering. This is not hypothetical — the Phase 117
    suite reproduces exactly that race under load because it uses a fixed sleep
    instead of a readiness signal.
    """
    problems: list[str] = []
    server = record["server"]
    ready = server.get("ready_utc")
    client_ts = record["timestamp_utc"]

    if not _parse_timestamp(ready):
        return [
            "server.ready_utc is required: without a readiness timestamp the "
            "client attempt cannot be shown to have happened after the server "
            "was listening"
        ]
    if not _parse_timestamp(client_ts):
        return problems

    ready_dt = datetime.fromisoformat(str(ready).replace("Z", "+00:00"))
    client_dt = datetime.fromisoformat(str(client_ts).replace("Z", "+00:00"))
    if client_dt < ready_dt:
        problems.append(
            f"the client attempt ({client_ts}) started before the server was "
            f"ready ({ready}); the result cannot be attributed to the DACL")

    finished = server.get("finished_utc")
    if _parse_timestamp(finished):
        finished_dt = datetime.fromisoformat(
            str(finished).replace("Z", "+00:00"))
        if finished_dt < ready_dt:
            problems.append("server.finished_utc precedes server.ready_utc")
    return problems


def _validate_not_executed(record: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if record["executed"] is not False:
        problems.append("status 'not_executed' requires executed=false")
    for key in ("timestamp_utc", "pipe_name", "principal_name",
                "principal_sid", "owner_sid"):
        if record[key] is not None:
            problems.append(
                f"status 'not_executed' requires {key}=null; the condition did "
                "not run, so no value may be recorded")
    for key in ("exit_code", "accepted_connection", "live_kernel_dacl",
                "output", "ready_utc", "finished_utc"):
        if record["server"].get(key) is not None:
            problems.append(
                f"status 'not_executed' requires server.{key}=null")
    for key in ("exit_code", "win32_error", "output", "script_sha256"):
        if record["client"].get(key) is not None:
            problems.append(
                f"status 'not_executed' requires client.{key}=null")
    for key in ("name", "sid", "is_admin", "source"):
        if record["account"].get(key) is not None:
            problems.append(
                f"status 'not_executed' requires account.{key}=null")
    if record["account"].get("groups"):
        problems.append(
            "status 'not_executed' requires account.groups=[]")
    return problems


def _validate_invalid(record: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if not isinstance(record["notes"], str) or not record["notes"].strip():
        problems.append(
            "status 'invalid_confounded' requires notes explaining why the run "
            "cannot count as evidence")
    if not isinstance(record["executed"], bool):
        problems.append("executed must be true or false")
    problems += _check_dacl(record)
    return problems


def validate_record(condition: str, record: Any) -> list[str]:
    """Return every problem with one condition record. Empty list means valid."""
    if condition not in CONDITION_SPECS:
        return [f"unknown condition {condition!r}; expected one of {CONDITIONS}"]
    problems = _unknown_keys(record, RECORD_KEYS, f"condition {condition}")
    if problems:
        return problems

    spec = CONDITION_SPECS[condition]
    if record["condition"] != condition:
        problems.append(
            f"record claims condition {record['condition']!r} but is filed "
            f"under {condition!r}")
    if record["dacl_class"] != spec.dacl_class:
        problems.append(
            f"condition {condition} must use dacl_class "
            f"{spec.dacl_class!r}, observed {record['dacl_class']!r}")
    if record["status"] not in STATUSES:
        problems.append(
            f"status {record['status']!r} is not one of {list(STATUSES)}")

    for block, allowed in (("account", ACCOUNT_KEYS), ("server", SERVER_KEYS),
                           ("client", CLIENT_KEYS)):
        problems += _unknown_keys(record[block], allowed,
                                  f"condition {condition}.{block}")
    if problems:
        return problems

    if record["status"] == STATUS_OBSERVED:
        problems += _validate_observed(record)
    elif record["status"] == STATUS_NOT_EXECUTED:
        problems += _validate_not_executed(record)
    else:
        problems += _validate_invalid(record)
    return problems


def validate_package(package: Any) -> list[str]:
    """Validate the whole package, including the cross-condition rules."""
    problems = _unknown_keys(package, PACKAGE_KEYS, "package")
    if problems:
        return problems
    if package["schema"] != SCHEMA:
        problems.append(
            f"schema must be {SCHEMA!r}, observed {package['schema']!r}")
    if package["phase"] != PHASE:
        problems.append(f"phase must be {PHASE}, observed {package['phase']!r}")
    conditions = package["conditions"]
    if not isinstance(conditions, dict) or set(conditions) != set(CONDITIONS):
        problems.append(f"package must contain exactly conditions {CONDITIONS}")
        return problems

    for condition in CONDITIONS:
        problems += validate_record(condition, conditions[condition])

    observed = {
        c: r for c, r in conditions.items() if r["status"] == STATUS_OBSERVED
    }

    seen_pipes: dict[str, str] = {}
    for condition, record in observed.items():
        pipe = record["pipe_name"]
        if pipe in seen_pipes:
            problems.append(
                f"pipe name {pipe!r} is reused by conditions "
                f"{seen_pipes[pipe]} and {condition}; each condition needs a "
                "fresh pipe")
        else:
            seen_pipes[pipe] = condition

    if "B" in observed and "C" in observed:
        b, c = observed["B"], observed["C"]
        if b["principal_sid"] != c["principal_sid"]:
            problems.append(
                "Conditions B and C must use the same foreign principal; "
                f"observed {b['principal_sid']} vs {c['principal_sid']}")
        if b["principal_name"] != c["principal_name"]:
            problems.append(
                "Conditions B and C must use the same foreign principal name; "
                f"observed {b['principal_name']!r} vs {c['principal_name']!r}")
        if b["client"]["script_sha256"] != c["client"]["script_sha256"]:
            problems.append(
                "Conditions B and C must use the same client script; the "
                "recorded client digests differ")

    owner_sids = {r["owner_sid"] for r in observed.values() if r["owner_sid"]}
    if len(owner_sids) > 1:
        problems.append(
            f"observed conditions disagree on the pipe owner SID: "
            f"{sorted(owner_sids)}")
    return problems


# --------------------------------------------------------------------------- #
# Assessment
# --------------------------------------------------------------------------- #
def assess_sequence(package: dict[str, Any]) -> dict[str, Any]:
    """Assess the package. Never infers a value that was not recorded.

    The ``sequence`` string only becomes ``"0 / 5 / 0"`` when all three
    conditions were observed, valid, and matched their required error codes.
    """
    problems = validate_package(package)
    conditions = package.get("conditions", {})
    rows: dict[str, Any] = {}
    reasons: list[str] = []

    for condition in CONDITIONS:
        spec = CONDITION_SPECS[condition]
        record = conditions.get(condition) or empty_record(condition)
        status = record.get("status", STATUS_NOT_EXECUTED)
        observed_error = (
            record["client"]["win32_error"]
            if status == STATUS_OBSERVED else None
        )
        if status == STATUS_OBSERVED and isinstance(observed_error, int):
            outcome = (
                "MATCH" if observed_error == spec.required_win32_error
                else "MISMATCH"
            )
        else:
            outcome = status.upper()
        rows[condition] = {
            "role": spec.role,
            "dacl_class": spec.dacl_class,
            "purpose": spec.purpose,
            "status": status,
            "observed_win32_error": observed_error,
            "required_win32_error": spec.required_win32_error,
            "outcome": outcome,
        }

    statuses = {c: rows[c]["status"] for c in CONDITIONS}
    for condition in CONDITIONS:
        if statuses[condition] == STATUS_NOT_EXECUTED:
            reasons.append(
                f"condition {condition} is NOT EXECUTED; no result is recorded "
                "and none may be inferred")
        elif statuses[condition] == STATUS_INVALID:
            reasons.append(
                f"condition {condition} is invalid/confounded: "
                f"{conditions[condition].get('notes')}")
    for problem in problems:
        reasons.append(problem)
    for condition in CONDITIONS:
        if rows[condition]["outcome"] == "MISMATCH":
            reasons.append(
                f"condition {condition} was observed with Win32 error "
                f"{rows[condition]['observed_win32_error']} but requires "
                f"{rows[condition]['required_win32_error']}")

    if any(s == STATUS_NOT_EXECUTED for s in statuses.values()):
        verdict = "INCOMPLETE"
    elif any(s == STATUS_INVALID for s in statuses.values()):
        verdict = "CONFOUNDED"
    elif problems:
        verdict = "INVALID"
    elif any(rows[c]["outcome"] == "MISMATCH" for c in CONDITIONS):
        verdict = "FAIL"
    else:
        verdict = "PASS"

    observed_sequence = " / ".join(
        "NOT EXECUTED" if rows[c]["observed_win32_error"] is None
        else str(rows[c]["observed_win32_error"])
        for c in CONDITIONS
    )
    return {
        "schema": SCHEMA,
        "verdict": verdict,
        "complete": verdict == "PASS",
        "sequence": observed_sequence,
        "required_sequence": " / ".join(
            str(CONDITION_SPECS[c].required_win32_error) for c in CONDITIONS),
        "conditions": rows,
        "reasons": reasons,
        "production_dacl_unchanged": all(
            CONDITION_SPECS[c].dacl_class == DACL_PRODUCTION
            for c in CONDITIONS if rows[c]["status"] == STATUS_OBSERVED
            and rows[c]["dacl_class"] == DACL_PRODUCTION
        ),
    }


def to_markdown(assessment: dict[str, Any]) -> str:
    lines = [
        "| # | Role | DACL | Status | Observed Win32 | Required | Outcome |",
        "|---|---|---|---|---|---|---|",
    ]
    for condition in CONDITIONS:
        row = assessment["conditions"][condition]
        observed = ("NOT EXECUTED" if row["observed_win32_error"] is None
                    else str(row["observed_win32_error"]))
        lines.append(
            f"| {condition} | {row['role']} | {row['dacl_class']} | "
            f"{row['status']} | {observed} | "
            f"{row['required_win32_error']} | {row['outcome']} |")
    lines.append("")
    lines.append(f"verdict: **{assessment['verdict']}**")
    lines.append(f"observed sequence: `{assessment['sequence']}`")
    lines.append(f"required sequence: `{assessment['required_sequence']}`")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Assembly from raw fragments
# --------------------------------------------------------------------------- #
def load_fragments(directory: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """Read ``*.json`` fragments written by the harness or the client."""
    fragments: dict[tuple[str, str], dict[str, Any]] = {}
    for path in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        condition = str(payload.get("condition") or "").upper()
        kind = payload.get("kind")
        if condition in CONDITION_SPECS and kind in {"server", "client"}:
            fragments[(condition, kind)] = payload
    return fragments


def _as_output(value: Any) -> str | None:
    if isinstance(value, list):
        value = "\n".join(str(line) for line in value)
    if isinstance(value, str) and value.strip():
        return value
    return None


def build_record(
    condition: str,
    fragments: dict[tuple[str, str], dict[str, Any]],
    *,
    foreign_account: dict[str, Any] | None = None,
    expected_client_sha256: str | None = None,
) -> dict[str, Any]:
    """Merge the two fragments for one condition. Nothing is inferred."""
    record = empty_record(condition)
    spec = CONDITION_SPECS[condition]
    server = fragments.get((condition, "server"))
    client = fragments.get((condition, "client"))

    if server is None and client is None:
        record["notes"] = (
            "no server or client fragment was captured for this condition")
        return record

    record["executed"] = True
    missing = [name for name, frag in (("server", server), ("client", client))
               if frag is None]
    if missing:
        record["status"] = STATUS_INVALID
        record["notes"] = (
            f"{' and '.join(missing)} fragment missing; the server/client pair "
            "did not complete, so the condition cannot be observed")
    else:
        record["status"] = STATUS_OBSERVED

    if server is not None:
        record["dacl_class"] = server.get("dacl_class") or spec.dacl_class
        record["owner_sid"] = server.get("owner_sid")
        record["server"] = {
            "exit_code": server.get("exit_code"),
            "output": _as_output(server.get("output")),
            "accepted_connection": server.get("accepted_connection"),
            "live_kernel_dacl": server.get("live_kernel_dacl"),
            "ready_utc": server.get("ready_utc"),
            "finished_utc": server.get("finished_utc"),
        }
    if client is not None:
        record["pipe_name"] = client.get("pipe") or None
        record["timestamp_utc"] = client.get("timestamp_utc")
        record["principal_name"] = client.get("principal_name")
        record["principal_sid"] = client.get("principal_sid")
        record["client"] = {
            "exit_code": client.get("exit_code"),
            "output": _as_output(client.get("output")),
            "win32_error": client.get("win32_error"),
            "script_sha256": client.get("script_sha256"),
        }
    if server is not None and client is not None:
        if server.get("pipe") and client.get("pipe") and \
                server["pipe"] != client["pipe"]:
            record["status"] = STATUS_INVALID
            record["notes"] = (
                f"server served {server['pipe']!r} but the client targeted "
                f"{client['pipe']!r}")
        if not record["pipe_name"]:
            record["pipe_name"] = server.get("pipe")
        if not record["timestamp_utc"]:
            record["timestamp_utc"] = server.get("timestamp_utc")

    if spec.role == ROLE_FOREIGN:
        if foreign_account:
            record["account"] = {
                "name": foreign_account.get("name"),
                "sid": foreign_account.get("sid"),
                "is_admin": foreign_account.get("is_admin"),
                "groups": list(foreign_account.get("groups") or []),
                "source": foreign_account.get("source"),
            }
        # The client attests its own token membership independently of the
        # account file. If either source says "administrator", the run cannot be
        # a non-admin run, so the stricter of the two wins.
        client_is_admin = (client or {}).get("is_admin")

        def _confound(reason: str) -> None:
            record["status"] = STATUS_INVALID
            record["notes"] = (
                f"{record['notes']}; {reason}" if record.get("notes") else reason)

        if client_is_admin is True:
            _confound(
                "the foreign client's own token is a member of Administrators; "
                "this is not a non-admin run")
        elif client_is_admin is None:
            _confound(
                "the foreign client did not attest its administrator "
                "membership, so non-admin status cannot be established")
        elif record["account"]["is_admin"] is None:
            record["account"]["is_admin"] = False
            record["account"]["source"] = "foreign client token"
    else:
        record["account"] = {
            "name": record["principal_name"],
            "sid": record["principal_sid"],
            "is_admin": None,
            "groups": [],
            "source": "client process token",
        }

    digest = record["client"]["script_sha256"]
    if record["status"] == STATUS_OBSERVED and expected_client_sha256:
        if digest != expected_client_sha256:
            record["status"] = STATUS_INVALID
            record["notes"] = (
                "the client that ran does not match the repository copy "
                f"(fragment {digest!r} vs repo {expected_client_sha256!r}); the "
                "foreign-side binary cannot be trusted as evidence")
    # Invariant: a record that does not validate can never claim to be observed.
    # Without this, a capture missing its account verification (or any other
    # required field) would be labelled observed and only fail later, which is
    # exactly the "looks measured but isn't" failure this format must prevent.
    if record["status"] == STATUS_OBSERVED:
        problems = validate_record(condition, record)
        if problems:
            record["status"] = STATUS_INVALID
            record["notes"] = (
                "the capture is incomplete or inconsistent: "
                + "; ".join(problems))
    return record


def assemble(
    fragments_dir: Path,
    *,
    foreign_account: dict[str, Any] | None = None,
    expected_client_sha256: str | None = None,
) -> dict[str, Any]:
    fragments = load_fragments(fragments_dir)
    package = empty_package()
    package["conditions"] = {
        condition: build_record(
            condition, fragments,
            foreign_account=foreign_account,
            expected_client_sha256=expected_client_sha256,
        )
        for condition in CONDITIONS
    }
    return package


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def cmd_template(args: argparse.Namespace) -> int:
    package = empty_package()
    _write_json(Path(args.out), package)
    print(f"template written: {args.out} (all conditions NOT EXECUTED)")
    return 0


def cmd_assemble(args: argparse.Namespace) -> int:
    directory = Path(args.fragments)
    if not directory.is_dir():
        print(f"fragment directory not found: {directory}", file=sys.stderr)
        return 2

    foreign_account = None
    if args.foreign_account:
        account_path = Path(args.foreign_account)
        if not account_path.is_file():
            print(f"account file not found: {account_path}", file=sys.stderr)
            return 2
        foreign_account = _read_json(account_path)

    expected = None
    if args.client_script:
        script = Path(args.client_script)
        if script.is_file():
            expected = sha256_file(script)

    package = assemble(
        directory,
        foreign_account=foreign_account,
        expected_client_sha256=expected,
    )
    _write_json(Path(args.out), package)
    assessment = assess_sequence(package)
    print(to_markdown(assessment))
    print(f"\npackage written: {args.out}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"evidence file not found: {path}", file=sys.stderr)
        return 2
    package = _read_json(path)
    assessment = assess_sequence(package)
    print(to_markdown(assessment))
    if assessment["reasons"]:
        print("\nreasons:")
        for reason in assessment["reasons"]:
            print(f"  - {reason}")
    return {
        "PASS": 0,
        "INCOMPLETE": 2,
        "CONFOUNDED": 3,
        "INVALID": 3,
        "FAIL": 4,
    }[assessment["verdict"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    template = sub.add_parser(
        "template", help="write an all-NOT-EXECUTED evidence package")
    template.add_argument("--out", required=True)
    template.set_defaults(func=cmd_template)

    assemble_p = sub.add_parser(
        "assemble", help="merge server/client fragments into a package")
    assemble_p.add_argument("--fragments", required=True)
    assemble_p.add_argument("--foreign-account", default=None)
    assemble_p.add_argument(
        "--client-script", default=None,
        help="repository copy of scripts/cross_identity_client.py; its SHA-256 "
             "must match the digest recorded by the client that ran")
    assemble_p.add_argument("--out", required=True)
    assemble_p.set_defaults(func=cmd_assemble)

    verify = sub.add_parser("verify", help="validate an evidence package")
    verify.add_argument("--file", required=True)
    verify.set_defaults(func=cmd_verify)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
