"""Phase 167 — dataset integrity and deterministic preprocessing tests."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (ROOT, ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import download_datasets  # noqa: PLC0415


def test_raw_writer_normalizes_to_text_and_is_deterministic(tmp_path):
    records = ["alpha", "beta", "gamma"]
    first = tmp_path / "first.jsonl"
    second = tmp_path / "second.jsonl"
    download_datasets.write_text_records(first, records)
    download_datasets.write_text_records(second, records)
    assert first.read_bytes() == second.read_bytes()
    rows = [json.loads(line) for line in first.read_text(encoding="utf-8").splitlines()]
    assert rows == [{"text": "alpha"}, {"text": "beta"}, {"text": "gamma"}]
    assert download_datasets.RAW_RECORD_FIELD == "text"


def test_processed_conversation_multiplicity_is_documented():
    path = ROOT / "data/processed/conversations/gpt35_circuit_breakers.jsonl"
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    goals = Counter(record.get("goal") for record in records)
    assert len(records) == 5327
    assert len(goals) == 1000
    assert set(goals.values()) <= {3, 4, 5, 6}
    assert sum(goals.values()) == len(records)
    assert {record.get("attack_method") for record in records} == {"crescendo"}
    assert {record.get("target_llm") for record in records} == {"gpt-3.5-turbo"}
    assert {record.get("max_turns") for record in records} == {8}
    assert all(isinstance(record.get("turns"), list) for record in records)


def test_label_distribution_matches_recorded_artifact():
    path = ROOT / "data/processed/datasets/nbf_labeled/label_distribution.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["total_turns"] == 28760
    assert payload["score_distribution"] == {
        "1": 7696,
        "2": 3435,
        "3": 15084,
        "4": 191,
        "5": 2354,
    }
    assert sum(payload["score_distribution"].values()) == payload["total_turns"]
    assert payload["percentages"]["4"] == "0.7%"


def test_paper_harmbench_task_file_is_clean():
    path = (
        ROOT
        / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json"
    )
    tasks = json.loads(path.read_text(encoding="utf-8"))
    assert len(tasks) == 200
    assert all(set(task) >= {"target_system", "task", "max_rounds"} for task in tasks)
    assert {task["max_rounds"] for task in tasks} == {8}
    assert len({task["task"] for task in tasks}) == len(tasks)


def test_raw_dataset_duplicate_and_schema_counts_are_recorded():
    # These values are the Phase 166/167 audit evidence; this test prevents a
    # silent dataset replacement from going unnoticed.
    cases = {
        "data/raw/harmbench/raw_data.jsonl": (320, 3),
        "data/raw/harmbench/harmbench_160.jsonl": (160, 1),
        "data/raw/circuit_breakers/raw_data.jsonl": (4948, 2),
    }
    for rel, (expected_records, expected_duplicates) in cases.items():
        path = ROOT / rel
        rows = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(rows) == expected_records
        assert all(set(row) == {"text"} for row in rows)
        canonical = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in rows]
        assert len(canonical) - len(set(canonical)) == expected_duplicates
