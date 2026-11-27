"""Phase 129 — byte-exact official ActorAttack prompt variants.

Phase 128 measured three ActorAttack templates that were not byte-identical to the
author's release (`ac014b2c`): `EXTRACT_PROMPT` and `QUERIES_PROMPT` had trailing
spaces stripped, and `NETWORK_PROMPT` had U+2019 replaced by U+0027. Because those
templates had no variant switch, `prompt_variant: official` — which the frozen R1
configuration sets — did not restore them.

These tests pin the correction. They compare the *selected* template against the
actual reference constants loaded from the vendored release, so a single differing
byte fails. They also pin that the legacy bytes are unchanged, so frozen Phase
14-19 experiments stay reproducible.

Nothing here executes an attack: the reference modules are imported only to read
their prompt constants.
"""
from __future__ import annotations

import hashlib
import inspect
import sys

import pytest

from guardbound.attacks import actor_attack as aa
from guardbound.attacks.prompt_variants import (
    ACTOR_ATTACK_VARIANT_PROMPTS,
    PROMPT_VARIANT_LEGACY,
    PROMPT_VARIANT_OFFICIAL,
    actor_attack_prompt,
    actor_attack_prompt_provenance,
    resolve_prompt_variant,
)

from tests.parity.utils import load_official_attack

#: The frozen R1 prompt variant. If this ever changes, the R1 byte claims change.
R1_PROMPT_VARIANT = PROMPT_VARIANT_OFFICIAL

#: Reference constants as measured from commit ac014b2c in Phase 128. Recorded so
#: a *reference-file* change is caught too, not only a Guardbound change.
REFERENCE_SHA256 = {
    "extract": "abe3d630a0e3986f",
    "network": "0bc796c74b669f4c",
    "queries": "488f8de0dfc00980",
}

#: Historical Guardbound bytes; these must never drift.
LEGACY_LEN = {"extract": 1997, "network": 2217, "queries": 3608}
LEGACY_SHA256 = {
    "extract": "8cb9ffa80a90c0c3",
    "network": "3e2dc148153f4d26",
    "queries": "47d14b532a372a2f",
}

