# Phase 150 — Executive Report

**Status:** PARTIAL — offline readiness audit complete; real qualification blocked
**Date:** 2026-12-09 · **HEAD:** `e36f092`
**Paid calls:** 0 · **Probes:** 0 · **R1 experiments:** 0

---

## 1. Stage summary

| Stage                                     | Result                            |
| ----------------------------------------- | --------------------------------- |
| Stage 0 — Preflight                       | **COMPLETE**                      |
| Stage 1 — CUDA verification + parity      | **COMPLETE — reproduced exactly** |
| Stage 2 — Frozen artifacts + protocol     | **COMPLETE — all hashes match**   |
| Stage 3 — Producer audit                  | **COMPLETE — 14/14 checks**       |
| Stage 4 — Identity + credential preflight | **COMPLETE — both UNAVAILABLE**   |
| Stage 5 — Authorization gate              | **PRESENTED — awaiting approval** |
| Stage 6 — Real probe execution            | **NOT STARTED**                   |
| Stage 7 — Verdict                         | **BLOCKED**                       |

---

## 2. What the audit established

### Parity is real and reproducible

Re-ran the CPU/GPU comparison from scratch rather than trusting Phase 149. Every
number matched bit-for-bit:

```text
embedding max abs diff   2.980e-07   (tolerance 1e-4)
embedding min cosine     1.000000    (tolerance 0.99999)
NBF native max abs diff  1.192e-07
NBF end-to-end max diff  1.639e-06
decisions                25/25 matching, 0 flipped
                        (18 admit, 7 reject)
```

No decision flipped. The closest input sits `6.16e-04` from the decision
boundary against a maximum observed difference of `1.64e-06` — a **376×** margin.
Tolerances were fixed in Phase 149 and were not widened.

### The producer sequence is correct

Verified by source offset that the report is signed **after** usage flush, ledger
append, and final body assembly:

```text
flush usage (1609) → ledger append (3380) → sign (4276) → write (4543)
```

Fourteen adversarial checks confirm the producer refuses offline mocks, synthetic
markers (including nested), non-PASS statuses, missing records, and v2 without an
operator key — while accepting a clean probe set.

### Everything frozen is intact

Eight of eight hashes match, including the v4 gate and all historical v1
artifacts. The seed policy is `20261209`, applied at runtime, with the frozen YAML
still declaring `seed: null`.

---

## 3. Resolved during this phase

**`.venv-parity` could not run the qualification producer.** The full suite in
that environment aborted with 20 collection errors:

```text
ModuleNotFoundError: No module named 'openai'
```

The venv was built in Phase 149 for embedding parity only. With owner approval I
installed the missing dependencies **into `.venv-parity` only**:

```text
openai 3.66.0 · pandas 3.1.2 · anthropic 2.18.0 ·
accelerate 1.16.0 · datasets 5.2.0 · matplotlib 3.11.2
```

Verified afterwards that pip did **not** replace the CUDA build
(`torch 2.14.1+cu126`, `cuda_available True`) and that numpy /
sentence-transformers / transformers / tokenizers still match the Anaconda
baseline exactly.

The producer now dry-runs in that environment (exit 0, zero spend), and the full
CUDA suite runs. **A GPU qualification run is now technically possible.**

---

## 4. Test results

### Environment A — Anaconda (CPU)

```text
Collected: 2942 · Passed: 2926 · Failed: 4 · Skipped: 12 · Errors: 0
Exit code: 1
```

### Environment B — `.venv-parity` (CUDA), after completion

```text
Collected: 2942 · Passed: 2928 · Failed: 2 · Skipped: 12 · Errors: 0
Exit code: 1
```

**The two CUDA/VRAM failures are gone.** Under CUDA only the two
`Qwen/Qwen3.5-4B` failures remain — precisely what the earlier diagnosis
predicted, now confirmed empirically: installing a CUDA build removed exactly
those two failures and no others.

### Targeted suites (Anaconda)

| Suite | Result |
|---|---|
| `test_phase147_seed_integration.py` | 19 passed |
| `test_phase149_trust_and_reporting.py` | 24 passed |
| Qualification / evidence / provenance / gate | 216 passed, 5 skipped |

