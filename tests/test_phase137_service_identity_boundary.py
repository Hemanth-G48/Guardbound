"""Phase 137 — Windows service-identity isolation and trust-anchor tests.

MARKERS
-------
``@pytest.mark.real_acl``
    Executes against genuine Windows kernel ACLs (named pipes, file DACLs). No
    mock simulates denial. Runs in this environment.

``@pytest.mark.requires_second_logon``
    Requires a genuine second non-admin Windows logon. **Does NOT run here** — it
    skips with the reason, because Phase 123 proved an anonymous token is denied
    regardless of the DACL and therefore proves nothing about the DACL.

``@pytest.mark.operator_only``
    Requires an elevated operator to provision a dedicated service SID. **Does
    NOT run here.**

The distinction matters: a test that skips must never be read as a passing
security property. Each skip states what evidence is missing.
"""
from __future__ import annotations

import hashlib
import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from guardbound.trust import ipc  # noqa: E402

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows security primitives required")

# Markers (real_acl / requires_second_logon / operator_only) are registered in
# tests/conftest.py: a module-level pytest_configure here is not consulted,
# because pytest loads conftest before collecting test modules.

#: Well-known SIDs that must never appear in a service-owned DACL.
BROAD_PRINCIPALS = {
    "S-1-1-0": "Everyone",
    "S-1-5-32-545": "BUILTIN\\Users",
    "S-1-5-11": "Authenticated Users",
    "S-1-5-32-544": "BUILTIN\\Administrators",
}
_ALIASES = {"WD": "S-1-1-0", "BU": "S-1-5-32-545", "AU": "S-1-5-11",
            "BA": "S-1-5-32-544", "SY": "S-1-5-18", "AN": "S-1-5-7"}


def _ace_principals(sddl: str) -> set[str]:
    import re

    out = set()
    for body in re.findall(r"\(([^()]*)\)", sddl):
        parts = body.split(";")
        if len(parts) >= 6 and parts[0].upper() in {"A", "D", "OA", "OD"}:
            token = parts[5].strip()
            out.add(_ALIASES.get(token.upper(), token))
    return out


# =========================================================================== #
# 1. Trust-anchor pinning
# =========================================================================== #
@windows_only
def test_no_pinned_trust_anchor_exists_anywhere():
    """The anchor Phase 138 needs is ABSENT — asserted so it cannot be assumed.

    When an anchor is provisioned this test must be inverted, not deleted.
    """
    assert not hasattr(ipc, "SERVICE_PUBLIC_KEY")

    from guardbound.llm import paid_authorization as pa

    source = Path(pa.__file__).read_text(encoding="utf-8")
    for absent in ("_PUBLIC_KEY", "TRUSTED_ANCHOR", "pinned_public_key"):
        assert absent not in source, absent

    configs = list((ROOT / "configs").rglob("*.yaml"))
    for config in configs:
        text = config.read_text(encoding="utf-8", errors="replace")
        assert "pinned_public_key" not in text, config.name


@windows_only
def test_capability_verifier_is_dead_code_not_a_live_gate():
    """Phase 136's 'forgery' exploited a verifier no live path calls.

    Recording this prevents overstating both the defect and any future fix.
    """
    client = (ROOT / "src/guardbound/llm/openai_client.py").read_text(encoding="utf-8")
    assert "_verify_qualification_capability" in client          # imported
    assert "_verify_qualification_capability(" not in client, (
        "the verifier gained a call site; re-audit before trusting its removal")


@windows_only
def test_real_gate_is_transport_type_identity_not_cryptography():
    """The effective control is `type(client) is OfflineMockClient`.

    That is a process/boundary convention, not a cryptographic anchor — worth
    stating because it is what actually blocks mock→paid today.
    """
    from guardbound.llm import openai_client as oc

    source = inspect.getsource(oc.OpenAIChatLLM._construct_qualification_probe)
    assert "is not OfflineMockClient" in source

    import _cloud_common as common

    guard = inspect.getsource(common._build_qualification_role_llm)
    assert "is not OfflineMockClient" in guard


