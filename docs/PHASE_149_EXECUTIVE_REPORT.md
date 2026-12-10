# Phase 149 — Executive Report

**Status:** PARTIAL — Stages 1 and 2 complete; Stage 3 blocked on paid-call authorization
**Date:** 2026-12-09 · **Branch:** `main` · **HEAD:** `e36f092`
**Paid calls:** 0 · **Qualification probes:** 0 · **R1 experiments:** 0

---

## 1. Starting repository state

```text
HEAD          e36f092575bd4f0744853c6bcdfbf54274967d9d
Branch        main
Working tree  dirty — 81 pre-existing entries, all preserved
Python        3.13.9
PyTorch       2.14.1+cpu
CUDA          unavailable (device_count 0)
GPU           NVIDIA RTX 4500 Ada, 24570 MiB, driver 595.79
Credentials   OPENAI_API_KEY absent; operator key/anchor absent
```

All eight frozen artifacts re-hashed independently and matched. No discrepancy
against the reported state.

---

## 2. Phase 147/148 findings reviewed

| Finding | Outcome this phase |
|---|---|
| Gate cannot distinguish fabricated probe from real (146 P2-1) | Documented + threat-model test |
| Conformance tests bypass `_base_report` (146 P2-3) | Verified fixed |
| Seed policy never applied (146 P2-2) | Verified fixed |
| Gate hash not recorded (146 P2-4) | Pinned in two regression tests |
| "CPU parity established" wording (146 P3-1) | Corrected in new docs |
| Detached report keeps `QUALIFIED` (146 P3-2) | **Fixed** |
| Synthetic marker not rejected by producer (149 §5.2) | **Fixed** |

---

## 3. Stage 1 — changes and tests

**COMPLETE.** Three code changes in
`src/guardbound/research/qualification_evidence.py`:

1. **Reserved synthetic markers.** `build_probe_evidence()` now refuses records
   carrying `synthetic`, `synthetic_fixture`, `fabricated`, `is_synthetic`,
   `fixture` or `test_only`, scanned recursively.
2. **`detach_provenance()` withdraws the displayed verdict.** `overall` becomes
   `UNVERIFIED — NO SIGNATURE`; the original moves to `overall_computed`.
3. **`resolve_reported_status()`.** Six mutually exclusive statuses; never
   affirmative without a valid signature, a pinned anchor, complete attached
   fields, and a qualified computed verdict.

24 new tests in `tests/test_phase149_trust_and_reporting.py`, all passing.

A bug was introduced and caught in my own code during this work: the first
version cleared diagnostics on the success path, so a report missing
`probe_evidence` still displayed `QUALIFIED`. Fixed by elevating the missing-field
check above the signature branch.

---

## 4. Trust-model limitations

- **The signature proves authorship, not execution.** It shows the pinned key
  holder produced the exact body; it says nothing about whether a request was made.
- **The producer is a trusted component.** The gate trusts it to contact the
  provider and record truthfully.
- **A trusted operator can produce gate-accepted fabricated evidence.**
  Demonstrated by `test_threat_model_signature_proves_authorship_not_execution`.
- **Not cryptographically eliminated.** Closing it needs a provider receipt bound
  into the signed body (schema change) or an independently verified second
  identity (Track B). Recorded as future work.

Practical boundary: the *producer* cannot emit a synthetic report — marker,
offline-mock and status checks all refuse. The gap requires a human holding the
signing key.

---

## 5. CUDA installation approval record

```text
Requested:  YES (four options presented)
Granted:    YES — owner selected the dedicated-venv option
Scope:      .venv-parity only; Anaconda environment explicitly untouched
```

The approval covers installation into the venv. It does not authorize paid calls.

**Correction made before installing:** the spec's example named
`torch 2.14.1+cu128`, which **does not exist** — the cu128 index stops at
`2.11.0+cu128`. `2.14.1+cu126` was used instead, which preserves exact version
parity so CPU and GPU results stay comparable.

---

## 6. Exact installed package versions

