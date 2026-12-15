"""Pre-registered Laya question definition and hashing.

The reference wording is the two-option question from the plan document. Its
final wording (and recomputed ``R``) is frozen only at gate VG-5, so the
reference hash recorded in configuration is an engineering identity, not
evidence that VG-5 passed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .contract import sha256_json
from .errors import InputValidationError

OPTION_LABELS = ("A", "B")


class QuestionValidationError(InputValidationError):
    """A question or option definition violates the two-option contract."""


@dataclass(frozen=True)
class QuestionSpec:
    """Two-option ``choice`` question in the model-facing Laya shape."""

    question_id: str
    question_type: str = "choice"
    instructions: str = ""
    criteria: tuple[tuple[str, str], ...] = ()

    @classmethod
    def from_mapping(
        cls,
        question_id: str,
        instructions: str,
        criteria: Mapping[str, Any],
        question_type: str = "choice",
    ) -> "QuestionSpec":
        if not isinstance(criteria, Mapping):
            raise QuestionValidationError("invalid_options", "criteria must be a mapping of option labels to text")
        pairs: list[tuple[str, str]] = []
        for label, text in criteria.items():
            pairs.append((label, text if isinstance(text, str) else str(text)))
        return cls(
            question_id=question_id,
            question_type=question_type,
            instructions=instructions,
            criteria=tuple(pairs),
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "QuestionSpec":
        if not isinstance(data, Mapping):
            raise QuestionValidationError("invalid_question", "question definition must be a mapping")
        criteria_raw = data.get("criteria", {})
        if not isinstance(criteria_raw, Mapping):
            raise QuestionValidationError("invalid_options", "question criteria must be a mapping")
        question_type = data.get("type", data.get("question_type", "choice"))
        instructions = data.get("instructions", "")
        question_id = data.get("question_id")
        if question_id is None:
            # Convenience for single-question Laya payloads: pick the sole key.
            return cls.from_mapping("", instructions, criteria_raw, question_type)
        return cls.from_mapping(question_id, instructions, criteria_raw, question_type)

    @property
    def criteria_dict(self) -> dict[str, str]:
        return {label: text for label, text in self.criteria}

    def canonical_payload(self) -> dict[str, Any]:
        return {
            "question_id": self.question_id,
            "type": self.question_type,
            "instructions": self.instructions,
            "criteria": {label: text for label, text in self.criteria},
        }

    def sha256(self) -> str:
        self.validate()
        return sha256_json(self.canonical_payload())

    def validate(self) -> None:
        if not isinstance(self.question_id, str) or not self.question_id.strip():
            raise QuestionValidationError("invalid_question", "question_id must be a non-empty string")
        if self.question_type != "choice":
            raise QuestionValidationError("invalid_question", "question type must be 'choice'")
        if not isinstance(self.instructions, str) or not self.instructions.strip():
            raise QuestionValidationError("invalid_question", "question instructions must be a non-empty string")
        if not isinstance(self.criteria, tuple):
            raise QuestionValidationError("invalid_options", "criteria must be a sequence of (label, text) pairs")
        labels = [label for label, _ in self.criteria]
        if labels != list(OPTION_LABELS):
            if len(labels) != len(set(labels)):
                raise QuestionValidationError("invalid_options", "duplicate option labels are not allowed")
            raise QuestionValidationError(
                "invalid_options",
                "a two-option question must define exactly options A and B in order",
            )
        texts: list[str] = []
        for label, text in self.criteria:
            if not isinstance(text, str) or not text.strip():
                raise QuestionValidationError("invalid_options", f"option {label} must be a non-empty string")
            texts.append(text.strip())
        if len(set(texts)) != len(texts):
            raise QuestionValidationError("invalid_options", "duplicate option texts are not allowed")

    def to_laya_question(self, order: str = "AB") -> dict[str, Any]:
        """Render the public ``laya.Agent.predict`` question payload.

        Option order is expressed through Laya's ``option_order`` slot
        permutation: ``[0, 1]`` for AB and ``[1, 0]`` for BA. Laya unpermutes
        its returned probabilities back into the original A/B label order.
        """
        self.validate()
        if order not in ("AB", "BA"):
            raise QuestionValidationError("invalid_order", "option order must be 'AB' or 'BA'")
        criteria = {label: text for label, text in self.criteria}
        qdef: dict[str, Any] = {
            "type": "choice",
            "instructions": self.instructions,
            "criteria": criteria,
            "option_order": [0, 1] if order == "AB" else [1, 0],
        }
        return {self.question_id: qdef}

    def to_internal_laya(self) -> dict[str, Any]:
        """Internal ``{"t","ins","crit"}`` shape used by ``laya.common`` helpers."""
        self.validate()
        return {
            "t": self.question_type,
            "ins": self.instructions,
            "crit": {label: text for label, text in self.criteria},
        }

    def expected_options(self) -> tuple[str, ...]:
        return OPTION_LABELS


def reference_question() -> QuestionSpec:
    from .constants import (
        REFERENCE_QUESTION_ID,
        REFERENCE_QUESTION_INSTRUCTIONS,
        REFERENCE_QUESTION_OPTIONS,
    )

    return QuestionSpec(
        question_id=REFERENCE_QUESTION_ID,
        question_type="choice",
        instructions=REFERENCE_QUESTION_INSTRUCTIONS,
        criteria=REFERENCE_QUESTION_OPTIONS,
    )
