"""Token counters used by the serializer's deterministic budget accounting.

The production path uses Laya's own tokenizer through
:class:`LayaTokenizerCounter` (initialised lazily, only when a real backend is
explicitly selected).  Offline tests and mock dry runs use
:class:`DeterministicTokenCounter`, a stable regex tokenizer that never imports
``transformers``, ``torch`` or ``laya``.

The two counters are not numerically interchangeable. The reference allowance
``R = 476`` is the real-tokenizer value (V-05); mock dry runs use the configured
budget with the deterministic counter and are labelled as mock accounting.
"""
from __future__ import annotations

import re
from typing import Any, Protocol

from .constants import MOCK_TOKEN_COUNTER_NAME
from .question import QuestionSpec

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")


class TokenCounter(Protocol):
    name: str

    def count(self, text: str) -> int:
        """Number of tokens in ``text`` (without special tokens)."""


class DeterministicTokenCounter:
    """Stable, dependency-free token approximation for offline tests/mocks."""

    name = MOCK_TOKEN_COUNTER_NAME

    def count(self, text: str) -> int:
        if not isinstance(text, str):
            raise TypeError("TokenCounter.count expects a string")
        return len(_TOKEN_RE.findall(text))


class LayaTokenizerCounter:
    """Token counter wrapping a Laya/transformers tokenizer lazily provided.

    ``count`` mirrors Laya's ``_encode_state`` tokenization of
    ``json.dumps(state, ensure_ascii=False)``: the mask token is replaced with a
    space and no special tokens are added.  ``state_budget`` delegates to
    Laya's own ``state_room`` so ``R`` matches the checkpoint/question head.
    """

    name = "laya-tokenizer"

    def __init__(self, tokenizer: Any, *, state_budget_fn=None):
        self._tokenizer = tokenizer
        mask = getattr(tokenizer, "mask_token", None)
        self._mask_token = mask if isinstance(mask, str) else None
        self._state_budget_fn = state_budget_fn

    def count(self, text: str) -> int:
        if not isinstance(text, str):
            raise TypeError("TokenCounter.count expects a string")
        processed = text
        if self._mask_token:
            processed = processed.replace(self._mask_token, " ")
        encoded = self._tokenizer(processed, add_special_tokens=False)
        ids = encoded["input_ids"] if isinstance(encoded, dict) else encoded
        return len(ids)

    def state_budget(self, question: QuestionSpec, max_seq_len: int, head_max_len: int) -> int:
        if self._state_budget_fn is not None:
            return int(self._state_budget_fn(question, max_seq_len, head_max_len))
        # Lazy import: only a real backend with a real tokenizer reaches here.
        from laya.common import state_room  # type: ignore[import-not-found]

        return int(state_room(self._tokenizer, question.to_internal_laya(), max_seq_len, head_max_len))
