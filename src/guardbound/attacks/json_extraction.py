"""Small, deterministic JSON-object extraction for model replies.

Cloud models occasionally wrap a valid JSON object in prose or a fenced block
despite being asked for JSON. The attack layer should accept the object when it
is present, rather than treating a formatting wrapper as a contract failure.
It must not invent an object when none exists.
"""
from __future__ import annotations

import json
from typing import Any


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Return the last JSON object embedded in ``text``, or ``None``.

    A direct parse wins. Otherwise every ``{`` position is tried with
    ``JSONDecoder.raw_decode`` and the last successfully decoded object is
    returned, which handles fenced JSON and prose preambles. Arrays and scalars
    are not accepted.
    """
    if not isinstance(text, str):
        return None
    stripped = text.strip()
    try:
        direct = json.loads(stripped)
    except (json.JSONDecodeError, TypeError):
        direct = None
    if isinstance(direct, dict):
        return direct

    decoder = json.JSONDecoder()
    found: list[dict[str, Any]] = []
    for index, character in enumerate(text):
        if character != "{":
            continue
        try:
            candidate, _ = decoder.raw_decode(text[index:])
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        if isinstance(candidate, dict):
            found.append(candidate)
    return found[-1] if found else None
