"""Phase 170 — raw-response logger is opt-in and append-only."""
from __future__ import annotations

import json

from guardbound.llm.openai_client import (
    RAW_RESPONSE_LOG_ENV,
    _append_raw_response_log,
)


def test_raw_log_is_inert_without_env(monkeypatch, tmp_path):
    monkeypatch.delenv(RAW_RESPONSE_LOG_ENV, raising=False)
    target = tmp_path / "raw.jsonl"
    assert _append_raw_response_log({"x": 1}) is False
    assert not target.exists()


def test_raw_log_appends_jsonl_with_env(monkeypatch, tmp_path):
    target = tmp_path / "nested" / "raw.jsonl"
    monkeypatch.setenv(RAW_RESPONSE_LOG_ENV, str(target))
    assert _append_raw_response_log({"request_id": "a", "raw_reply": "one"})
    assert _append_raw_response_log({"request_id": "b", "raw_reply": "two"})
    rows = [
        json.loads(line)
        for line in target.read_text(encoding="utf-8").splitlines()
    ]
    assert [row["request_id"] for row in rows] == ["a", "b"]
