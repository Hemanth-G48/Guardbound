# Phase 167 — Execution Gate Hardening

**Date:** 2026-12-13
**Status:** PASS — no known repository CLI can launch the full R1 paper
experiment outside `cloud_pilot.py`.

Artifact: `results/audit/phase167/execution_gate_audit.json`

---

## 1. Policy

`cloud_pilot.py` remains the **only authoritative R1 paper path**. It requires:

- a QUALIFIED `qualification.v4` report;
- a review decision when triggered;
- explicit `--confirm-paid-request`;
- the provider credential;
- a valid limit / full-scope run.

Phase 167 adds one shared guard in `scripts/_cloud_common.py`:

```python
common.check_legacy_scope(script, models, limit, mock=..., dry_run=...)
```

The guard **fails closed** for legacy/development entry points:

| Condition | Result |
|---|---|
| `--mock` / `--dry-run` | allowed; no paid request |
| exact R1 model (`gpt-4o-2024-08-06`) | `QualificationError`; use cloud_pilot |
| no `--limit` | unbounded campaign refused |
| `--limit > 10` | refused; use cloud_pilot |
| bounded non-R1 live run | allowed as legacy development |

There is no second qualification implementation. The R1 client-layer gate
(`paid_authorization.py`) remains authoritative and unchanged.

---

## 2. Protected entry points

| Entry point | Before | After |
|---|---|---|
| `cloud_pilot.py` | gated | gated (unchanged) |
| `run_attacks.py` | R1 client gate only; no full-scope guard | main guard; R1/unbounded refused |
| `run_paper_experiment.py` | unbounded local run possible | bounded non-R1 only |
| `run_full_evaluation.py` | full 200-behavior run after client gate | live R1 judge run blocked; dry-run allowed |
| `run_evaluation.py` | default 200-task run after paid confirmation | R1/default-200 blocked; bounded non-R1 only |
| `run_baseline_evals.py` | R1 judge path | main guard; live R1 judge path blocked |
| `run_reproduction.py` | unbounded local/cloud run possible | main guard; R1/unbounded refused |
| `run_experiments.py` | full live matrix by default | requires `--smoke`/`--dry-run` or explicit local override |
| `run_all.py` | full stages possible | requires `--smoke` or explicit local override |
| `build_conversations.py` | full 1,000-goal generation | bounded non-R1 only |

Component judges/evaluations (`judge_asr.py`, `judge_conversations.py`,
`eval_mmlu.py`, `eval_mtbench.py`, `eval_over_refusal.py`,
`bench_guardrails.py`) are classified as **component/non-paper**, not full
paper-execution paths. They still use the existing paid/R1 client gate.

---

## 3. Direct invocation

The new scope guard is in each **CLI main**. Direct Python calls to
`run_attacks.make_target_llm`, `run_attacker_llm`, or
`run_reproduction.make_llm` still go through the existing client-layer
qualification/review gate: an R1 call without a QUALIFIED v4 identity raises
`QualificationError` before any provider request. The guard was intentionally
not duplicated inside those functions because existing authorization-identity
tests exercise the factory path directly.

A custom Python script can still call `build_paid_chat_llm` directly, but that
constructor retains the authoritative R1 qualification/review gate.

---

## 4. Manual fail-closed evidence

Offline probes (no provider call):

```
run_attacks --target gpt-4o-2024-08-06 --limit 5
  -> QualificationError: legacy/development entry point; use cloud_pilot

run_evaluation --target-model gpt-4o-2024-08-06 --num-tasks 200
  -> QualificationError: use cloud_pilot

run_full_evaluation --target-model gpt-4o --num-behaviors 200
  -> QualificationError: R1 judge; use cloud_pilot

run_paper_experiment --mode baseline (no --limit)
  -> unbounded live campaign refused

run_reproduction --mode A (no --limit)
  -> unbounded live campaign refused

run_baseline_evals --variant original (no --limit)
  -> QualificationError: R1 judge; use cloud_pilot

run_experiments --exp ALL (no --smoke/--dry-run)
  -> full local matrix refused

run_all (no --smoke)
  -> full local matrix refused
```

No paid request was made in any probe.

---

## 5. Tests

- `tests/test_phase167_authorization.py`: **15 passed**
  - R1 model blocked
  - unbounded blocked
  - over-cap blocked
  - bounded non-R1 allowed
  - mock/dry-run allowed
  - direct `make_target_llm` R1 blocked
  - direct mock allowed
  - missing/legacy/malformed qualification evidence fails closed
  - threshold decision is config-driven
  - actor payload `delivery_type` semantics
- `tests/test_phase43_corrective.py`: **72 passed** combined with the new tests
  after preserving the existing `QualificationError` contract.
- Full suite (4 host-environment tests deselected): **3165 passed, 12 skipped,
  4 deselected**.

---

## 6. Residual risk

A custom Python script can still call `build_paid_chat_llm` directly, but that
constructor still requires the existing R1 qualification/review identity. No
known repository CLI can launch the full R1 paper experiment outside
`cloud_pilot.py`. No qualification gate was weakened.

**Authorization gate hardening: PASS.**