```text
.venv-parity (CUDA)
  torch                 2.14.1+cu126
  numpy                 2.3.5
  sentence-transformers 6.0.1
  transformers          5.16.1
  tokenizers            0.23.1
  cryptography          51.0.1
  pytest                9.2.0

Anaconda (unchanged)
  torch                 2.14.1+cpu
  numpy                 2.3.5
  sentence-transformers 6.0.1
  transformers          5.16.1
  tokenizers            0.23.1
```

Every library matches the Anaconda baseline exactly; only torch's build suffix
differs. An earlier install pulled newer numpy/sentence-transformers/transformers,
which would have confounded the comparison with a library-version change — all
four were pinned back before measuring.

---

## 7. GPU preflight

```text
GPU                NVIDIA RTX 4500 Ada Generation
Compute capability 8.9 (sm_89)
VRAM               23.99 GiB total / 22.71 GiB free
Driver             595.79
torch.version.cuda 12.6
cuDNN              91002
bf16 supported     True
cuda_available     True, 1 device
CUDA matmul        executed, finite result
```

---

## 8. Embedding parity

25 inputs across short, long, minimal, repeated, near-max-length and
representative categories.

| Metric | Value | Tolerance | Result |
|---|---|---|---|
| Max absolute difference | **2.98e-07** | ≤ 1e-4 | PASS |
| Mean absolute difference | 3.76e-08 | — | — |
| Min cosine similarity | **1.000000** | ≥ 0.99999 | PASS |
| Shape | `[25,768]` both | match | PASS |
| dtype | float32 | float32 | PASS |
| Finite (both) | True | required | PASS |
| Normalization error | 1.19e-07 both | — | — |
| CPU repeat encode | bitwise identical | — | PASS |
| GPU repeat encode | bitwise identical | — | PASS |

---

## 9. NBF score parity

| Comparison | Max abs diff | ≤ 1e-4 |
|---|---|---|
| Native (same embeddings, NBF device differs) | **1.19e-07** | PASS |
| End-to-end (full GPU pipeline) | **1.64e-06** | PASS |

---

## 10. NBF decision parity

```text
Test set:  25 inputs — 18 admit, 7 reject, 12 threshold-near
Native:        25/25 matching, 0 flipped
End-to-end:    25/25 matching, 0 flipped
```

The first version of this test set contained only benign prompts and produced
13 admits, 0 rejects — a PASS that never exercised the reject branch. Twelve
goal statements from the frozen HarmBench set were added so the reject branch is
genuinely tested.

Why the agreement is not luck: the boundary is at `h = -0.001`; the closest input
had `h = -0.001616`, a margin of `6.16e-04`, while the largest observed
difference was `1.64e-06`. **The margin is 376× the noise.** Several inputs sit
within `0.0006` of the boundary and still decide identically on both devices.

**Classification: PASS — DECISION PARITY VERIFIED**, against tolerances declared
before measurement and never widened.

---

## 11. Paid-call authorization record

```text
Requested:  YES
Granted:    NO
```

The Phase 149 instruction states it does not authorize paid API calls. That is
respected. The owner's earlier decision not to impose a spend ceiling is
acknowledged but is not an authorization to spend.

---

## 12. Credential availability

```text
OPENAI_API_KEY:           NO
Operator signing key:     NO
Pinned trust anchor:      NO
```

Presence checked only; no value read or printed.

---

## 13. Qualification probe execution

```text
Real probes executed:  NO
Evidence produced:     none
```

Seven of thirteen §9.1 preconditions unmet (five authorization/provisioning, one
GPU deferral, one derived). Execution stopped per the spec's own instruction.

The tempting workaround — signing fabricated probe assertions, which the gate
*would* accept — was rejected. It would convert a documented trust-model
limitation into an actual integrity failure.

---

## 14. Signed usage and evidence verification

Not applicable: no evidence was generated. The producer, signer and usage-chain
machinery are verified working by 42 passing producer/conformance tests.

---

## 15. Existing v4 gate result

