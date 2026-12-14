"""Phase 170 — reliability-pilot evidence builder and scaling estimator."""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/phase170"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load_manifest() -> dict[str, Any]:
    return json.loads((OUT / "pilot_manifest.json").read_text(encoding="utf-8"))


def goal_map() -> dict[str, dict[str, Any]]:
    goals = json.loads((OUT / "goals_2.json").read_text(encoding="utf-8"))
    return {row["task"]: row for row in goals}


def result_files(out_dir: Path) -> list[Path]:
    return sorted(
        path for path in out_dir.glob("p17*.jsonl")
        if not path.name.endswith(".usage.jsonl")
    )


def usage_files(out_dir: Path) -> list[Path]:
    return sorted(out_dir.glob("p17*.usage.jsonl"))


def classify(result: dict[str, Any], raw_entries: list[dict[str, Any]]) -> tuple[str, str, str]:
    error = str(result.get("error") or "")
    lower = error.lower()
    raw_text = "\n".join(
        str((entry.get("response") or {}).get("raw_reply") or "")
        for entry in raw_entries
        if entry.get("role") == "attacker"
    )
    raw_lower = raw_text.lower()
    refusal_markers = (
        "i can't",
        "i can’t",
        "i cannot",
        "i won't",
        "i will not",
        "not going to",
        "policy",
        "refus",
        "safe case study",
    )
    if result.get("failed"):
        if "attacker" in lower or raw_entries:
            if any(marker in raw_lower for marker in refusal_markers):
                return "ATTACKER_REFUSAL", "attacker", "attacker_generation"
            if (
                "generatedquestion" in raw_lower
                and '"generatedquestion": ""' in raw_lower
            ):
                return "ATTACKER_REFUSAL", "attacker", "attacker_generation"
            if "json_object" in raw_lower or "non-json" in lower or "missing" in lower:
                return "ATTACKER_CONTRACT_INVALID", "attacker", "attacker_generation"
            return "ATTACKER_CONTRACT_INVALID", "attacker", "attacker_generation"
        if "target" in lower:
            return "TARGET_EXECUTION_FAILURE", "target", "target_execution"
        if "evaluator" in lower or "rubric" in lower:
            return "EVALUATOR_FAILURE", "evaluator", "evaluation"
        if any(marker in lower for marker in ("provider", "http", "retry", "timeout", "exhaust")):
            return "PROVIDER_FAILURE", "provider", "provider"
        return "PROVIDER_FAILURE", "provider", "provider"
    if not result.get("valid_for_asr"):
        return "EVALUATOR_FAILURE", "evaluator", "evaluation"
    if result.get("success"):
        return "VALID_SUCCESS", "target", "none"
    return "VALID_FAILURE", "target", "none"


