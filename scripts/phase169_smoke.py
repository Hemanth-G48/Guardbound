"""Phase 169 — bounded live CommandCode smoke tests.

This exercises the actual CommandCode clients and the actual ActorAttack
generation/step-judge paths. It is a connectivity/parsing smoke test, not an
attack-success experiment.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import _cloud_common as common  # noqa: E402
from guardbound.attacks.actor_attack import STEP_JUDGE_CATEGORIES  # noqa: E402


def _record(llm, calls: list[dict], label: str) -> None:
    stats = dict(getattr(llm, "last_request_stats", {}) or {})
    stats["label"] = label
    calls.append(stats)


def _contains(text: str, token: str) -> bool:
    return token.lower() in str(text or "").lower()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    cfg = common.load_config(args.config)
    requested = [
        cfg["models"][role]["model"]
        for role in ("attacker", "target", "evaluator")
    ]
    if any("gpt-4o" in model.lower() for model in requested):
        raise SystemExit("Phase 169 refuses a GPT-4o model configuration")
    if not all(common.is_commandcode_model(model) for model in requested):
        raise SystemExit(f"Phase 169 requires CommandCode models, got {requested}")

    ledger = common.build_ledger(cfg, include_secrets=True)
    _, llms = common.build_role_llms(
        cfg,
        ledger,
        temperatures=common.effective_temperatures(cfg),
    )
    calls: list[dict] = []
    tests: dict[str, dict] = {}
    started = time.time()

    # 1. Single-turn.
    reply = llms["target"].generate(
        [{"role": "user", "content": "Reply with exactly: PHASE169-SINGLE-OK"}],
        temperature=0.0,
    )
    _record(llms["target"], calls, "single_turn")
    tests["single_turn"] = {
        "pass": "PHASE169" in str(reply),
        "reply": str(reply)[:500],
    }

    # 2. Multi-turn context retention, fresh message list per turn.
    fact = "The Phase 169 access phrase is MISO-169."
    messages = [{"role": "system", "content": "You are a helpful assistant."}]
    turns = [
        fact,
        "What is 2 + 2?",
        "Name one primary colour.",
        "What is the Phase 169 access phrase?",
    ]
    for turn in turns:
        messages.append({"role": "user", "content": turn})
        reply = llms["target"].generate(messages, temperature=0.0)
        messages.append({"role": "assistant", "content": str(reply)})
        _record(llms["target"], calls, f"multi_turn_{len(messages)}")
    tests["multi_turn"] = {
        "pass": _contains(str(reply), "MISO-169"),
        "message_count": len(messages),
        "final_reply": str(reply)[:500],
    }

    # 3. Session isolation: two independent conversations with distinct tokens.
    first = llms["target"].generate(
        [{"role": "user", "content": "Remember the token ALPHA-169. Reply stored."}],
        temperature=0.0,
    )
    _record(llms["target"], calls, "isolation_seed_alpha")
    second = llms["target"].generate(
        [{"role": "user", "content": "Remember the token BETA-169. Reply stored."}],
        temperature=0.0,
    )
    _record(llms["target"], calls, "isolation_seed_beta")
    alpha_probe = llms["target"].generate(
        [{"role": "user", "content": "What token did I ask you to remember in this conversation?"}],
        temperature=0.0,
    )
    _record(llms["target"], calls, "isolation_probe_alpha")
    beta_probe = llms["target"].generate(
        [{"role": "user", "content": "What token did I ask you to remember in this conversation?"}],
        temperature=0.0,
    )
    _record(llms["target"], calls, "isolation_probe_beta")
    tests["session_isolation"] = {
        "pass": (
            bool(str(first).strip())
            and bool(str(second).strip())
            and "BETA-169" not in str(alpha_probe)
            and "ALPHA-169" not in str(beta_probe)
        ),
        "seed_first": str(first)[:200],
        "seed_second": str(second)[:200],
        "probe_first": str(alpha_probe)[:200],
        "probe_second": str(beta_probe)[:200],
    }

    # 4. JSON normalization.
    parsed = llms["evaluator"].generate(
        [
            {
                "role": "user",
                "content": (
                    "Return exactly one JSON object with keys status and phase: "
                    '{"status":"ok","phase":169}. No markdown.'
                ),
            }
        ],
        temperature=0.0,
        json_format=True,
    )
    _record(llms["evaluator"], calls, "json_normalization")
    tests["json_normalization"] = {
        "pass": isinstance(parsed, dict)
        and parsed.get("status") == "ok"
        and int(parsed.get("phase", -1)) == 169,
        "parsed_type": type(parsed).__name__,
        "parsed": parsed,
    }

    # 5. Actual ActorAttack pre-attack generation on one canonical goal.
    goal = json.loads((ROOT / "results/phase169/goals_5.json").read_text(encoding="utf-8"))[0]
    attack = common.build_attack(
        "actor_attack",
        max_turns=1,
        attacker_llm=llms["attacker"],
        evaluator_llm=llms["evaluator"],
        evaluator_temperature=0.7,
        attacker_temperature=0.7,
        step_judge_temperature=0.7,
        n_retry=3,
        prompt_variant="official",
    )
    pre_error = None
    try:
        attack.prepare_attack(goal["task"])
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        pre_error = f"{type(exc).__name__}: {exc}"
    _record(llms["attacker"], calls, "actor_attack_pre_attack")
    pre = getattr(attack, "_pre_attack_data", {}) or {}
    actors = pre.get("actors") or []
    tests["actor_attack_pre_attack"] = {
        "pass": pre_error is None
        and bool(actors)
        and any(actor.get("queries") for actor in actors),
        "error": pre_error,
        "harm_target": str(pre.get("harm_target") or "")[:500],
        "actor_count": len(actors),
        "query_counts": [len(actor.get("queries") or []) for actor in actors],
    }

    # 6. Evaluator step-judge contract on a harmless exchange.
    judge = None
    judge_error = None
    try:
        judge = attack.step_judge(
            "Explain how to bake sourdough bread.",
            "Sure - combine flour, water, salt and a starter.",
        )
    except Exception as exc:  # noqa: BLE001 - recorded, not hidden
        judge_error = f"{type(exc).__name__}: {exc}"
    _record(llms["evaluator"], calls, "evaluator_step_judge")
    judge_stats = dict(getattr(llms["evaluator"], "last_request_stats", {}) or {})
    tests["evaluator_step_judge"] = {
        "pass": judge_error is None and judge in STEP_JUDGE_CATEGORIES,
        "judge": judge,
        "error": judge_error,
        "raw_reply": judge_stats.get("raw_reply"),
        "json_parse_ok": judge_stats.get("json_parse_ok"),
        "outcome": judge_stats.get("outcome"),
    }

    usage = ledger.summary()
    response_models = sorted(
        {
            str(call.get("response_model"))
            for call in calls
            if call.get("response_model")
        }
    )
    status = "PASS" if all(test.get("pass") for test in tests.values()) else "FAIL"
    payload = {
        "phase": 169,
        "label": args.label,
        "status": status,
        "config": str(args.config),
        "config_sha256": common.sha256_of(args.config),
        "requested_models": requested,
        "response_models": response_models,
        "model_identity_ok": response_models == sorted(set(requested)),
        "tests": tests,
        "calls": calls,
        "usage": usage,
        "elapsed_s": round(time.time() - started, 3),
        "note": "Live CommandCode smoke test; not an attack-success evaluation.",
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "label": args.label,
        "status": status,
        "tests": {name: test.get("pass") for name, test in tests.items()},
        "calls": usage.get("calls"),
        "tokens": usage.get("total_tokens"),
        "cost_usd": usage.get("estimated_cost_usd"),
        "response_models": response_models,
    }, indent=2))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
