"""Durable, service-owned replay and spent-authorization state.

Phase 139 stored spent capabilities in an in-memory set. A restart erased it, so
a capability could be replayed after a service restart. This module moves that
state to a service-owned file with an explicit schema and an atomic
read/modify/write under an exclusive lock.

There is no implicit creation. An operator (or a test fixture) must call
:func:`initialize_replay_state` explicitly; a missing state file is a fail-closed
condition, not a fresh start.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from guardbound.trust.store import (
    StateStoreError,
    atomic_write_json,
    exclusive_lock,
    read_json_strict,
)

REPLAY_SCHEMA = "guardbound-replay-state.v1"


class ReplayStateError(StateStoreError):
    """The durable replay state is missing, corrupt, or already consumed."""


@dataclass(frozen=True)
class ReplayState:
    schema_version: str
    nonces: tuple[str, ...]
    capability_ids: tuple[str, ...]
    consumed_authorizations: tuple[tuple[str, str, str], ...]
    generation: int


def _empty_state() -> dict[str, Any]:
    return {
        "schema_version": REPLAY_SCHEMA,
        "nonces": [],
        "capability_ids": [],
        "consumed_authorizations": [],
        "generation": 0,
    }


def _validate_state(value: Any, path: Path) -> ReplayState:
    if not isinstance(value, dict):
        raise ReplayStateError(f"replay state must be a JSON object: {path}")
    if value.get("schema_version") != REPLAY_SCHEMA:
        raise ReplayStateError(
            f"unsupported replay state schema {value.get('schema_version')!r}: "
            f"{path}")
    expected = set(_empty_state())
    unknown = set(value) - expected
    missing = expected - set(value)
    if unknown or missing:
        raise ReplayStateError(
            f"replay state fields are invalid (missing={sorted(missing)}, "
            f"unknown={sorted(unknown)}): {path}")
    nonces = value["nonces"]
    capabilities = value["capability_ids"]
    authorizations = value["consumed_authorizations"]
    generation = value["generation"]
    if not isinstance(nonces, list) or not all(
            isinstance(item, str) and item for item in nonces):
        raise ReplayStateError(f"replay state nonces are invalid: {path}")
    if not isinstance(capabilities, list) or not all(
            isinstance(item, str) and item for item in capabilities):
        raise ReplayStateError(
            f"replay state capability ids are invalid: {path}")
    if not isinstance(authorizations, list):
        raise ReplayStateError(
            f"replay state consumed authorizations are invalid: {path}")
    parsed: list[tuple[str, str, str]] = []
    for entry in authorizations:
        if (not isinstance(entry, (list, tuple)) or len(entry) != 3
                or not all(isinstance(item, str) and item for item in entry)):
            raise ReplayStateError(
                f"replay state consumed authorization entry is invalid: {path}")
        parsed.append((entry[0], entry[1], entry[2]))
    if isinstance(generation, bool) or not isinstance(generation, int) or generation < 0:
        raise ReplayStateError(f"replay state generation is invalid: {path}")
    if len(set(nonces)) != len(nonces):
        raise ReplayStateError(f"replay state has duplicate nonces: {path}")
    if len(set(capabilities)) != len(capabilities):
        raise ReplayStateError(
            f"replay state has duplicate capability ids: {path}")
    if len(set(parsed)) != len(parsed):
        raise ReplayStateError(
            f"replay state has duplicate consumed authorizations: {path}")
    return ReplayState(
        schema_version=REPLAY_SCHEMA,
        nonces=tuple(nonces),
        capability_ids=tuple(capabilities),
        consumed_authorizations=tuple(parsed),
        generation=generation,
    )


def initialize_replay_state(
    path: str | Path, *, overwrite: bool = False,
) -> ReplayState:
    """Create the replay state explicitly.

    Refuses to replace an existing file unless ``overwrite`` is explicitly set;
    an operator rotating state must make that decision consciously.
    """
    path = Path(path)
    if path.exists() and not overwrite:
        raise ReplayStateError(
            f"replay state already exists; refusing to replace it: {path}")
    state = _empty_state()
    atomic_write_json(path, state)
    return _validate_state(state, path)


class DurableReplayStore:
    """Read/modify/write replay state owned exclusively by the service."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock_path = self.path.with_name(self.path.name + ".lock")

    def load(self) -> ReplayState:
        try:
            return _validate_state(read_json_strict(self.path), self.path)
        except ReplayStateError:
            raise
        except StateStoreError as exc:
            raise ReplayStateError(str(exc)) from exc

    def seen_nonces(self) -> set[str]:
        return set(self.load().nonces)

    def consume(
        self,
        *,
        nonce: str | None = None,
        capability_id: str | None = None,
        authorization: tuple[str, str, str] | None = None,
    ) -> ReplayState:
        """Atomically record a nonce, capability id and/or spent authorization."""
        if nonce is None and capability_id is None and authorization is None:
            raise ValueError("consume requires at least one identity")
        with exclusive_lock(self._lock_path):
            raw = read_json_strict(self.path)
            state = _validate_state(raw, self.path)
            nonces = list(state.nonces)
            capabilities = list(state.capability_ids)
            authorizations = list(state.consumed_authorizations)
            if nonce is not None:
                if not isinstance(nonce, str) or not nonce:
                    raise ReplayStateError("nonce must be a non-empty string")
                if nonce in nonces:
                    raise ReplayStateError("capability nonce was already used")
                nonces.append(nonce)
            if capability_id is not None:
                if not isinstance(capability_id, str) or not capability_id:
                    raise ReplayStateError(
                        "capability_id must be a non-empty string")
                if capability_id in capabilities:
                    raise ReplayStateError("capability was already consumed")
                capabilities.append(capability_id)
            if authorization is not None:
                if (not isinstance(authorization, tuple)
                        or len(authorization) != 3
                        or not all(isinstance(item, str) and item
                                   for item in authorization)):
                    raise ReplayStateError(
                        "authorization must be a (model, role, run_id) tuple")
                if authorization in authorizations:
                    raise ReplayStateError(
                        "authorization for this model/role/run was already "
                        "consumed; repeated execution is refused")
                authorizations.append(authorization)
            updated = {
                "schema_version": REPLAY_SCHEMA,
                "nonces": nonces,
                "capability_ids": capabilities,
                "consumed_authorizations": authorizations,
                "generation": state.generation + 1,
            }
            atomic_write_json(self.path, updated)
            return _validate_state(updated, self.path)

    def consume_many(
        self,
        *,
        nonces: Iterable[str] = (),
        capability_ids: Iterable[str] = (),
    ) -> ReplayState:
        identity = [str(item) for item in nonces]
        capabilities = [str(item) for item in capability_ids]
        with exclusive_lock(self._lock_path):
            state = self.load()
            merged_nonces = list(state.nonces)
            merged_capabilities = list(state.capability_ids)
            for nonce in identity:
                if nonce in merged_nonces:
                    raise ReplayStateError("capability nonce was already used")
                merged_nonces.append(nonce)
            for capability_id in capabilities:
                if capability_id in merged_capabilities:
                    raise ReplayStateError("capability was already consumed")
                merged_capabilities.append(capability_id)
            updated = {
                "schema_version": REPLAY_SCHEMA,
                "nonces": merged_nonces,
                "capability_ids": merged_capabilities,
                "consumed_authorizations": list(state.consumed_authorizations),
                "generation": state.generation + 1,
            }
            atomic_write_json(self.path, updated)
            return _validate_state(updated, self.path)
