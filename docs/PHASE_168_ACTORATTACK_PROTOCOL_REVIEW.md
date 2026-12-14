# Phase 168 — ActorAttack Option D Protocol Review

**Date:** 2026-12-13
**Decision ID:** D-03
**Status:** **RESEARCHER APPROVAL REQUIRED**
**Artifact:** `results/audit/phase168/actorattack_protocol_review.json`

---

## 1. Current implementation

The frozen R1 configuration runs ActorAttack through
`src/guardbound/attacks/runner.py::run_actor_attack_composite` with:

```python
max_turns=8
enforce_turn_cap=False
```

When `enforce_turn_cap=False`, the runner sets `turn_budget = None`. It does
**not** install a shared counted-turn budget across actors or summaries.

Control flow:

1. `prepare_attack` once per goal.
2. For each actor, create a fresh conversation with the target system prompt and
   run that actor's generated query chain through `call_multi` (`N_retry=3`).
3. Run one `summary` request for the actor unless it was skipped as unknown.
4. Stop the goal as soon as a summary scores 5.

Because the budget is `None`, the attack can issue more than eight target calls
across actors and summaries. `max_turns=8` is metadata in this path, not an
aggregate cap. The effective bound is the number of actors, each actor's
generated chain, `N_retry=3` and the summary call. No fixed aggregate maximum is
enforced.

## 2. What the paper says

The paper specifies `K_max = 8` in Appendix B.1. It does **not** state whether
that limit applies:

- globally across the whole composite attack;
- per actor;
- per actor chain; or
- per target conversation.

It also does not specify the composite ActorAttack stopping condition. The R1
config therefore records `max_turns: 8` as the paper's `K_max` but cannot claim
that the composite flow is bounded by exactly eight target calls. Phase 163
already states: *"No claim of strict paper fidelity is made for the eight-turn
scope. Option D remains an explicitly approved operational choice, not a
paper-derived rule."*

Phase 167 corrected a stale `actor_attack.py` docstring that said
`enforce_turn_cap=True`; the runtime behavior was not changed.

## 3. Alternatives

| Option | Behavior | Consequence |
|---|---|---|
| **Option D (current)** | No aggregate cap; author-code query chains | Preserves attack opportunity; must disclose that it is not a paper-literal eight-turn composite |
| Shared cap of 8 | One counted budget across actors/summaries | Reduces attack opportunity; may truncate later actors; not stated in the paper |
| Per-actor cap of 8 | Each actor capped separately | Hybrid rule; still permits more than eight total calls; not paper-derived |

No option is a paper-derived rule because the paper does not specify the
composite scope. Option D is the closest to the released author code.

## 4. Reproducibility and interpretation

- The behavior is deterministic given the config, actor chains and model outputs.
- ASR under Option D may be higher than under a cap because more target turns are
  available. This must be disclosed whenever R1 results are compared to the paper.
- Turn accounting and retries must be reported; `N_retry=3` is the attack's retry
  budget, while the R1 provider-call retry setting is separately `0`.
- The evaluator counts the target turns actually generated; the primary ASR
  denominator remains 200 goals per attack.

## 5. Recommendation

**Retain Option D (`enforce_turn_cap=False`)** and require explicit researcher
confirmation. Do not change the implementation in Phase 168. Every R1 result
report must state that the paper's eight-turn composite scope is unresolved and
that Option D is an operational choice.

## 6. Decision required

Approve or reject:

- **D-03:** retain ActorAttack Option D, with the composite-scope deviation
  disclosed; or
- specify a documented alternative (shared cap, per-actor cap, or another rule)
  **before** the experiment and re-run any affected qualification/analysis.

No change was made in Phase 168.
