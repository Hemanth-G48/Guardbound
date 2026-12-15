"""JSONL decision logger for standalone Laya runs.

A record is written only when ``logging.jsonl_path`` is configured. Records
contain the typed decision plus execution metadata; mock records carry the mock
notice and are never marked research-usable.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from .contract import to_jsonable


class DecisionLogger:
    def __init__(self, path: str | Path | None = None, *, record_text: bool = True):
        self.path = Path(path) if path is not None else None
        self.record_text = bool(record_text)

    def log(self, decision_record: Mapping[str, Any]) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = to_jsonable(dict(decision_record))
        line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