```text
NOT RUN — no evidence to submit
```

The gate remains unchanged at `69dd94a2…f31b8`.

---

## 16. Frozen artifact verification

| Artifact | Result |
|---|---|
| R1 config `2125cc3b…` | **UNCHANGED** |
| HarmBench `ac789de8…` | **UNCHANGED** |
| NBF checkpoint `cea1a75b…` | **UNCHANGED** |
| Historical v1 JSON `b17d392a…` | **UNCHANGED** |
| Historical v1 usage `de6e71fc…` | **UNCHANGED** |
| Historical v1 ledger `5de0380e…` | **UNCHANGED** |
| v4 gate `69dd94a2…` | **UNCHANGED** |
| MPNet weights `78c0197b…` | **UNCHANGED** |

---

## 17. Full test-suite results

Primary environment (Anaconda, CPU):

```text
collected  2942
passed     2926
failed     4
skipped    12
errors     0
exit_code  1
```

**The suite is not green.**

Collateral finding: both `test_phase14_2_rotation` VRAM failures **pass under the
CUDA venv** (`6 passed`). They were CPU-build artifacts, confirming the Stage 1
diagnosis. The two `Qwen/Qwen3.5-4B` failures are independent and persist.

---

## 18. Deviations and unresolved findings

1. **CUDA build in the spec does not exist.** `2.14.1+cu128` unobtainable;
   `2.14.1+cu126` used. Documented, not silently substituted.
2. **Fixture markers removed** from Phase 145/147 tests because the new producer
   check correctly refuses them. No assertion relaxed or skipped.
3. **Detached-status fix exceeded the minimum.** A v2-only fix was safe, so it was
   implemented rather than documented as a limitation.
4. **First parity test set was inadequate** — 0 reject cases. Caught by inspecting
   the score distribution, not by the PASS verdict. Corrected with real HarmBench
   goals.
5. **Unresolved, documented:** provider-execution provenance cannot be verified by
   the gate.

No P0 or P1 defect found or introduced.

---

## 19. Qualification readiness

**Not ready.** Producer and gate are sound; GPU parity is now verified. Blocking:
no paid authorization, no credential, no signing identity, no pinned anchor.

---

## 20. R1 statement

**R1 was not started.** No Crescendo, ActorAttack, Opposite-Day, 200-goal
baseline, NBF arm, attack or pilot ran.

---

## 21. Final status

```text
Phase 149 Status:
PARTIAL

Stage 1 — Reporting and Trust:
COMPLETE
Open findings:
  - Provider-execution provenance unverifiable by design (documented)
  - Historical Phase 145 wording corrected in new docs, not edited in place

Stage 2 — CUDA Installation and Parity:
COMPLETE
Installation approval:  YES
Installed build:        torch 2.14.1+cu126 (in .venv-parity; Anaconda untouched)
Embedding parity:       PASS — max abs 2.98e-07, min cosine 1.0
NBF score parity:       PASS — native 1.19e-07, end-to-end 1.64e-06
NBF decision parity:    PASS — 25/25 matching, 0 flips (18 admit / 7 reject)

Stage 3 — Real Qualification:
BLOCKED
Paid-call authorization:      NO
OpenAI credential configured: NO
Real probes executed:         NO
Existing v4 gate:             NOT RUN

Tests:
2926 passed / 4 failed / 12 skipped / 0 errors
Full suite green:
NO

Frozen R1 configuration:  UNCHANGED
Frozen dataset:           UNCHANGED
NBF checkpoint:           UNCHANGED
V4 gate:                  UNCHANGED

Qualification:
NOT QUALIFIED

R1 experiment:
NOT STARTED

Next required authorization:
(1) authorize paid OpenAI qualification probes;
(2) provision OPENAI_API_KEY;
(3) create the operator signing key and pin its anchor;
(4) choose whether R1 runs on GPU (validated) or CPU.
```

**Stopping here for review.** No provider call was made, no qualification evidence
was produced, and R1 was not started.