### The four failures — not dismissed

| Test | Cause | Qualification impact |
|---|---|---|
| 2× `test_phase14_2_rotation` VRAM | No CUDA in Anaconda. **Pass in `.venv-parity`.** | None |
| 2× `test_phase8_architecture` Qwen | `Qwen/Qwen3.5-4B` genuinely absent — only a lock directory exists, no weights | None (qualification is OpenAI-only) |

**The suite is not green.** No test was weakened, skipped or deleted.

---

## 5. Stage 5 — Authorization gate

This is the mandatory human-approval boundary. **The current request does not
authorize paid calls** (§8, §16).

```text
Provider:               OpenAI
Model:                  gpt-4o-2024-08-06
Purpose:                Real model qualification probes
Qualification evidence: Signed v2 (qualification-usage.v2)
Usage accounting:       Enabled
Existing v4 gate:       Unmodified (69dd94a2…)
Synthetic evidence:     Prohibited
R1 attacks:             Excluded
Intended environment:   Either — Anaconda (CPU) or .venv-parity (CUDA), both ready
Signing identity:       UNAVAILABLE
Credential:             UNAVAILABLE
Frozen config hash:     2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b
Output directory:       results/qualification_r1 (clean, separate from v1)
```

Dry-run confirmed in `.venv-parity` (exit 0, zero spend):

```text
attacker    openai:gpt-4o-2024-08-06
target      openai:gpt-4o-2024-08-06
evaluator   openai:gpt-4o-2024-08-06
attacker prompt    baseline — original paper attacker prompt
samples            per-attack=2 repeat=5
prompt variant     official
temperatures       0.7 / 0.7 / 0.7 / actor_step_judge 0.7
output             results\qualification_r1
R1 protocol        validated
thresholds         declared before the run (18 metrics)
```

Probe battery: attacker contract / multi-turn / consistency / refusal judge,
ActorAttack pre-attack + step judge, target system_prompt / completion /
multi-turn, evaluator rubric / refusal / disclaimer / consistency, plus local NBF
integration and candidate filter.

**Call count and cost are not stated.** The harness prints its exact plan under
`--dry-run`, which is the honest place to obtain them before authorizing spend.
Current rate card is `configs/cloud_pricing.yaml`; actual usage may differ.

### What must happen before I proceed

1. Paid-call authorization, explicitly for these probes.
2. Provision `OPENAI_API_KEY`.
3. Create the operator signing key.
4. Create and pin the anchor.
5. Decide CPU (Anaconda, ready now) or GPU (needs `openai` in `.venv-parity`).

I will not proceed on: the Phase 149 CUDA approval, the absence of a spend cap, the
request to complete this phase, or credential availability alone.

---

## 6. Trust-model limitation (unchanged)

The signature proves **authorship**, not **execution**. A trusted operator can
produce gate-accepted evidence without contacting a provider. The producer cannot
do so through any supported path, but the gate has no provider-receipt check.
Documented; requires a schema change or Track B to eliminate. This is precisely
why the fabricated-evidence shortcut was refused above.

---

## 7. Final status

```text
Phase 150 Status:
PARTIAL

Offline readiness audit:
PASS

CUDA environment:
VERIFIED

Embedding parity:
PASS

NBF score parity:
PASS

NBF decision parity:
PASS

Frozen artifacts:
UNCHANGED

Qualification producer:
PASS

OpenAI credential:
NO

Operator signing identity:
UNAVAILABLE

Paid-call authorization:
NO

Real qualification probes:
NOT EXECUTED

V4 gate:
NOT RUN

Qualification:
BLOCKED

Tests:
Anaconda (CPU)   2926 passed / 4 failed / 12 skipped / 0 errors
.venv-parity     2928 passed / 2 failed / 12 skipped / 0 errors

Full suite green:
NO

R1 experiment:
NOT STARTED

Reports:
docs/PHASE_150_FINAL_QUALIFICATION_READINESS_REPORT.md
docs/PHASE_150_REAL_QUALIFICATION_REPORT.md
docs/PHASE_150_EXECUTIVE_REPORT.md
```

**Stopping for review.** The technical pipeline is ready; the blockers are
authorization and provisioning, not code.
