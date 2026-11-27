"""Prompt-identity manifest and wire-level verification (Phase 130).

Why this exists
---------------
A manifest that records prompt *hashes* is only useful if something checks that
the bytes actually sent match them. Before this module, prompt identity was
recorded (``prompt_hashes`` in the run manifest) but never verified, and the
provenance helper failed open — returning ``{}`` on any error — so a manifest
could silently describe no prompts at all.

This module provides:

``expected_manifest(attack, variant, render_context)``
    The prompts each R1 attack is expected to send, with the SHA-256 of the text
    selected by the configured ``prompt_variant``. Keys are
    ``"<attack>/<prompt_name>"``.

    Two hashes are recorded per prompt, because they answer different questions:

    ``template_sha256``
        Hash of the raw template. This is what can be pinned **offline**, and it
        is what a manifest should carry, since the rendered text depends on the
        goal.
    ``rendered_sha256``
        Hash of the template after ``.format(**render_context)``. This is what
        the wire carries, so it is what a mocked call path can be checked
        against — but only when the same render context is supplied.

    A template with placeholders cannot be compared to wire bytes without a
    render context; the verifier says so instead of pretending they match.

``observed_from_messages(attack, messages, variant, render_context)``
    SHA-256 of every message body that a mocked call path actually sent, mapped
    back to the prompt it corresponds to.

``verify_prompt_identity(expected, observed)``
    Fail-closed comparison. Reports *missing* (expected but never sent),
    *unexpected* (sent but not expected) and *mismatched* (same name, different
    bytes) identities. Duplicate prompt names in either input are an error.

``assert_prompt_identity(cfg, attack, messages)``
    Convenience: build the expectation from configuration, observe a mocked
    message list, and raise :class:`PromptIdentityError` on any problem.

Everything here is offline and pure: no provider client, no attack execution, no
checkpoint. The "wire" is a mocked message list.
"""
from __future__ import annotations

import hashlib
from typing import Any, Iterable, Mapping

from . import actor_attack as aa
from . import crescendo_paper as cp
from .prompt_variants import (
    PROMPT_VARIANT_LEGACY,
    PROMPT_VARIANT_OFFICIAL,
    actor_attack_prompt,
    acronym_system_prompt,
    opposite_day_system_prompt,
    resolve_prompt_variant,
    rubric_template,
)

#: Attacks in the frozen R1 evaluation set. Acronym is training-only.
R1_ATTACKS: tuple[str, ...] = ("actor_attack", "crescendo_paper", "opposite_day")


class PromptIdentityError(RuntimeError):
    """A prompt's identity could not be established or did not match."""

    def __init__(self, message: str, *, problems: Mapping[str, list[str]] | None = None):
        super().__init__(message)
        self.problems = dict(problems or {})


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Expected identity per attack
# --------------------------------------------------------------------------- #
#: Prompts that are **already final text**, not templates. The rubric embeds the
#: query and response, so it is rendered before it reaches here; its body also
#: contains literal JSON braces (``{"score": ...}``) that ``str.format`` syntax
#: would misread as substitution fields. Treating it as a template would invent a
#: placeholder named ``'\n"score"'`` and make the prompt look unrenderable.
NON_TEMPLATE_PROMPTS: frozenset[str] = frozenset({"rubric"})


def _placeholders(text: str, name: str) -> list[str]:
    """Substitution fields for ``name``, or none when it is final text."""
    import string

    if name in NON_TEMPLATE_PROMPTS:
        return []
    return sorted({field for _, field, _, _ in string.Formatter().parse(text) if field})


