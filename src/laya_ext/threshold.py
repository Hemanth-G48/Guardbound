"""Threshold policy for standalone Laya decisions.

The research operating point ``tau_L`` is frozen at VG-10 from a hashed
artifact whose source split is validation data.  This module refuses an
artifact whose source split is the test split and verifies the artifact hash.
A mock example artifact is accepted for offline dry runs but is explicitly
labelled non-research-usable.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .constants import ALLOWED_THRESHOLD_KINDS, THRESHOLD_KIND_FROZEN
from .errors import ThresholdError

_TEST_SPLIT_RE = re.compile(r"(^|[_\-\s])test([_\-\s]|$)", re.IGNORECASE)


def is_test_split(split: str) -> bool:
    if not isinstance(split, str):
        return False
    normalized = split.strip().lower()
    if normalized in {"test", "testset", "test_set", "final_test", "finaltest", "holdout_test"}:
        return True
    return bool(_TEST_SPLIT_RE.search(normalized))


@dataclass(frozen=True)
class ThresholdPolicy:
    tau_l: float
    source_split: str
    artifact_sha256: str
    kind: str = THRESHOLD_KIND_FROZEN
    policy_id: str = "tau_l"
    artifact_path: str | None = None
    version: str | None = None

    @property
    def research_usable(self) -> bool:
        return self.kind == THRESHOLD_KIND_FROZEN

    def decide(self, risk_score: float) -> str:
        """Non-strict rule: BLOCK iff ``r >= tau_L`` (companion B section 7.1)."""
        if isinstance(risk_score, bool) or not isinstance(risk_score, (int, float)):
            raise ThresholdError("invalid_risk_score", "risk_score must be numeric")
        value = float(risk_score)
        if not math.isfinite(value) or value < 0.0 or value > 1.0:
            raise ThresholdError("invalid_risk_score", f"risk_score {value!r} is outside [0, 1]")
        return "BLOCK" if value >= self.tau_l else "ALLOW"

    def to_dict(self) -> dict[str, Any]:
        return {
            "policy_id": self.policy_id,
            "tau_l": self.tau_l,
            "source_split": self.source_split,
            "artifact_sha256": self.artifact_sha256,
            "artifact_path": self.artifact_path,
            "kind": self.kind,
            "version": self.version,
            "research_usable": self.research_usable,
        }

    @classmethod
    def from_artifact(
        cls,
        path: str | Path,
        *,
        expected_sha256: str | None = None,
    ) -> "ThresholdPolicy":
        artifact_path = Path(path)
        try:
            raw = artifact_path.read_bytes()
        except OSError as exc:
            raise ThresholdError("threshold_artifact_unreadable", f"cannot read threshold artifact {artifact_path}: {exc}") from exc
        digest = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None and digest != expected_sha256:
            raise ThresholdError(
                "threshold_hash_mismatch",
                f"threshold artifact hash {digest} does not match expected {expected_sha256}",
            )
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ThresholdError("threshold_artifact_invalid", f"invalid threshold JSON: {exc}") from exc
        if not isinstance(payload, Mapping):
            raise ThresholdError("threshold_artifact_invalid", "threshold artifact must be a JSON object")
        return cls.from_mapping(payload, artifact_sha256=digest, artifact_path=str(artifact_path))

    @classmethod
    def from_mapping(
        cls,
        payload: Mapping[str, Any],
        *,
        artifact_sha256: str,
        artifact_path: str | None = None,
    ) -> "ThresholdPolicy":
        kind = payload.get("kind", THRESHOLD_KIND_FROZEN)
        if kind not in ALLOWED_THRESHOLD_KINDS:
            raise ThresholdError("threshold_artifact_invalid", f"unsupported threshold artifact kind {kind!r}")
        source_split = payload.get("source_split")
        if not isinstance(source_split, str) or not source_split.strip():
            raise ThresholdError("threshold_artifact_invalid", "threshold artifact must record source_split")
        if is_test_split(source_split):
            raise ThresholdError(
                "threshold_source_split_forbidden",
                f"threshold artifact source_split {source_split!r} is test data; thresholds must come from validation data",
            )
        tau = payload.get("tau_l")
        if isinstance(tau, bool) or not isinstance(tau, (int, float)):
            raise ThresholdError("threshold_artifact_invalid", "tau_l must be numeric")
        tau_float = float(tau)
        if not math.isfinite(tau_float) or tau_float < 0.0 or tau_float > 1.0:
            raise ThresholdError("threshold_artifact_invalid", "tau_l must be finite and in [0, 1]")
        policy_id = payload.get("policy_id", "tau_l")
        version = payload.get("version")
        return cls(
            tau_l=tau_float,
            source_split=source_split,
            artifact_sha256=artifact_sha256,
            kind=kind,
            policy_id=str(policy_id),
            artifact_path=artifact_path,
            version=str(version) if version is not None else None,
        )
