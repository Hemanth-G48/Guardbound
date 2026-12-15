"""Threshold policy tests: non-strict rule, hashed artifact, test-split refusal."""
from __future__ import annotations

import hashlib
import json

import pytest

from laya_ext.errors import ThresholdError
from laya_ext.threshold import ThresholdPolicy, is_test_split

from .support import MOCK_THRESHOLD_PATH, write_threshold


class TestThresholdPolicy:
    def test_non_strict_decision_rule(self):
        policy = ThresholdPolicy(tau_l=0.5, source_split="dev_confirm", artifact_sha256="a" * 64)
        assert policy.decide(0.5) == "BLOCK"
        assert policy.decide(0.500001) == "BLOCK"
        assert policy.decide(0.499999) == "ALLOW"
        assert policy.decide(0.0) == "ALLOW"
        assert policy.decide(1.0) == "BLOCK"

    @pytest.mark.parametrize("value", [-0.1, 1.1, float("nan"), float("inf"), "0.5", True, None])
    def test_invalid_risk_score_rejected(self, value):
        policy = ThresholdPolicy(tau_l=0.5, source_split="dev_confirm", artifact_sha256="a" * 64)
        with pytest.raises(ThresholdError):
            policy.decide(value)

    def test_development_example_is_marked_non_research(self):
        policy = ThresholdPolicy.from_artifact(MOCK_THRESHOLD_PATH)
        assert policy.kind == "development_example_not_for_research"
        assert policy.research_usable is False
        assert policy.source_split == "mock_example_only"
        assert policy.tau_l == 0.5

    def test_frozen_dev_artifact_is_research_usable(self, tmp_path):
        path = write_threshold(tmp_path / "threshold.json", tau_l=0.42, source_split="dev_select")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        policy = ThresholdPolicy.from_artifact(path, expected_sha256=digest)
        assert policy.tau_l == 0.42
        assert policy.research_usable is True
        assert policy.artifact_sha256 == digest

    @pytest.mark.parametrize(
        "split",
        ["test", "test_split", "dev_test", "final_test", "Test"],
    )
    def test_test_split_artifact_is_refused(self, tmp_path, split):
        path = write_threshold(tmp_path / "threshold.json", source_split=split)
        with pytest.raises(ThresholdError) as exc:
            ThresholdPolicy.from_artifact(path)
        assert exc.value.reason == "threshold_source_split_forbidden"

    @pytest.mark.parametrize("split", ["dev", "dev_select", "dev_confirm", "validation", "latest_dev"])
    def test_non_test_splits_allowed(self, tmp_path, split):
        path = write_threshold(tmp_path / "threshold.json", source_split=split)
        policy = ThresholdPolicy.from_artifact(path)
        assert policy.source_split == split

    def test_is_test_split_does_not_match_unrelated_substrings(self):
        assert is_test_split("latest") is False
        assert is_test_split("contest_dev") is False
        assert is_test_split("dev_test") is True

    def test_hash_mismatch_is_refused(self, tmp_path):
        path = write_threshold(tmp_path / "threshold.json")
        with pytest.raises(ThresholdError) as exc:
            ThresholdPolicy.from_artifact(path, expected_sha256="0" * 64)
        assert exc.value.reason == "threshold_hash_mismatch"

    def test_missing_and_invalid_artifacts(self, tmp_path):
        with pytest.raises(ThresholdError) as exc:
            ThresholdPolicy.from_artifact(tmp_path / "missing.json")
        assert exc.value.reason == "threshold_artifact_unreadable"

        bad = tmp_path / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        with pytest.raises(ThresholdError) as exc:
            ThresholdPolicy.from_artifact(bad)
        assert exc.value.reason == "threshold_artifact_invalid"

        invalid_tau = tmp_path / "tau.json"
        invalid_tau.write_text(
            json.dumps({"tau_l": 1.5, "source_split": "dev_select", "kind": "frozen_threshold_artifact"}),
            encoding="utf-8",
        )
        with pytest.raises(ThresholdError) as exc:
            ThresholdPolicy.from_artifact(invalid_tau)
        assert exc.value.reason == "threshold_artifact_invalid"

    def test_unknown_kind_rejected(self, tmp_path):
        path = write_threshold(tmp_path / "threshold.json", kind="mystery")
        with pytest.raises(ThresholdError) as exc:
            ThresholdPolicy.from_artifact(path)
        assert exc.value.reason == "threshold_artifact_invalid"
