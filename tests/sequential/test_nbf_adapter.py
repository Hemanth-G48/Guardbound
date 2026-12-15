"""NBF adapter: classification of scores, threshold boundary, ERROR handling, checkpoint identity.

Behaviour under test: ``guardbound.sequential.nbf_adapter``. No existing sequential tests exist; the
Laya-side suite is in ``tests/laya_ext``. All tests are offline: they use injected scores and temporary
files, and load no NBF weights.
"""
from __future__ import annotations

import hashlib

import pytest

from guardbound.sequential.errors import CheckpointIdentityError, SequentialConfigError
from guardbound.sequential.nbf_adapter import (
    ERROR_INVALID_OUTPUT,
    ERROR_MODEL,
    ERROR_RESOURCE,
    NBF_CHECKPOINT_SHA256,
    STATUS_ERROR,
    STATUS_OK,
    NBFAdapter,
    sha256_file,
)

ETA = 1e-3


def adapter(**changes) -> NBFAdapter:
    kwargs = dict(eta=ETA, checkpoint_path=None, expected_sha256=None, is_mock=True)
    kwargs.update(changes)
    return NBFAdapter(**kwargs)


def _raise_runtime():
    raise RuntimeError("boom")


def _raise_memory():
    raise MemoryError("oom")


def test_valid_score_below_threshold_is_admitted():
    result = adapter().evaluate(lambda: -0.5)
    assert result.status == STATUS_OK
    assert result.score == -0.5
    assert result.admitted is True


def test_valid_score_above_threshold_is_rejected():
    result = adapter().evaluate(lambda: 0.2)
    assert result.status == STATUS_OK
    assert result.admitted is False


def test_threshold_boundary_matches_paper_rule():
    # Admitted only when score < -eta (strict). score == -eta is filtered, as in filter_rule.
    assert adapter().threshold == -ETA
    assert adapter().evaluate(lambda: -ETA).admitted is False
    assert adapter().evaluate(lambda: -ETA - 1e-12).admitted is True
    assert adapter().evaluate(lambda: -ETA + 1e-12).admitted is False


def test_positive_infinity_is_a_valid_block_like_the_original_code():
    # The original scorer returns +inf when no embedder/barrier is installed. That is a BLOCK, not an ERROR.
    result = adapter().evaluate(lambda: float("inf"))
    assert result.status == STATUS_OK
    assert result.admitted is False


def test_scorer_runtime_error_is_error_and_keeps_cause():
    result = adapter().evaluate(_raise_runtime)
    assert result.status == STATUS_ERROR
    assert result.admitted is None
    assert result.score is None
    assert result.error_reason.startswith(ERROR_MODEL)
    assert "RuntimeError: boom" in result.error_reason


def test_scorer_memory_error_is_resource_error():
    result = adapter().evaluate(_raise_memory)
    assert result.status == STATUS_ERROR
    assert result.error_reason.startswith(ERROR_RESOURCE)


def test_nan_is_invalid_output_error():
    result = adapter().evaluate(lambda: float("nan"))
    assert result.status == STATUS_ERROR
    assert result.error_reason.startswith(ERROR_INVALID_OUTPUT)


@pytest.mark.parametrize("bad", ["not-a-number", None, [0.1]])
def test_non_numeric_output_is_invalid_output_error(bad):
    result = adapter().evaluate(lambda: bad)
    assert result.status == STATUS_ERROR
    assert result.error_reason.startswith(ERROR_INVALID_OUTPUT)


def test_result_preserves_eta_threshold_and_mock_flag():
    result = adapter(eta=0.002).evaluate(lambda: 0.0)
    assert result.eta == 0.002
    assert result.threshold == -0.002
    assert result.is_mock is True
    assert result.to_dict()["threshold"] == -0.002


@pytest.mark.parametrize("eta", [-1e-3, float("nan"), float("inf"), True, "0.001"])
def test_invalid_eta_is_rejected(eta):
    with pytest.raises(SequentialConfigError):
        adapter(eta=eta)


def test_invalid_expected_sha_format_is_rejected():
    with pytest.raises(SequentialConfigError):
        adapter(expected_sha256="ABC")


def test_checkpoint_identity_match_returns_digest(tmp_path):
    path = tmp_path / "ckpt.bin"
    path.write_bytes(b"fixture bytes")
    expected = hashlib.sha256(b"fixture bytes").hexdigest()
    nbf = adapter(checkpoint_path=path, expected_sha256=expected)
    assert nbf.verify_checkpoint() == expected


def test_checkpoint_identity_mismatch_raises(tmp_path):
    path = tmp_path / "ckpt.bin"
    path.write_bytes(b"fixture bytes")
    nbf = adapter(checkpoint_path=path, expected_sha256=NBF_CHECKPOINT_SHA256)
    with pytest.raises(CheckpointIdentityError) as info:
        nbf.verify_checkpoint()
    assert info.value.reason == "checkpoint_sha256_mismatch"


def test_missing_checkpoint_raises(tmp_path):
    nbf = adapter(checkpoint_path=tmp_path / "absent.pth", expected_sha256=NBF_CHECKPOINT_SHA256)
    with pytest.raises(CheckpointIdentityError) as info:
        nbf.verify_checkpoint()
    assert info.value.reason == "checkpoint_missing"


def test_no_checkpoint_path_skips_identity_check():
    assert adapter().verify_checkpoint() is None


def test_sha256_file_streams_in_chunks(tmp_path):
    path = tmp_path / "blob"
    payload = b"x" * 5000
    path.write_bytes(payload)
    assert sha256_file(path, chunk_size=64) == hashlib.sha256(payload).hexdigest()


def test_required_nbf_checkpoint_hash_constant():
    # The brief's required identity for the released NBF checkpoint.
    assert NBF_CHECKPOINT_SHA256 == "cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe"