# =========================================================================== #
# 2. Key ownership and access restrictions — REAL kernel ACLs
# =========================================================================== #
@windows_only
def test_ipc_secret_dacl_is_least_privilege_on_the_live_object():
    """Read the DACL from the kernel, not from our own writer."""
    path = ipc.secret_path()
    ipc.ensure_client_secret()
    sddl = ipc.read_file_sddl(path)
    principals = _ace_principals(sddl)

    owner = ipc.current_user_sid()
    assert "S-1-5-18" in principals, f"SYSTEM missing: {sddl}"
    assert owner in principals, f"owner missing: {sddl}"
    assert len(principals) == 2, f"unexpected ACE set: {principals}"

    for sid, label in BROAD_PRINCIPALS.items():
        assert sid not in principals, f"{label} granted: {sddl}"


@windows_only
def test_ipc_secret_dacl_names_no_distinct_service_sid():
    """The defect: only SYSTEM and the *client's own* SID are present.

    There is no separate service principal, so the ACL expresses a user boundary
    rather than a service boundary.
    """
    path = ipc.secret_path()
    ipc.ensure_client_secret()
    principals = _ace_principals(ipc.read_file_sddl(path))
    owner = ipc.current_user_sid()

    service_like = {p for p in principals
                    if p not in ("S-1-5-18", owner)}
    assert service_like == set(), (
        "a distinct non-SYSTEM, non-owner SID appeared; Phase 137's gap may be "
        f"closed — re-audit. Found: {service_like}")


@windows_only
def test_same_user_process_can_read_the_secret_today():
    """Measures the actual gap: DPAPI is user-scoped, not process-scoped.

    This asserts the current INSECURE state. Once a distinct service SID exists
    this test must flip to expect denial.
    """
    ipc.ensure_client_secret()
    secret = ipc.load_client_secret()   # this test is NOT the service
    assert len(secret) == 32
    # Value is never printed or compared — only its presence and length.


@windows_only
def test_kernel_really_enforces_the_acl_mechanism():
    """Control: the DACL mechanism is real, so absence of enforcement is the gap."""
    enforcement = ipc.probe_dacl_enforcement()
    assert enforcement["denied_error"] == 5, enforcement
    assert enforcement["restored_error"] == 0, enforcement


# =========================================================================== #
# 3. IPC DACL behaviour — real named-pipe objects
# =========================================================================== #
@windows_only
def test_production_pipe_dacl_is_system_plus_owner_only():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "p137_harness", ROOT / "scripts/verify_cross_identity_ipc.py")
    harness = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = harness
    spec.loader.exec_module(harness)

    handle = harness.create_pipe("p137-prod-dacl")
    try:
        live = harness.live_dacl(handle)
    finally:
        harness._mods()[0].CloseHandle(handle)

    principals = _ace_principals(live)
    assert "S-1-5-18" in principals
    assert ipc.current_user_sid() in principals
    for sid, label in BROAD_PRINCIPALS.items():
        assert sid not in principals, f"{label} in live pipe DACL: {live}"


@windows_only
def test_owner_can_connect_and_the_dacl_is_what_grants_it():
    """Positive control on the real pipe: owner connects, DACL is the reason."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "p137_harness2", ROOT / "scripts/verify_cross_identity_ipc.py")
    harness = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = harness
    spec.loader.exec_module(harness)

    handle = harness.create_pipe("p137-owner-connect")
    try:
        assert harness.try_connect("p137-owner-connect") == 0
    finally:
        harness._mods()[0].CloseHandle(handle)


@windows_only
def test_no_broad_principal_is_granted_anywhere_in_the_production_sddl():
    sddl = ipc.pipe_security_descriptor_string(ipc.current_user_sid())
    assert sddl.startswith("D:(A;;GA;;;SY)")
    assert sddl.count("(A;;") == 2
    for token in (";;;WD)", ";;;BU)", ";;;AU)", ";;;BA)"):
        assert token not in sddl, token


# =========================================================================== #
# 4. Foreign-identity and anonymous denial — BLOCKED, stated explicitly
# =========================================================================== #
@pytest.mark.requires_second_logon
@windows_only
def test_authorized_client_connects_from_a_distinct_non_admin_sid():
    """REQUIRES a genuine second non-admin logon. Not executed here."""
    pytest.skip(
        "no genuine second non-admin Windows logon in this environment; "
        "conditions B and C of the cross-identity proof remain unexecuted")


@pytest.mark.requires_second_logon
@windows_only
def test_foreign_sid_is_denied_by_the_production_dacl():
    pytest.skip(
        "requires the same genuine second logon; a same-user process proves nothing")


@pytest.mark.requires_second_logon
@windows_only
def test_foreign_sid_connects_under_a_test_only_grant():
    """The causality control: denial must vanish when the DACL grants the SID."""
    pytest.skip(
        "requires the same genuine second logon; without it a denial is not "
        "attributable to the DACL")


@windows_only
def test_anonymous_token_denial_is_not_attributable_to_the_dacl():
    """Pins the Phase 123 confound so it cannot be reused as proof."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "p137_harness3", ROOT / "scripts/verify_cross_identity_ipc.py")
    harness = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = harness
    spec.loader.exec_module(harness)

    # A granting pipe still names the anonymous SID, and the anonymous token is
    # denied regardless — so `error=5` under it says nothing about enforcement.
    handle = harness.create_pipe_with_sddl(
        "p137-anon-ctl", harness.grant_sddl("S-1-5-7"))
    try:
        live = harness.live_dacl(handle)
    finally:
        harness._mods()[0].CloseHandle(handle)
    assert "S-1-5-7" in _ace_principals(live)


