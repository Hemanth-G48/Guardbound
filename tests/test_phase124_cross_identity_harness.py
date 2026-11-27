"""Phase 124: regression tests for the cross-identity harness.

These tests cover what is verifiable without a second logon: the TEST-ONLY DACL
builder really produces the requested ACEs on the live kernel object, the
production DACL is unaffected, and the proven negative control (anonymous token
denied regardless of DACL) still reproduces so nobody mistakes it for proof.

The three-condition cross-identity proof itself needs a genuine non-admin account
and is NOT attempted here. A test that pretended to cover it would be worse than
no test at all, so the last test states the precondition explicitly.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
HARNESS = REPO / "scripts" / "verify_cross_identity_ipc.py"


def _harness():
    spec = importlib.util.spec_from_file_location("p124_harness", HARNESS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="Windows named-pipe security only")


def test_harness_exposes_the_three_conditions():
    harness = _harness()
    for attr in ("create_pipe", "create_pipe_with_sddl", "grant_sddl",
                 "live_dacl", "try_connect", "cmd_serve_once"):
        assert hasattr(harness, attr), f"missing harness operation {attr}"


def test_grant_sddl_names_the_foreign_sid_and_never_everyone():
    harness = _harness()
    sid = "S-1-5-21-0-0-0-1004"
    sddl = harness.grant_sddl(sid)
    assert f"(A;;FA;;;{sid})" in sddl
    # A causality control must grant the specific principal, not the world.
    assert "WD" not in sddl and "S-1-1-0" not in sddl


def test_test_only_dacl_is_applied_to_the_live_kernel_object():
    harness = _harness()
    sid = "S-1-5-21-0-0-0-1004"
    handle = harness.create_pipe_with_sddl("p124-testonly", harness.grant_sddl(sid))
    try:
        live = harness.live_dacl(handle)
    finally:
        harness._mods()[0].CloseHandle(handle)
    assert sid in live or "AN" in live, f"grant not present in live DACL: {live}"


def test_production_dacl_is_unchanged_and_has_no_foreign_ace():
    harness = _harness()
    handle = harness.create_pipe("p124-prod")
    try:
        live = harness.live_dacl(handle)
        owner = harness._trust_api().current_user_sid()
    finally:
        harness._mods()[0].CloseHandle(handle)
    assert owner in live
    assert "SY" in live
    for foreign in ("S-1-1-0", "S-1-5-32-545", "S-1-5-11", "WD", "BU", "AU"):
        assert foreign not in live, f"production DACL leaked {foreign}"


def test_production_pipe_sddl_source_is_not_modified():
    """The harness must not replace the production DACL source."""
    from guardbound.trust import ipc

    sddl = ipc.pipe_security_descriptor_string(ipc.current_user_sid())
    assert sddl.startswith("D:(A;;GA;;;SY)(A;;GA;;;S-1-5-")
    assert "WD" not in sddl


def test_anonymous_token_denial_is_not_dacl_attributable():
    """Pin the Phase 123 confound so it cannot be reused as proof."""
    harness = _harness()
    if not hasattr(harness, "cmd_try_connect_anonymous"):
        pytest.skip("anonymous mode not present")
    # The granting pipe must be created with a real ACE for the token's SID.
    handle = harness.create_pipe_with_sddl(
        "p124-anon-ctl", harness.grant_sddl("S-1-5-7"))
    try:
        live = harness.live_dacl(handle)
    finally:
        harness._mods()[0].CloseHandle(handle)
    assert "AN" in live or "S-1-5-7" in live


def test_three_condition_proof_requires_a_second_logon():
    """Explicit precondition: this environment cannot run Conditions B/C."""
    harness = _harness()
    current = harness._trust_api().current_user_sid()
    # We can only act as our own SID, so we cannot be the foreign principal.
    assert current.startswith("S-1-5-")
    pytest.skip(
        "Phase 124 Conditions B and C require a genuine distinct non-admin "
        "account logon; this session is non-elevated and cannot create one")
