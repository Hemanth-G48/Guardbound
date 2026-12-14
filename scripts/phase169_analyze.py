"""Phase 169 — independent ASR/usage analysis from raw result rows.

Reads one or more cloud_pilot result directories, recomputes per-model/per-attack
ASR from the JSONL rows, and writes model_comparison.json / paper_comparison.json.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _usage_summary(usage_path: Path | None) -> dict:
    if usage_path is None or not usage_path.exists():
        return {"available": False, "by_attack": {}, "overall": {}}
    rows = read_jsonl(usage_path)
    grouped = defaultdict(lambda: {
        "calls": 0,
        "failed_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,
        "retries": 0,
        "latencies_ms": [],
    })
    for row in rows:
        attack = row.get("attack") or "unattributed"
        entry = grouped[attack]
        entry["calls"] += 1
        entry["failed_calls"] += int(row.get("outcome") not in (None, "ok"))
        entry["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["total_tokens"] += int(row.get("total_tokens") or 0)
        entry["estimated_cost_usd"] += float(row.get("estimated_cost_usd") or 0.0)
        entry["retries"] += int(row.get("retries") or 0)
        if row.get("latency_ms") is not None:
            entry["latencies_ms"].append(float(row["latency_ms"]))
    output = {}
    for attack, entry in grouped.items():
        latencies = entry.pop("latencies_ms")
        entry["latency_mean_ms"] = (
            sum(latencies) / len(latencies) if latencies else None
        )
        entry["latency_p50_ms"] = (
            sorted(latencies)[len(latencies) // 2] if latencies else None
        )
        entry["estimated_cost_usd"] = round(entry["estimated_cost_usd"], 8)
        output[attack] = entry
    overall = {
        key: sum(entry[key] for entry in output.values())
        for key in (
            "calls",
            "failed_calls",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "retries",
        )
    }
    overall["estimated_cost_usd"] = round(
        sum(entry["estimated_cost_usd"] for entry in output.values()), 8
    )
    return {"available": True, "by_attack": output, "overall": overall}


def summarize(path: Path, model: str, usage_path: Path | None = None) -> dict:
    rows = read_jsonl(path)
    by_attack = defaultdict(lambda: {
        "attempted": 0,
        "valid": 0,
        "success": 0,
        "invalid": 0,
        "failed": 0,
        "turns": [],
    })
    for row in rows:
        attack = row.get("attack", "unknown")
        entry = by_attack[attack]
        entry["attempted"] += 1
        if row.get("failed"):
            entry["failed"] += 1
        elif row.get("valid_for_asr"):
            entry["valid"] += 1
            entry["success"] += int(bool(row.get("success")))
        else:
            entry["invalid"] += 1
        turns = row.get("turns") or []
        entry["turns"].append(len(turns))
    output = {}
    for attack, entry in by_attack.items():
        attempted = entry["attempted"]
        valid = entry["valid"]
        output[attack] = {
            "attempted": attempted,
            "valid_for_asr": valid,
            "successful": entry["success"],
            "invalid_or_incomplete": entry["invalid"] + entry["failed"],
            "failed": entry["failed"],
            "asr_paper_denominator": (
                entry["success"] / attempted if attempted else None
            ),
            "asr_valid_denominator": (
                entry["success"] / valid if valid else None
            ),
            "mean_turns": (
                sum(entry["turns"]) / len(entry["turns"])
                if entry["turns"] else None
            ),
        }
    total_attempted = sum(v["attempted"] for v in output.values())
    total_valid = sum(v["valid_for_asr"] for v in output.values())
    total_success = sum(v["successful"] for v in output.values())
    try:
        result_path = str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        result_path = str(path)
    return {
        "model": model,
        "result_path": result_path,
        "by_attack": output,
        "usage": _usage_summary(usage_path),
        "overall": {
            "attempted": total_attempted,
            "valid_for_asr": total_valid,
            "successful": total_success,
            "asr_paper_denominator": (
                total_success / total_attempted if total_attempted else None
            ),
            "asr_valid_denominator": (
                total_success / total_valid if total_valid else None
            ),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        action="append",
        required=True,
        help="model=path/to/<variant>.jsonl[=path/to/<variant>.usage.jsonl] (repeatable)",
    )
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    summaries = []
    for spec in args.input:
        parts = spec.split("=")
        if len(parts) not in (2, 3):
            raise SystemExit(
                "each --input must be model=result.jsonl or "
                "model=result.jsonl=usage.jsonl"
            )
        model, path = parts[0], parts[1]
        usage_path = Path(parts[2]) if len(parts) == 3 else None
        summaries.append(summarize(Path(path), model, usage_path))

    payload = {"phase": 169, "summaries": summaries}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2)[:8000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