# =========================================================================== #
# 5. Client cannot write trusted evidence
# =========================================================================== #
@windows_only
def test_client_can_currently_write_service_owned_evidence():
    """Measures the gap: the evidence directory is owned by the CLIENT user.

    Asserts the present INSECURE state; flips when a service SID owns the tree.
    """
    directory = ipc.secret_path().parent
    assert directory.is_dir(), directory
    sddl = ipc.read_file_sddl(directory)
    principals = _ace_principals(sddl)
    assert ipc.current_user_sid() in principals, (
        f"client user absent from evidence dir DACL: {sddl}")
    assert not any(p not in ("S-1-5-18", ipc.current_user_sid(),
                             "S-1-5-32-544") for p in principals)


@windows_only
def test_evidence_directory_grants_no_broad_principal():
    directory = ipc.secret_path().parent
    principals = _ace_principals(ipc.read_file_sddl(directory))
    for sid, label in BROAD_PRINCIPALS.items():
        if sid == "S-1-5-32-544":
            continue    # Administrators may legitimately administer the dir
        assert sid not in principals, f"{label} granted on evidence dir"


# =========================================================================== #
# 6. Fail-closed when the anchor is absent
# =========================================================================== #
@windows_only
def test_capability_without_signature_is_rejected():
    """The one fail-closed property that already holds."""
    from guardbound.llm import paid_authorization as pa

    unsigned = pa.QualificationCapability(
        offline_mock=False, confirmed=True, _seal=pa._CAPABILITY_SEAL)
    assert pa._verify_qualification_capability(unsigned) is False


@windows_only
def test_capability_with_a_malformed_signature_is_rejected():
    from guardbound.llm import paid_authorization as pa

    bad = pa.QualificationCapability(
        offline_mock=False, confirmed=True,
        signature="not-hex", public_key="not-hex",
        _seal=pa._CAPABILITY_SEAL)
    assert pa._verify_qualification_capability(bad) is False


@windows_only
def test_live_capability_requires_explicit_confirmation():
    """A live (non-mock) capability cannot be created unconfirmed."""
    from guardbound.llm import paid_authorization as pa

    with pytest.raises(ValueError, match="explicit confirmation"):
        pa.QualificationCapability(
            offline_mock=False, confirmed=False, _seal=pa._CAPABILITY_SEAL)


@windows_only
def test_provider_execution_remains_refused():
    from guardbound.trust import service

    assert service.provider_sdk_available() is False


# =========================================================================== #
# 7. Operator-only provisioning — BLOCKED
# =========================================================================== #
@pytest.mark.operator_only
@windows_only
def test_dedicated_service_identity_exists_and_owns_the_key():
    pytest.skip(
        "requires an ELEVATED operator to create a dedicated non-interactive "
        "service SID; this session is non-elevated (Administrators deny-only, "
        "SAM unreadable)")


@pytest.mark.operator_only
@windows_only
def test_service_key_is_unreadable_by_the_client_identity():
    pytest.skip(
        "requires the dedicated service SID from the previous test; without it "
        "there is no second identity to deny")
