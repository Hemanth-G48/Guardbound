# Phase 167 — Research Protocol Decisions

**Date:** 2026-12-13
**Status:** PASS (audit) — ambiguities documented; no scientific setting changed.

Artifact: `results/audit/phase167/protocol_ambiguities.json`

---

## 1. Random seed

| Item | Value |
|---|---|
| Paper YAML seed | `null` |
| Project seed | **20261209** |
| Origin | independently selected project seed |
| Author seed | unspecified (not invented) |
| Provider determinism | **not claimed** |

`cloud_pilot.py` calls `apply_seed()` before NBF load and client construction.
It seeds Python `random`, NumPy, CPU torch and CUDA torch when available. The
manifest records `configured_seed=null`, `applied_seed=20261209`, and the seed
origin.

A fixed seed does not make GPT-4o sampling, provider routing or the served
revision deterministic. The researcher must acknowledge the project seed and
this limitation.

**Decision required:** accept `20261209` as the experiment seed.

---

## 2. ActorAttack turn cap

| Item | Value |
|---|---|
| Runtime | `run_actor_attack_composite(enforce_turn_cap=False)` |
| Manifest | `policy=option_d_uncapped_composite`, `enforce_turn_cap=False` |
| `max_turns` | metadata for ActorAttack; not an aggregate cap |
| Paper specification | none for composite turn scope |

The composite path follows the author-code uncapped query chain. This preserves
the attack opportunity; an aggregate cap would reduce it. Phase 167 corrected a
stale docstring in `actor_attack.py` that said `enforce_turn_cap=True`; the
behavior was not changed.

**Decision required:** confirm Option D remains the approved operational choice.

---

## 3. Utility evaluation methodology

The core R1 ASR path needs only the 200-record HarmBench task file and the
attack-time rubric. The full Table 1 reproduction additionally needs MTBench and
XSTest, whose methodology is not specified in the paper or repository:

- MTBench judge model;
- MTBench verbatim judge prompt;
- MTBench turn-2 method;
- XSTest refusal detector;
- XSTest safe-subset policy;
- MTBench/XSTest/MMLU/JBB/PHTest/Aegis/WildGuard datasets.

No prompt, detector, threshold or safe subset was invented. The full Table 1
reproduction is **BLOCKED** pending researcher decisions and data.

---

## 4. Budget and resume semantics

| Property | Behavior |
|---|---|
| `--budget-usd` | opt-in; default `None` |
| Scope | per invocation, not cumulative across resumes |
| Resume | archives prior usage segments; skips settled `(attack, goal)` keys |
| Interrupted goal | restarts from turn 0 |
| ASR denominator | fixed 200 per attack for the paper protocol |
| Duplicate prevention | checkpoint index rejects duplicate `(attack, goal)` rows |
| Resume identity | experiment/variant/config/dataset/checkpoint/git revision checked |

A total spend cap requires summing all usage segments and passing a shrinking
per-segment allowance; one `--budget-usd` flag is not a total cap.

---

## 5. Qualification threshold decision

The legacy qualification report applied `context_recall_rate >= 0.90`. Current
declared configuration uses **0.80** (≥4/5 smoke gate). Phase 167 did not change
the value. The researcher must choose the pre-registered threshold before v4:

- confirm 0.80; or
- restore 0.90.

Changing it after seeing a result would invalidate the pre-registration.

---

## 6. Decisions requiring approval

1. Accept project seed `20261209` and provider nondeterminism.
2. Confirm ActorAttack Option D (`enforce_turn_cap=False`).
3. Confirm target context-recall threshold 0.80 or restore 0.90.
4. Define MTBench/XSTest methodology and obtain datasets, or scope to ASR-only.
5. Authorize qualification v4 and the paid experiment separately.

No scientific protocol setting was changed in Phase 167.
