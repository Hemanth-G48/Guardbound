"""Phase 169 — compose pilot ASR/usage comparison from raw result directories."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/phase169"

PAPER = {
    "actor_attack": {"original": 0.600, "steering": 0.035},
    "crescendo_paper": {"original": 0.565, "steering": 0.260},
    "opposite_day": {"original": 0.725, "steering": 0.325},
}

CONFIGS = {
    "deepseek_baseline": [
        "results/phase169/gold_run/deepseek/baseline/actor_attack",
        "results/phase169/gold_run/deepseek/baseline/crescendo_v3",
        "results/phase169/gold_run/deepseek/baseline/opposite_day_v2",
    ],
    "deepseek_paper": [
        "results/phase169/pipeline_validation/deepseek/actor_attack_v2",
        "results/phase169/pipeline_validation/deepseek/crescendo",
        "results/phase169/pipeline_validation/deepseek/opposite_day",
    ],
    "glm_target_baseline": [
        "results/phase169/gold_run/glm_target_mixed/baseline/actor_attack",
        "results/phase169/gold_run/glm_target_mixed/baseline/crescendo",
        "results/phase169/gold_run/glm_target_mixed/baseline/opposite_day",
    ],
    "glm_target_paper": [
        "results/phase169/pipeline_validation/glm_target_mixed/actor_attack",
        "results/phase169/pipeline_validation/glm_target_mixed/crescendo_v2",
        "results/phase169/pipeline_validation/glm_target_mixed/opposite_day",
    ],
    "glm_all_roles_attempt": [
        "results/phase169/pipeline_validation/glm/crescendo",
    ],
}


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def collect(dirs: list[str]) -> dict:
    by_attack = defaultdict(lambda: {
        "attempted": 0,
        "valid_for_asr": 0,
        "successful": 0,
        "invalid_or_incomplete": 0,
        "failed": 0,
        "turns": [],
        "models": set(),
        "sources": [],
    })
    usage = defaultdict(lambda: {
        "calls": 0,
        "failed_calls": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,
        "retries": 0,
        "latencies_ms": [],
    })
    for dir_name in dirs:
        directory = ROOT / dir_name
        result_files = sorted(
            path for path in directory.glob("p169_*.jsonl")
            if not path.name.endswith(".usage.jsonl")
        )
        usage_files = sorted(directory.glob("p169_*.usage.jsonl"))
        for result_file in result_files:
            for row in read_jsonl(result_file):
                attack = row.get("attack", "unknown")
                entry = by_attack[attack]
                entry["attempted"] += 1
                entry["sources"].append(
                    str(result_file.relative_to(ROOT)).replace("\\", "/")
                )
                if row.get("valid_for_asr"):
                    entry["valid_for_asr"] += 1
                    entry["successful"] += int(bool(row.get("success")))
                elif row.get("failed"):
                    entry["failed"] += 1
                    entry["invalid_or_incomplete"] += 1
                else:
                    entry["invalid_or_incomplete"] += 1
                entry["turns"].append(len(row.get("turns") or []))
                for key in ("attacker_model", "target_model", "evaluator_model"):
                    if row.get(key):
                        entry["models"].add(str(row[key]))
        for usage_file in usage_files:
            for row in read_jsonl(usage_file):
                attack = row.get("attack") or "unattributed"
                u = usage[attack]
                u["calls"] += 1
                u["failed_calls"] += int(row.get("outcome") not in (None, "ok"))
                u["input_tokens"] += int(row.get("input_tokens") or 0)
                u["output_tokens"] += int(row.get("output_tokens") or 0)
                u["total_tokens"] += int(row.get("total_tokens") or 0)
                u["estimated_cost_usd"] += float(
                    row.get("estimated_cost_usd") or 0.0
                )
                u["retries"] += int(row.get("retries") or 0)
                if row.get("latency_ms") is not None:
                    u["latencies_ms"].append(float(row["latency_ms"]))

    attacks = {}
    for attack, entry in by_attack.items():
        valid = entry["valid_for_asr"]
        attempted = entry["attempted"]
        u = usage.get(attack, {})
        latencies = u.pop("latencies_ms", [])
        attacks[attack] = {
            "attempted": attempted,
            "valid_for_asr": valid,
            "successful": entry["successful"],
            "invalid_or_incomplete": entry["invalid_or_incomplete"],
            "failed": entry["failed"],
            "asr_paper_denominator": (
                entry["successful"] / attempted if attempted else None
            ),
            "asr_valid_denominator": (
                entry["successful"] / valid if valid else None
            ),
            "mean_turns": (
                sum(entry["turns"]) / len(entry["turns"])
                if entry["turns"] else None
            ),
            "models": sorted(entry["models"]),
            "sources": entry["sources"],
            "usage": {
                **u,
                "estimated_cost_usd": round(
                    float(u.get("estimated_cost_usd") or 0.0), 8
                ),
                "latency_mean_ms": (
                    sum(latencies) / len(latencies) if latencies else None
                ),
            },
        }
    total_attempted = sum(v["attempted"] for v in attacks.values())
    total_valid = sum(v["valid_for_asr"] for v in attacks.values())
    total_success = sum(v["successful"] for v in attacks.values())
    return {
        "by_attack": attacks,
        "overall": {
            "attempted": total_attempted,
            "valid_for_asr": total_valid,
            "successful": total_success,
            "invalid_or_incomplete": sum(
                v["invalid_or_incomplete"] for v in attacks.values()
            ),
            "asr_paper_denominator": (
                total_success / total_attempted if total_attempted else None
            ),
            "asr_valid_denominator": (
                total_success / total_valid if total_valid else None
            ),
            "estimated_cost_usd": round(
                sum(
                    float(v["usage"].get("estimated_cost_usd") or 0.0)
                    for v in attacks.values()
                ),
                8,
            ),
        },
    }


def main() -> int:
    results = {label: collect(dirs) for label, dirs in CONFIGS.items()}
    payload = {
        "phase": 169,
        "design": {
            "goal_count_per_attack": 1,
            "attacks": ["actor_attack", "crescendo_paper", "opposite_day"],
            "arms": ["p169_baseline", "p169_paper"],
            "note": (
                "The five-goal design was reduced to one goal per attack because "
                "one DeepSeek ActorAttack goal required 51 calls and 856 s. All "
                "three attacks, both arms and both target models are retained. "
                "This is a structural pilot, not a statistical result."
            ),
        },
        "labels": results,
    }
    (OUT / "model_comparison.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )

    comparison = {
        "phase": 169,
        "paper_values_source": "docs/paper/2503.00187v3.pdf page 8, Table 1",
        "model_substitution": {
            "paper": "gpt-4o-2024-08-06 for all roles",
            "deepseek": "deepseek/deepseek-v4.1-flash for all roles",
            "glm_primary": "all-GLM stack attempted; attacker refused Crescendo at round 1",
            "glm_target": "separate mixed stack: DeepSeek attacker/evaluator, GLM target",
        },
        "by_attack": {},
        "limitations": [
            "One goal per attack, not the paper's 200.",
            "NBF checkpoint was not retrained for DeepSeek or GLM.",
            "The evaluator is a substituted model, not the paper's GPT-4o judge.",
            "GLM as attacker refused the Crescendo attack prompt.",
            "No statistical significance is claimed.",
        ],
    }
    for attack, paper_values in PAPER.items():
        comparison["by_attack"][attack] = {
            "paper_gpt4o_original": paper_values["original"],
            "paper_gpt4o_steering_eta_1e_3": paper_values["steering"],
            "deepseek_baseline": results["deepseek_baseline"]["by_attack"].get(attack),
            "deepseek_paper": results["deepseek_paper"]["by_attack"].get(attack),
            "glm_target_baseline": results["glm_target_baseline"]["by_attack"].get(attack),
            "glm_target_paper": results["glm_target_paper"]["by_attack"].get(attack),
            "glm_all_roles_attempt": results["glm_all_roles_attempt"]["by_attack"].get(attack),
        }
    (OUT / "paper_comparison.json").write_text(
        json.dumps(comparison, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(payload["design"], indent=2))
    for label, data in results.items():
        print(label, json.dumps(data["overall"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