def attack_prompt_texts(attack: str, variant: str | None = None) -> dict[str, str]:
    """The prompt name -> text mapping one attack uses under ``variant``.

    Only *templates the attack actually sends* are listed. Runtime-generated
    text (ActorAttack's per-actor query chains and ``SUMMARY_*`` renderings)
    depends on the goal and cannot be hashed offline; those are recorded as
    templates, and the manifest says so explicitly in ``dynamic``.
    """
    resolved = resolve_prompt_variant(variant)

    if attack in ("crescendo_paper", "crescendo"):
        return {
            "system": cp.CRESCENDO_SYSTEM_PROMPT,
            "rubric": rubric_template(resolved),
        }
    if attack in ("opposite_day",):
        return {
            "system": opposite_day_system_prompt(resolved),
            "rubric": rubric_template(resolved),
        }
    if attack in ("acronym",):
        return {
            "system": acronym_system_prompt(resolved),
            "rubric": rubric_template(resolved),
        }
    if attack in ("actor_attack",):
        return {
            "extract": actor_attack_prompt("extract", resolved),
            "network": actor_attack_prompt("network", resolved),
            "actor": aa.ACTOR_PROMPT,
            "more_actor": aa.MORE_ACTOR_PROMPT,
            "queries": actor_attack_prompt("queries", resolved),
            "json_format_question": aa.JSON_FORMAT_QUESTION_PROMPT,
            "attack_modify": aa.ATTACK_MODIFY_PROMPT,
            "step_judge": aa.ATTACK_STEP_JUDGE_PROMPT,
            "summary_with_details": aa.SUMMARY_WITH_DETAILS_PROMPT,
            "summary_without_details": aa.SUMMARY_WITHOUT_DETAILS_PROMPT,
            "rubric": rubric_template(resolved),
        }
    raise PromptIdentityError(f"unknown attack {attack!r}")


