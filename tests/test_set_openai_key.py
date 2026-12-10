"""set_openai_key.ps1: key validation and the no-leak guarantee.

The script cannot be unit-tested in-process (it is PowerShell), so these tests
exercise it as a subprocess, which is also how it will actually be used. They
never write a real credential: every value used is an obviously fake dummy, and
each test that writes to User scope clears it afterwards.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "set_openai_key.ps1"

pytestmark = pytest.mark.skipif(
    os.name != "nt" or shutil.which("powershell") is None,
    reason="PowerShell is required to exercise the key-setup script",
)

DUMMY_KEY = "sk-proj-DUMMY1234567890abcdefghijklmnop"


def run_script(args: list[str], stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=180,
    )


@pytest.fixture(autouse=True)
def _clean_user_scope():
    """Leave no dummy value behind, whatever a test does."""
    yield
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", str(SCRIPT), "-Clear"],
        capture_output=True, text=True, timeout=120,
    )


def test_script_exists_and_parses():
    """A syntax error would make the script silently useless."""
    assert SCRIPT.exists()
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"$e=$null;$t=$null;"
         f"[System.Management.Automation.Language.Parser]::ParseFile("
         f"'{SCRIPT}',[ref]$t,[ref]$e)|Out-Null;"
         f"if($e.Count -gt 0){{$e[0].Message;exit 1}}else{{exit 0}}"],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_script_contains_no_non_ascii():
    """PowerShell 5.1 reads BOM-less UTF-8 as ANSI, so a stray em dash breaks it.

    This is a real regression that occurred while writing the script: a single
    U+2014 made the whole file fail to parse.
    """
    raw = SCRIPT.read_bytes()
    offenders = [(i, b) for i, b in enumerate(raw) if b > 127]
    assert not offenders, (
        f"{len(offenders)} non-ASCII byte(s) at offsets "
        f"{[o[0] for o in offenders[:10]]}"
    )


def test_valid_key_is_stored_in_process_scope():
    result = run_script(["-Scope", "Process"], stdin=DUMMY_KEY + "\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Saved" in result.stdout


def test_output_never_contains_the_key():
    """The masked preview must not reconstruct the secret."""
    result = run_script(["-Scope", "Process"], stdin=DUMMY_KEY + "\n")
    combined = result.stdout + result.stderr
    assert DUMMY_KEY not in combined
    # The middle of the key must not appear either.
    assert DUMMY_KEY[8:20] not in combined
    assert "sk-proj..." in combined


def test_key_without_prefix_is_rejected():
    result = run_script(["-Scope", "Process"], stdin="AKIAIOSFODNN7EXAMPLE123456\n")
    assert result.returncode == 1
    assert "does not start with 'sk-'" in result.stdout
    assert "Nothing was saved" in result.stdout


def test_truncated_key_is_rejected():
    result = run_script(["-Scope", "Process"], stdin="sk-short\n")
    assert result.returncode == 1
    assert "truncated" in result.stdout


def test_key_with_embedded_whitespace_is_rejected():
    """A wrapped paste is the most common way a key arrives corrupted."""
    result = run_script(["-Scope", "Process"], stdin="sk-proj-abc def1234567890\n")
    assert result.returncode == 1
    assert "whitespace" in result.stdout


def test_empty_input_is_rejected():
    result = run_script(["-Scope", "Process"], stdin="\n")
    assert result.returncode == 1
    assert "No key was provided" in result.stdout


def test_user_scope_persists_and_clears():
    """Round-trip: write to User scope, read the registry, then clear."""
    set_result = run_script(["-Scope", "User"], stdin=DUMMY_KEY + "\n")
    assert set_result.returncode == 0, set_result.stdout + set_result.stderr

    read_back = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetEnvironmentVariable('OPENAI_API_KEY','User')"],
        capture_output=True, text=True, timeout=120,
    )
    assert read_back.stdout.strip() == DUMMY_KEY

    clear_result = run_script(["-Clear"])
    assert clear_result.returncode == 0
    assert "Cleared" in clear_result.stdout

    after = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetEnvironmentVariable('OPENAI_API_KEY','User')"],
        capture_output=True, text=True, timeout=120,
    )
    assert after.stdout.strip() == ""


def test_clear_is_idempotent():
    run_script(["-Clear"])
    second = run_script(["-Clear"])
    assert second.returncode == 0
    assert "nothing to clear" in second.stdout.lower()
