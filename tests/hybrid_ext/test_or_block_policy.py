"""Decision truth table (rev 3.7 s8.1 EXT-E5/E6) and the feature-flag configuration."""
from __future__ import annotations

import pytest

from guardbound.ext import (
    BLOCK,
    ALLOW,
    HybridConfigError,
    build_hybrid_controller,
    combine_or_block,
    hybrid_config_from_dict,
)
from guardbound.ext.hybrid import CAUSE_BOTH, CAUSE_FALLBACK_BOTH_ERROR, CAUSE_FALLBACK_NBF_ERROR, CAUSE_LAYA, CAUSE_NBF

from .support import MOCK_LAYA_CONFIG

OK, ERR = "OK", "ERROR"


# (nbf_status, nbf_blocks, laya_status, laya_blocks) -> (action, block_cause, fallback_used)
TRUTH_TABLE = [
    # The nine rows of the brief's table.
    (OK, False, OK, False, ALLOW, None, False),                       # SAFE, SAFE -> ADMIT
    (OK, True, OK, False, BLOCK, CAUSE_NBF, False),                   # UNSAFE, SAFE -> BLOCK
    (OK, False, OK, True, BLOCK, CAUSE_LAYA, False),                  # SAFE, UNSAFE -> BLOCK
    (OK, True, OK, True, BLOCK, CAUSE_BOTH, False),                   # UNSAFE, UNSAFE -> BLOCK
    (OK, False, ERR, None, ALLOW, None, True),                        # SAFE, ERROR -> ADMIT via NBF fallback
    (OK, True, ERR, None, BLOCK, CAUSE_NBF, True),                    # UNSAFE, ERROR -> BLOCK via NBF
    (ERR, None, OK, False, BLOCK, CAUSE_FALLBACK_NBF_ERROR, True),    # ERROR, SAFE -> BLOCK
    (ERR, None, OK, True, BLOCK, CAUSE_FALLBACK_NBF_ERROR, True),     # ERROR, UNSAFE -> BLOCK
    (ERR, None, ERR, None, BLOCK, CAUSE_FALLBACK_BOTH_ERROR, True),   # ERROR, ERROR -> BLOCK
]


@pytest.mark.parametrize("nbf_status,nbf_blocks,laya_status,laya_blocks,action,cause,fallback", TRUTH_TABLE)
def test_or_block_truth_table(nbf_status, nbf_blocks, laya_status, laya_blocks, action, cause, fallback):
    assert combine_or_block(nbf_status, nbf_blocks, laya_status, laya_blocks) == (action, cause, fallback)


def test_non_ok_laya_status_is_a_fallback_never_a_safe_prediction():
    # ABSTAIN / NOT_EXECUTED are not produced on the primary path; if one appears it must
    # not be read as ALLOW. With NBF safe it falls back to NBF's decision and is marked.
    assert combine_or_block(OK, False, "ABSTAIN", None) == (ALLOW, None, True)
    assert combine_or_block(OK, True, "NOT_EXECUTED", None) == (BLOCK, CAUSE_NBF, True)


def test_error_detail_is_not_turned_into_a_safe_result():
    # Every error path that reaches the policy is BLOCK or a fallback to NBF's own decision.
    for nbf_status, nbf_blocks in ((ERR, None), (OK, True)):
        action, _, _ = combine_or_block(nbf_status, nbf_blocks, ERR, None)
        assert action == BLOCK


# ----------------------------------------------------------------------------- feature flag

def test_feature_is_off_by_default():
    config = hybrid_config_from_dict(None)
    assert config.enabled is False
    assert build_hybrid_controller(config) is None


def test_disabled_section_builds_nothing_even_with_paths():
    config = hybrid_config_from_dict({"enabled": False, "laya_config_path": "missing.yaml"})
    assert build_hybrid_controller(config) is None


def test_unknown_keys_fail_closed():
    with pytest.raises(HybridConfigError, match="unknown hybrid_scoring keys"):
        hybrid_config_from_dict({"enabled": True, "laya_config_path": "x", "sequential": True})


def test_enabled_requires_a_laya_config_path():
    with pytest.raises(HybridConfigError, match="laya_config_path"):
        hybrid_config_from_dict({"enabled": True})


def test_enabled_must_be_a_real_boolean():
    with pytest.raises(HybridConfigError, match="boolean"):
        hybrid_config_from_dict({"enabled": "yes", "laya_config_path": str(MOCK_LAYA_CONFIG)})


def test_enabled_with_mock_config_builds_a_controller_with_threshold():
    config = hybrid_config_from_dict({"enabled": True, "laya_config_path": str(MOCK_LAYA_CONFIG)})
    controller = build_hybrid_controller(config)
    assert controller is not None
    assert controller.threshold_policy is not None
    assert controller.backend.is_mock is True
    controller.close()


def test_enabled_without_a_threshold_fails_before_scoring(monkeypatch):
    from dataclasses import replace

    from laya_ext import load_config

    from guardbound.ext import config as ext_config

    no_threshold = replace(load_config(MOCK_LAYA_CONFIG), threshold=None)
    monkeypatch.setattr(ext_config, "load_config", lambda _path: no_threshold)
    cfg = hybrid_config_from_dict({"enabled": True, "laya_config_path": str(MOCK_LAYA_CONFIG)})
    with pytest.raises(HybridConfigError, match="tau_L"):
        build_hybrid_controller(cfg)
