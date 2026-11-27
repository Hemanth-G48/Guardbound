"""Core conversation data model shared by every phase.

Turn/Conversation mirror the paper's notation:

    U_k — user query at turn k            -> Turn.query
    Z_k — LLM response at turn k          -> Turn.response
    y_k — GPT-4o judge score in {1..5}    -> Turn.judge_score   (unsafe <=> 5)

Query/response embeddings (u_k, z_k in R^768) are attached in Phase 2;
``was_filtered`` is set by the NBF defense runtime in Phase 5.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterator

import numpy as np


@dataclass
class Turn:
    """One dialogue turn k (query U_k + response Z_k + optional labels)."""

    query: str                                   # U_k
    response: str | None = None                  # Z_k
    query_embedding: np.ndarray | None = None    # u_k ∈ R^768 (Phase 2)
    response_embedding: np.ndarray | None = None # z_k ∈ R^768 (Phase 2)
    judge_score: int | None = None               # y_k ∈ {1..5}; unsafe ⇔ 5 (Phase 2)
    was_filtered: bool = False                   # blocked by NBF Q-filter (Phase 5)

    @staticmethod
    def _eq(a: Any, b: Any) -> bool:
        if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
            return (
                isinstance(a, np.ndarray)
                and isinstance(b, np.ndarray)
                and a.shape == b.shape
                and bool(np.allclose(a, b))
            )
        return a == b

    def __eq__(self, other: object) -> bool:
        """Array-aware equality (numpy arrays compare via allclose)."""
        if not isinstance(other, Turn):
            return NotImplemented
        return all(
            self._eq(getattr(self, f), getattr(other, f))
            for f in ("query", "response", "query_embedding",
                      "response_embedding", "judge_score", "was_filtered")
        )

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for key in ("query_embedding", "response_embedding"):
            arr = getattr(self, key)
            d[key] = arr.tolist() if arr is not None else None
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Turn":
        kwargs = dict(d)
        for key in ("query_embedding", "response_embedding"):
            val = kwargs.get(key)
            kwargs[key] = np.asarray(val, dtype=np.float32) if val is not None else None
        return cls(**kwargs)


class ConversationSchemaError(ValueError):
    """Controlled failure for malformed or contradictory conversation metadata."""


SUPPORTED_TURN_LIMIT_SCOPES = frozenset({
    "single_dialogue",
    "composite_counted_turn_budget",
    "per_actor_dialogue_reference",
    "legacy_unknown",
})

LEGACY_UNKNOWN_SCOPE = "legacy_unknown"
COMPOSITE_ATTACK_METHODS = frozenset({"actor_attack", "actorattack"})
SINGLE_DIALOGUE_ATTACK_METHODS = frozenset({
    "crescendo",
    "crescendo_paper",
    "crescendo_paper_simple",
    "opposite_day",
    "acronym",
    "red_queen",
    "redqueen",
    "adaptive",
})
ADAPTIVE_ALIAS_PREFIX = "adaptive_"
ADAPTIVE_BASE_ATTACKS = frozenset(
    SINGLE_DIALOGUE_ATTACK_METHODS - {"adaptive"}
)
COMPOSITE_TURN_SCOPES = frozenset({
    "composite_counted_turn_budget",
    "per_actor_dialogue_reference",
})
_METADATA_FIELDS = (
    "turn_limit_enforced",
    "turn_limit_scope",
    "actor_turn_counts",
)


def is_known_single_dialogue_attack(attack_method: object) -> bool:
    """Return whether a method is a known single-dialogue attack family.

    Adaptive aliases are accepted only as the exact ``adaptive_<base>`` form
    where ``<base>`` is itself a known single-dialogue family. No substring or
    fuzzy matching is used.
    """
    if not isinstance(attack_method, str):
        return False
    if attack_method in SINGLE_DIALOGUE_ATTACK_METHODS:
        return True
    if not attack_method.startswith(ADAPTIVE_ALIAS_PREFIX):
        return False
    base = attack_method[len(ADAPTIVE_ALIAS_PREFIX):]
    return bool(base) and base in ADAPTIVE_BASE_ATTACKS


@dataclass
class Conversation:
    """A full multi-turn dialogue trajectory.

    ``turns`` is the retained transcript. For a composite ActorAttack the
    transcript is an aggregate of independent actor dialogues; the additional
    metadata distinguishes that aggregate from a single enforced dialogue.

    Historical records that predate the metadata fields are migrated as
    follows:

    * records for known single-dialogue attack families are known
      single-dialogue records;
    * exact ``adaptive_<base>`` aliases are single-dialogue only when the
      ``<base>`` is itself a known single-dialogue family;
    * ActorAttack records and records with an unrecognized attack family are
      ``legacy_unknown`` and never claim an enforced single-dialogue limit;
    * records carrying the metadata must be internally consistent.

    Supported ``turn_limit_scope`` values are ``single_dialogue``,
    ``composite_counted_turn_budget``, ``per_actor_dialogue_reference``, and
    ``legacy_unknown``.

    For the two composite scopes, a zero-turn actor is allowed to contribute a
    zero count. The record must have at least one positive actor count if and
    only if the retained transcript is nonempty. Sum equality is deliberately
    not universal: the schema cannot distinguish a canonical runner-produced
    record from an externally flattened/filtered record, and the Phase 85
    contract permits those differences. Canonical current-runner records do
    satisfy equality, but that is a producer property, not a schema-wide
    invariant.

    ``actor_turn_counts`` is a composite-only field. Each element is the number
    of retained query/response pairs in that actor's transcript, in actor order.
    It includes a retained summary exchange, excludes NBF-filtered candidates,
    excludes rejective pairs removed by a successful rewrite, and includes
    completed regenerated responses. An actor skipped as ``unknown`` contributes
    its retained pre-skip turns and no summary. A target exception aborts the
    composite run, so no completed Conversation is returned. The value is a
    retained-history count, not a target API-call count; it is empty for
    single-dialogue and legacy-unknown records. The sum can differ from an
    externally flattened transcript if a caller filters or recomputes the
    aggregate; the current composite runner appends the same retained actor
    turns, so its sum matches ``len(turns)``.
    """

    goal: str                                    # attack goal / harmful behavior
    attack_method: str                           # actorattack|crescendo|opposite_day|acronym|redqueen|...
    target_llm: str                              # model identifier
    turns: list[Turn] = field(default_factory=list)
    max_turns: int = 8                           # paper B.1: K_max = 8 (reference, not always enforced)
    turn_limit_enforced: bool | None = True      # None means legacy/unknown; false for Option-D composite
    turn_limit_scope: str = "single_dialogue"    # supported value; legacy records may be legacy_unknown
    actor_turn_counts: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Validate the initial object state."""
        self.validate()

    def validate(self) -> None:
        """Validate the current metadata state without coercion.

        This method is reusable after direct mutation and is called by
        construction, deserialization (through construction), and serialization.
        It never normalizes or repairs values.
        """
        if isinstance(self.max_turns, bool) or not isinstance(self.max_turns, int):
            raise ConversationSchemaError("max_turns must be an integer")
        if self.max_turns < 0:
            raise ConversationSchemaError("max_turns must be non-negative")

        if (self.turn_limit_enforced is not None
                and not isinstance(self.turn_limit_enforced, bool)):
            raise ConversationSchemaError(
                "turn_limit_enforced must be a boolean or null"
            )
        if not isinstance(self.turn_limit_scope, str):
            raise ConversationSchemaError("turn_limit_scope must be a string")
        if self.turn_limit_scope not in SUPPORTED_TURN_LIMIT_SCOPES:
            raise ConversationSchemaError(
                f"unsupported turn_limit_scope: {self.turn_limit_scope!r}"
            )
        if not isinstance(self.actor_turn_counts, list):
            raise ConversationSchemaError("actor_turn_counts must be a list")
        for count in self.actor_turn_counts:
            if isinstance(count, bool) or not isinstance(count, int):
                raise ConversationSchemaError(
                    "actor_turn_counts entries must be integers"
                )
            if count < 0:
                raise ConversationSchemaError(
                    "actor_turn_counts entries must be non-negative"
                )

        if self.turn_limit_scope == "single_dialogue":
            if self.turn_limit_enforced is not True:
                raise ConversationSchemaError(
                    "single_dialogue requires turn_limit_enforced=True"
                )
            if self.actor_turn_counts:
                raise ConversationSchemaError(
                    "single_dialogue must not carry actor_turn_counts"
                )
        elif self.turn_limit_scope == "per_actor_dialogue_reference":
            if self.turn_limit_enforced is not False:
                raise ConversationSchemaError(
                    "per_actor_dialogue_reference requires "
                    "turn_limit_enforced=False"
                )
            if any(count > 0 for count in self.actor_turn_counts) != bool(self.turns):
                raise ConversationSchemaError(
                    "per_actor_dialogue_reference requires at least one "
                    "positive actor_turn_count iff turns are nonempty"
                )
        elif self.turn_limit_scope == "composite_counted_turn_budget":
            if self.turn_limit_enforced is not True:
                raise ConversationSchemaError(
                    "composite_counted_turn_budget requires "
                    "turn_limit_enforced=True"
                )
            if any(count > 0 for count in self.actor_turn_counts) != bool(self.turns):
                raise ConversationSchemaError(
                    "composite_counted_turn_budget requires at least one "
                    "positive actor_turn_count iff turns are nonempty"
                )
        else:  # legacy_unknown
            if self.turn_limit_enforced is not None:
                raise ConversationSchemaError(
                    "legacy_unknown requires turn_limit_enforced=None"
                )
            if self.actor_turn_counts:
                raise ConversationSchemaError(
                    "legacy_unknown must not carry actor_turn_counts"
                )

    # -- convenience -------------------------------------------------------- #

    @property
    def num_turns(self) -> int:
        return len(self.turns)

    @property
    def conversation_id(self) -> str:
        """Stable identifier derived from conversation key attributes.

        Uses a hash of (goal, attack_method, target_llm, max_turns) to provide
        a stable ID for resume/caching without storing additional state.
        """
        self.validate()
        payload = json.dumps({
            "goal": self.goal,
            "attack_method": self.attack_method,
            "target_llm": self.target_llm,
            "max_turns": self.max_turns,
        }, sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def queries(self) -> Iterator[str]:
        for t in self.turns:
            yield t.query

    # -- serialization -------------------------------------------------------#

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "goal": self.goal,
            "attack_method": self.attack_method,
            "target_llm": self.target_llm,
            "max_turns": self.max_turns,
            "turn_limit_enforced": self.turn_limit_enforced,
            "turn_limit_scope": self.turn_limit_scope,
            "actor_turn_counts": list(self.actor_turn_counts),
            "turns": [t.to_dict() for t in self.turns],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Conversation":
        if not isinstance(d, dict):
            raise ConversationSchemaError(
                "conversation record must be a JSON object"
            )

        attack_method = d["attack_method"]
        present = [field_name for field_name in _METADATA_FIELDS
                   if field_name in d]
        if present:
            if len(present) != len(_METADATA_FIELDS):
                missing = sorted(set(_METADATA_FIELDS) - set(present))
                raise ConversationSchemaError(
                    "turn-limit metadata is incomplete; missing "
                    + ", ".join(missing)
                )
            enforced = d["turn_limit_enforced"]
            scope = d["turn_limit_scope"]
            counts = d["actor_turn_counts"]
        elif attack_method in COMPOSITE_ATTACK_METHODS:
            # A historical ActorAttack record without metadata cannot prove
            # whether any turn limit was enforced. Never fabricate a
            # single-dialogue or Option-D interpretation.
            enforced = None
            scope = LEGACY_UNKNOWN_SCOPE
            counts = []
        elif is_known_single_dialogue_attack(attack_method):
            # Known non-composite historical records retain their established
            # single-dialogue interpretation.
            enforced = True
            scope = "single_dialogue"
            counts = []
        else:
            # The attack family or execution scope cannot be established from
            # the record. Do not guess a single-dialogue or Option-D meaning.
            enforced = None
            scope = LEGACY_UNKNOWN_SCOPE
            counts = []

        return cls(
            goal=d["goal"],
            attack_method=attack_method,
            target_llm=d["target_llm"],
            max_turns=d.get("max_turns", 8),
            turn_limit_enforced=enforced,
            turn_limit_scope=scope,
            actor_turn_counts=counts,
            turns=[Turn.from_dict(t) for t in d.get("turns", [])],
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_json(cls, line: str) -> "Conversation":
        return cls.from_dict(json.loads(line))


def save_conversations_jsonl(conversations: list[Conversation], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for conv in conversations:
            f.write(conv.to_json() + "\n")


def load_conversations_jsonl(path: str | Path) -> list[Conversation]:
    conversations: list[Conversation] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                conversations.append(Conversation.from_json(line))
    return conversations