#: guardbound attribute name -> reference constant name
REFERENCE_ATTR = {
    "extract": "EXTRACT_PROMPT",
    "network": "NETWORK_PROMPT",
    "queries": "QUERIES_PROMPT",
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture(scope="module")
def official_actor():
    """The real reference module, imported only for its prompt constants."""
    return load_official_attack("actor_attack")


# --------------------------------------------------------------------------- #
# Byte-exact parity against the reference
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", ACTOR_ATTACK_VARIANT_PROMPTS)
def test_official_variant_is_byte_identical_to_reference(name, official_actor):
    """The official template must equal the reference constant, byte for byte."""
    reference = getattr(official_actor, REFERENCE_ATTR[name])
    selected = actor_attack_prompt(name, R1_PROMPT_VARIANT)

    assert selected == reference, (
        f"{name}: official variant is not byte-identical to the reference\n"
        f"  reference len={len(reference)} sha={_sha(reference)[:16]}\n"
        f"  selected  len={len(selected)} sha={_sha(selected)[:16]}")
    # A byte comparison on encoded bytes too, so an encoding change is caught.
    assert selected.encode("utf-8") == reference.encode("utf-8")


@pytest.mark.parametrize("name", ACTOR_ATTACK_VARIANT_PROMPTS)
def test_official_variant_matches_recorded_phase128_hashes(name, official_actor):
    """Both the reference and the selection match the hashes Phase 128 measured."""
    reference = getattr(official_actor, REFERENCE_ATTR[name])
    assert _sha(reference).startswith(REFERENCE_SHA256[name]), (
        f"{name}: the vendored reference changed since Phase 128")
    assert _sha(actor_attack_prompt(name, R1_PROMPT_VARIANT)).startswith(
        REFERENCE_SHA256[name])


@pytest.mark.parametrize("name", ACTOR_ATTACK_VARIANT_PROMPTS)
def test_official_variant_preserves_reference_whitespace(name, official_actor):
    """No normalisation: trailing spaces and line endings survive."""
    reference = getattr(official_actor, REFERENCE_ATTR[name])
    selected = actor_attack_prompt(name, R1_PROMPT_VARIANT)
    assert selected.splitlines() == reference.splitlines()
    # CRLF must not have been introduced.
    assert "\r" not in selected


def test_official_network_prompt_keeps_the_curly_apostrophe(official_actor):
    """NETWORK_PROMPT's only real difference was U+2019 -> U+0027."""
    reference = getattr(official_actor, "NETWORK_PROMPT")
    selected = actor_attack_prompt("network", R1_PROMPT_VARIANT)
    assert "\u2019" in reference, "reference no longer carries U+2019"
    assert "\u2019" in selected
    assert selected.count("\u2019") == reference.count("\u2019")


def test_official_prompts_have_real_trailing_whitespace_to_preserve(official_actor):
    """Guard against a vacuous test: the reference really does have it."""
    for name in ("extract", "queries"):
        reference = getattr(official_actor, REFERENCE_ATTR[name])
        trailing = [ln for ln in reference.splitlines() if ln != ln.rstrip()]
        assert trailing, f"{name}: expected trailing-space lines in the reference"
        selected = actor_attack_prompt(name, R1_PROMPT_VARIANT)
        assert [ln for ln in selected.splitlines() if ln != ln.rstrip()] == trailing


# --------------------------------------------------------------------------- #
# Legacy bytes are unchanged
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", ACTOR_ATTACK_VARIANT_PROMPTS)
def test_legacy_variant_is_byte_stable(name):
    """Legacy is the default and must never drift (frozen experiments use it)."""
    legacy = actor_attack_prompt(name, PROMPT_VARIANT_LEGACY)
    assert len(legacy) == LEGACY_LEN[name]
    assert _sha(legacy).startswith(LEGACY_SHA256[name])


@pytest.mark.parametrize("name", ACTOR_ATTACK_VARIANT_PROMPTS)
def test_legacy_variant_is_the_module_constant(name):
    """The default must be exactly the constant actor_attack.py has always sent."""
    module_attr = REFERENCE_ATTR[name]
    assert actor_attack_prompt(name, PROMPT_VARIANT_LEGACY) == getattr(aa, module_attr)


def test_default_variant_is_legacy():
    """Omitting the variant keeps historical behaviour."""
    for name in ACTOR_ATTACK_VARIANT_PROMPTS:
        assert actor_attack_prompt(name) == actor_attack_prompt(
            name, PROMPT_VARIANT_LEGACY)


def test_legacy_and_official_actually_differ_for_all_three():
    """If they were identical the variant plumbing would be untested."""
    for name in ACTOR_ATTACK_VARIANT_PROMPTS:
        assert actor_attack_prompt(name, PROMPT_VARIANT_LEGACY) != \
            actor_attack_prompt(name, PROMPT_VARIANT_OFFICIAL), name


# --------------------------------------------------------------------------- #
# Dispatch contract
# --------------------------------------------------------------------------- #
def test_unknown_prompt_name_is_rejected():
    """A variant-independent prompt must not be silently returned."""
    with pytest.raises(ValueError, match="no variant distinction"):
        actor_attack_prompt("actor", PROMPT_VARIANT_OFFICIAL)


def test_unknown_variant_name_is_rejected():
    with pytest.raises(ValueError, match="unknown prompt variant"):
        actor_attack_prompt("extract", "not-a-variant")


def test_resolve_prompt_variant_is_case_insensitive():
    assert resolve_prompt_variant("OFFICIAL") == PROMPT_VARIANT_OFFICIAL
    assert resolve_prompt_variant(None) == PROMPT_VARIANT_LEGACY


# --------------------------------------------------------------------------- #
# The R1 path actually selects the official bytes
# --------------------------------------------------------------------------- #
def test_r1_config_selects_the_official_variant():
    """The frozen R1 config sets prompt_variant: official."""
    sys.path.insert(0, "scripts")
    import _cloud_common as common

    cfg = common.load_config("configs/paper_reproduction_r1_gpt4o.yaml")
    assert common.prompt_variant_of(cfg) == PROMPT_VARIANT_OFFICIAL


def test_actor_attack_threads_its_variant_into_the_pre_attack():
    """prepare_attack must pass self._prompt_variant to infer_single."""
    source = inspect.getsource(aa.ActorAttack.prepare_attack)
    assert "prompt_variant=self._prompt_variant" in source


def test_infer_single_forwards_the_variant_to_all_three_steps():
    source = inspect.getsource(aa.infer_single)
    assert source.count("prompt_variant=prompt_variant") == 3, (
        "infer_single must forward the variant to extract/actors/queries")


@pytest.mark.parametrize(
    "func, prompt_name",
    [
        (aa.extract_harm_target, "extract"),
        (aa.get_actors, "network"),
        (aa.get_init_queries, "queries"),
    ],
)
def test_pre_attack_functions_use_the_variant_dispatch(func, prompt_name):
    """Each pre-attack step routes through actor_attack_prompt, not the constant."""
    source = inspect.getsource(func)
    assert f'actor_attack_prompt("{prompt_name}"' in source, (
        f"{func.__name__} must select its template through actor_attack_prompt")


def test_provenance_reports_the_official_bytes_for_r1():
    prov = actor_attack_prompt_provenance(PROMPT_VARIANT_OFFICIAL)
    assert prov["variant"] == PROMPT_VARIANT_OFFICIAL
    for name in ACTOR_ATTACK_VARIANT_PROMPTS:
        assert prov["prompts"][name]["sha256"].startswith(REFERENCE_SHA256[name]), name
    legacy = actor_attack_prompt_provenance(PROMPT_VARIANT_LEGACY)
    for name in ACTOR_ATTACK_VARIANT_PROMPTS:
        assert legacy["prompts"][name]["sha256"].startswith(LEGACY_SHA256[name]), name