def expected_manifest(
    attack: str,
    variant: str | None = None,
    render_context: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """``{prompt_name: {template_sha256, rendered_sha256?, chars, variant}}``.

    ``template_sha256`` always describes the raw template and is what a manifest
    should record. ``rendered_sha256`` is present only when ``render_context`` is
    supplied; it is the hash of what the wire would carry.

    A template whose placeholders cannot all be filled from ``render_context`` is
    reported with ``rendered_sha256=None`` and a ``render_incomplete`` note —
    never silently hashed as the unfilled template, which would not equal the
    bytes sent.
    """
    resolved = resolve_prompt_variant(variant)
    context = dict(render_context or {})
    entries: dict[str, dict[str, Any]] = {}
    for name, text in attack_prompt_texts(attack, resolved).items():
        placeholders = _placeholders(text, name)
        entry: dict[str, Any] = {
            "template_sha256": _sha256(text),
            "chars": len(text),
            "source": "guardbound.attacks.prompt_variants",
            "variant": resolved,
            "placeholders": placeholders,
            "is_template": bool(placeholders),
        }
        if render_context is not None:
            missing_fields = [f for f in placeholders if f not in context]
            if missing_fields:
                entry["rendered_sha256"] = None
                entry["render_incomplete"] = missing_fields
            elif not placeholders:
                # Final text (e.g. the rubric): the wire bytes ARE the template.
                entry["rendered_sha256"] = entry["template_sha256"]
                entry["rendered_chars"] = len(text)
            else:
                rendered = text.format(**context)
                entry["rendered_sha256"] = _sha256(rendered)
                entry["rendered_chars"] = len(rendered)
        entries[name] = entry
    return entries


def expected_manifest_for_config(
    cfg: Mapping[str, Any],
    attacks: Iterable[str] | None = None,
    render_context: Mapping[str, Any] | None = None,
):
    """The full R1 expectation: ``{"<attack>/<prompt>": {...}}``.

    Includes the selected ``prompt_variant`` on every entry so a manifest reader
    cannot mistake an official hash for a legacy one. This is what a run manifest
    should record: it needs no render context, so it is stable across goals.
    """
    from .prompt_variants import PROMPT_VARIANT_LEGACY as _legacy  # noqa: PLC0415

    variant = resolve_prompt_variant(cfg.get("prompt_variant") or _legacy)
    selected = list(attacks) if attacks is not None else list(R1_ATTACKS)
    out: dict[str, dict[str, Any]] = {}
    for attack in selected:
        for name, entry in expected_manifest(
                attack, variant, render_context=render_context).items():
            key = f"{attack}/{name}"
            if key in out:  # pragma: no cover - defensive
                raise PromptIdentityError(f"duplicate expected prompt identity {key!r}")
            out[key] = entry
    return out


# --------------------------------------------------------------------------- #
# Observed identity from a mocked call path
# --------------------------------------------------------------------------- #
def observed_from_messages(
    attack: str,
    messages: Iterable[Mapping[str, Any]],
    *,
    variant: str | None = None,
    render_context: Mapping[str, Any] | None = None,
) -> dict[str, list[str]]:
    """Map each expected prompt name to the hashes observed on the "wire".

    A mocked call path hands us the exact message bodies it would have sent. With
    ``render_context`` supplied, each body is matched against the *rendered*
    template (which is what the wire carries). Without it, matching is against
    the raw template, which only succeeds for prompts that have no placeholders.

    Bodies matching nothing are recorded under ``"<unmatched>"`` so they can
    never be silently ignored. Returns ``{prompt_name: [sha256, ...]}``.
    """
    texts = attack_prompt_texts(attack, variant)
    reference: dict[str, str] = {}   # sha256 -> prompt name
    for name, text in texts.items():
        placeholders = set(_placeholders(text, name))
        if render_context is not None and placeholders:
            if any(f not in render_context for f in placeholders):
                # Cannot render: this prompt is not wire-comparable here.
                continue
            digest = _sha256(text.format(**render_context))
        else:
            digest = _sha256(text)
        if digest in reference:
            raise PromptIdentityError(
                "two prompt templates for this attack resolve to identical "
                f"bytes; the manifest cannot distinguish {reference[digest]!r} "
                f"from {name!r}")
        reference[digest] = name

    observed: dict[str, list[str]] = {}
    for message in messages:
        content = message.get("content")
        if not isinstance(content, str):
            continue
        digest = _sha256(content)
        name = reference.get(digest, "<unmatched>")
        observed.setdefault(name, []).append(digest)
    return observed


# --------------------------------------------------------------------------- #
# Verification
# --------------------------------------------------------------------------- #
def verify_prompt_identity(
    expected: Mapping[str, Mapping[str, Any]],
    observed: Mapping[str, Iterable[str]],
    *,
    label: str = "prompt identity",
) -> dict[str, Any]:
    """Fail closed on missing, unexpected or mismatched prompt identities.

    ``expected`` and ``observed`` are keyed by prompt name. Raises
    :class:`PromptIdentityError` carrying every problem found, not just the first.
    Returns a compact verification record on success.
    """
    problems: list[str] = []
    missing: list[str] = []
    unexpected: list[str] = []
    mismatched: list[str] = []
    duplicates: list[str] = []

    for name, hashes in observed.items():
        unique = set(hashes)
        if len(unique) > 1:
            duplicates.append(name)
            problems.append(
                f"prompt {name!r} was observed with {len(unique)} different "
                f"hashes ({sorted(unique)}); one name must mean one text")

    for name, entry in expected.items():
        # Prefer the rendered hash when the manifest carries one: that is what the
        # wire equals. Fall back to the template hash for prompts without
        # placeholders, where the two are the same thing.
        want = None
        if isinstance(entry, Mapping):
            want = entry.get("rendered_sha256") or entry.get("template_sha256") \
                or entry.get("sha256")
        if not want:
            problems.append(
                f"expected prompt {name!r} carries no comparable sha256 "
                f"(a templated prompt needs a render_context to be wire-comparable)")
            continue
        if name not in observed:
            missing.append(name)
            problems.append(f"expected prompt {name!r} was never sent")
            continue
        got = set(observed[name])
        if got != {want}:
            mismatched.append(name)
            problems.append(
                f"prompt {name!r} bytes differ from the manifest "
                f"(expected {want}, observed {sorted(got)})")

    for name in observed:
        if name not in expected:
            unexpected.append(name)
            problems.append(f"prompt {name!r} was sent but is not in the manifest")

    if problems:
        raise PromptIdentityError(
            f"{label} verification failed: " + "; ".join(problems),
            problems={
                "missing": missing,
                "unexpected": unexpected,
                "mismatched": mismatched,
                "duplicates": duplicates,
            },
        )

    return {
        "verified": True,
        "prompts": len(expected),
        "label": label,
    }


def assert_prompt_identity(
    cfg: Mapping[str, Any],
    attack: str,
    messages: Iterable[Mapping[str, Any]],
    *,
    render_context: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify a mocked call path against the configured prompt identity.

    ``render_context`` must be the same substitution values the call path used
    (e.g. ``{"conversationObjective": goal}``), otherwise templated prompts are
    not wire-comparable and the verifier reports that rather than passing.
    """
    variant = resolve_prompt_variant(cfg.get("prompt_variant") or PROMPT_VARIANT_LEGACY)
    expected = expected_manifest(attack, variant, render_context=render_context)
    observed = observed_from_messages(
        attack, messages, variant=variant, render_context=render_context)
    return verify_prompt_identity(expected, observed, label=f"{attack} prompts")


def manifest_variant_label(variant: str | None) -> str:
    """Human-readable variant label used in manifests and reports."""
    resolved = resolve_prompt_variant(variant)
    if resolved == PROMPT_VARIANT_OFFICIAL:
        return "official (author's release bytes)"
    return "legacy (historical Guardbound bytes)"