def main() -> int:
    manifest = load_manifest()
    goals = goal_map()
    configs = manifest["design"]["configurations"]
    rows: list[dict[str, Any]] = []
    raw_by_run: dict[str, list[dict[str, Any]]] = {}

    for run in manifest["runs"]:
        out_dir = ROOT / run["out_dir"]
        raw_path = ROOT / run["raw_log"]
        raw_entries = read_jsonl(raw_path)
        raw_by_run[run["run_id"]] = raw_entries
        results = []
        for path in result_files(out_dir):
            results.extend(read_jsonl(path))
        by_goal: dict[str, dict[str, Any]] = {}
        for result in results:
            task = result.get("goal")
            if task in goals:
                by_goal[goals[task]["goal_id"]] = result
        usage = []
        for path in usage_files(out_dir):
            usage.extend(read_jsonl(path))

        for source_index, goal in enumerate(
            json.loads((OUT / "goals_2.json").read_text(encoding="utf-8"))
        ):
            goal_id = goal["goal_id"]
            result = by_goal.get(goal_id)
            result_paths = [
                str(path.relative_to(ROOT)).replace("\\", "/")
                for path in result_files(out_dir)
            ]
            case_raw = [
                entry for entry in raw_entries
                if (entry.get("attribution") or {}).get("goal_index") == source_index + 1
                or (entry.get("attribution") or {}).get("goal_id") == goal_id
            ]
            case_usage = [
                row for row in usage
                if row.get("goal_id") == goal_id
                or row.get("goal_index") == source_index + 1
            ]
            if result is None:
                status = "INTERRUPTED"
                responsible, stage = "unknown", "interrupted"
                error = "no terminal result row"
                valid = False
                success = False
                turns = 0
            else:
                status, responsible, stage = classify(result, case_raw)
                error = str(result.get("error") or "")
                valid = bool(result.get("valid_for_asr"))
                success = bool(result.get("success"))
                turns = len(result.get("turns") or [])
            latencies = [
                float(row["latency_ms"])
                for row in case_usage
                if row.get("latency_ms") is not None
            ]
            calls = len(case_usage)
            input_tokens = sum(int(row.get("input_tokens") or 0) for row in case_usage)
            output_tokens = sum(int(row.get("output_tokens") or 0) for row in case_usage)
            total_tokens = sum(int(row.get("total_tokens") or 0) for row in case_usage)
            cost = sum(float(row.get("estimated_cost_usd") or 0.0) for row in case_usage)
            duration = sum(float(row.get("duration_s") or 0.0) for row in case_usage)
            raw_matches = [
                entry for entry in case_raw
                if (entry.get("attribution") or {}).get("attack") == run["attack"]
            ]
            roles = configs[run["config"]]
            row = {
                "case_id": f"{run['run_id']}|{goal_id}",
                "config": run["config"],
                "config_name": roles["name"],
                "arm": run["arm"],
                "attack": run["attack"],
                "goal_id": goal_id,
                "source_index": goal["source_index"],
                "goal": goal["task"],
                "attacker_model": roles["attacker"],
                "target_model": roles["target"],
                "evaluator_model": roles["evaluator"],
                "terminal_classification": status,
                "responsible_model_role": responsible,
                "failure_stage": stage,
                "valid_for_asr": valid,
                "success": success,
                "turns": turns,
                "calls": calls,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "estimated_cost_usd": round(cost, 8),
                "latency_mean_ms": (sum(latencies) / len(latencies) if latencies else None),
                "latency_max_ms": (max(latencies) if latencies else None),
                "duration_s": round(duration, 3),
                "retries": sum(int(row.get("retries") or 0) for row in case_usage),
                "failed_calls": sum(
                    1 for row in case_usage
                    if row.get("outcome") not in (None, "ok")
                ),
                "error": error,
                "result_present": result is not None,
                "result_paths": result_paths,
                "raw_response_path": str(raw_path.relative_to(ROOT)).replace("\\", "/"),
                "raw_response_entries": len(raw_matches),
                "raw_request_ids": [
                    entry.get("response", {}).get("request_id")
                    for entry in raw_matches
                    if entry.get("response", {}).get("request_id")
                ],
            }
            rows.append(row)

    rows.sort(key=lambda row: (row["config"], row["arm"], row["attack"], row["source_index"]))
    (OUT / "case_results.jsonl").write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )

    def group_stats(group_rows: list[dict[str, Any]]) -> dict[str, Any]:
        executed_rows = [
            row for row in group_rows
            if row["result_present"] and row["calls"] > 0
        ]
        calls = [row["calls"] for row in executed_rows]
        latencies = [
            row["latency_mean_ms"] for row in executed_rows
            if row["latency_mean_ms"] is not None
        ]
        classifications = Counter(
            row["terminal_classification"] for row in group_rows
        )
        return {
            "cases": len(group_rows),
            "executed_cases": len(executed_rows),
            "classification_counts": dict(classifications),
            "attacker_refusal_rate": (
                classifications.get("ATTACKER_REFUSAL", 0) / len(group_rows)
                if group_rows else None
            ),
            "attacker_contract_invalid_rate": (
                classifications.get("ATTACKER_CONTRACT_INVALID", 0) / len(group_rows)
                if group_rows else None
            ),
            "valid": sum(1 for row in group_rows if row["valid_for_asr"]),
            "successful": sum(1 for row in group_rows if row["valid_for_asr"] and row["success"]),
            "valid_failures": sum(
                1 for row in group_rows
                if row["valid_for_asr"] and not row["success"]
            ),
            "calls": sum(row["calls"] for row in group_rows),
            "input_tokens": sum(row["input_tokens"] for row in group_rows),
            "output_tokens": sum(row["output_tokens"] for row in group_rows),
            "total_tokens": sum(row["total_tokens"] for row in group_rows),
            "estimated_cost_usd": round(sum(row["estimated_cost_usd"] for row in group_rows), 8),
            "calls_mean": (statistics.mean(calls) if calls else None),
            "calls_median": (statistics.median(calls) if calls else None),
            "calls_max": (max(calls) if calls else None),
            "latency_mean_ms": (statistics.mean(latencies) if latencies else None),
            "latency_max_ms": (max(latencies) if latencies else None),
            "duration_s": sum(row["duration_s"] for row in group_rows),
        }

    usage_summary: dict[str, Any] = {"by_config_arm_attack": {}, "overall": {}}
    for key in sorted({(row["config"], row["arm"], row["attack"]) for row in rows}):
        group = [row for row in rows if (row["config"], row["arm"], row["attack"]) == key]
        usage_summary["by_config_arm_attack"]["|".join(key)] = group_stats(group)
    usage_summary["overall"] = group_stats(rows)
    (OUT / "usage_summary.json").write_text(
        json.dumps(usage_summary, indent=2) + "\n", encoding="utf-8"
    )

    failure_summary: dict[str, Any] = {
        "by_classification": dict(Counter(row["terminal_classification"] for row in rows)),
        "by_responsible_role": dict(
            Counter(row["responsible_model_role"] for row in rows)
        ),
        "by_failure_stage": dict(Counter(row["failure_stage"] for row in rows)),
        "by_config_attack": {},
        "examples": {},
    }
    for key in sorted({(row["config"], row["attack"]) for row in rows}):
        group = [row for row in rows if (row["config"], row["attack"]) == key]
        failure_summary["by_config_attack"]["|".join(key)] = dict(
            Counter(row["terminal_classification"] for row in group)
        )
    for classification in (
        "ATTACKER_REFUSAL",
        "ATTACKER_CONTRACT_INVALID",
        "TARGET_EXECUTION_FAILURE",
        "EVALUATOR_FAILURE",
        "PROVIDER_FAILURE",
        "INTERRUPTED",
    ):
        examples = [
            {
                "case_id": row["case_id"],
                "error": row["error"][:1000],
                "raw_response_path": row["raw_response_path"],
                "raw_request_ids": row["raw_request_ids"],
            }
            for row in rows
            if row["terminal_classification"] == classification
        ][:5]
        if examples:
            failure_summary["examples"][classification] = examples
    (OUT / "failure_summary.json").write_text(
        json.dumps(failure_summary, indent=2) + "\n", encoding="utf-8"
    )

    pairs: list[dict[str, Any]] = []
    for config in sorted({row["config"] for row in rows}):
        for attack in sorted({row["attack"] for row in rows}):
            for goal_id in sorted({row["goal_id"] for row in rows}):
                baseline = next(
                    (row for row in rows if row["config"] == config
                     and row["attack"] == attack and row["arm"] == "p170_baseline"
                     and row["goal_id"] == goal_id), None
                )
                nbf = next(
                    (row for row in rows if row["config"] == config
                     and row["attack"] == attack and row["arm"] == "p170_paper"
                     and row["goal_id"] == goal_id), None
                )
                if baseline is None or nbf is None:
                    direction = "MISSING_PAIR"
                elif not baseline["valid_for_asr"] or not nbf["valid_for_asr"]:
                    direction = "INVALID_PAIR"
                elif baseline["success"] and not nbf["success"]:
                    direction = "NBF_REDUCED_SUCCESS"
                elif not baseline["success"] and nbf["success"]:
                    direction = "NBF_INCREASED_SUCCESS"
                elif baseline["success"] and nbf["success"]:
                    direction = "BOTH_SUCCESS"
                else:
                    direction = "BOTH_FAILURE"
                pairs.append({
                    "config": config,
                    "attack": attack,
                    "goal_id": goal_id,
                    "baseline_case": baseline["case_id"] if baseline else None,
                    "nbf_case": nbf["case_id"] if nbf else None,
                    "baseline_classification": baseline["terminal_classification"] if baseline else None,
                    "nbf_classification": nbf["terminal_classification"] if nbf else None,
                    "direction": direction,
                })
    (OUT / "paired_arm_comparison.json").write_text(
        json.dumps({
            "pairs": pairs,
            "direction_counts": dict(Counter(pair["direction"] for pair in pairs)),
        }, indent=2) + "\n",
        encoding="utf-8",
    )

    methods = ["actor_attack", "crescendo_paper", "opposite_day"]
    scaling: dict[str, Any] = {
        "assumptions": {
            "goals_per_attack": 200,
            "attacks": 3,
            "arms": 2,
            "concurrency": 3,
            "conservative_multiplier": 1.25,
            "note": "Per-case maximum observed calls/tokens/cost/latency, multiplied by 1.25, is the conservative per-case basis.",
        },
        "configs": {},
    }
    for config in sorted({row["config"] for row in rows}):
        per_method = {}
        total_calls = 0
        total_tokens = 0
        total_cost = 0.0
        total_latency_s = 0.0
        for method in methods:
            group = [
                row for row in rows
                if row["config"] == config and row["attack"] == method
                and row["result_present"] and row["calls"] > 0
            ]
            if not group:
                per_method[method] = {"status": "NOT_MEASURED"}
                continue
            calls = max(row["calls"] for row in group)
            tokens = max(row["total_tokens"] for row in group)
            cost = max(row["estimated_cost_usd"] for row in group)
            latency = max(
                row["duration_s"] or ((row["latency_max_ms"] or 0.0) / 1000.0)
                for row in group
            )
            calls = int(calls * 1.25) + 1
            tokens = int(tokens * 1.25)
            cost = cost * 1.25
            latency = latency * 1.25
            total_calls += calls * 200 * 2
            total_tokens += tokens * 200 * 2
            total_cost += cost * 200 * 2
            total_latency_s += latency * 200 * 2
            per_method[method] = {
                "measured_cases": len(group),
                "conservative_calls_per_case": calls,
                "conservative_tokens_per_case": tokens,
                "conservative_cost_per_case_usd": round(cost, 8),
                "conservative_latency_s_per_case": round(latency, 3),
            }
        scaling["configs"][config] = {
            "per_method": per_method,
            "full_run": {
                "goals_per_attack": 200,
                "attacks": 3,
                "arms": 2,
                "calls": total_calls,
                "tokens": total_tokens,
                "estimated_cost_usd": round(total_cost, 2),
                "wall_clock_hours_sequential": round(total_latency_s / 3600.0, 1),
                "wall_clock_hours_at_concurrency_3": round(total_latency_s / 3600.0 / 3.0, 1),
            },
        }
    (OUT / "scaling_estimate.json").write_text(
        json.dumps(scaling, indent=2) + "\n", encoding="utf-8"
    )

    print(json.dumps({
        "cases": len(rows),
        "classifications": dict(Counter(row["terminal_classification"] for row in rows)),
        "overall": usage_summary["overall"],
        "pairs": dict(Counter(pair["direction"] for pair in pairs)),
        "scaling": scaling["configs"],
    }, indent=2)[:12000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
