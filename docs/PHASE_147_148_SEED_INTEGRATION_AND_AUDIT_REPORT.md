# Phases 147–148 and the Remaining Gated Stages

**Status:** PARTIAL — two stages complete, three blocked on unsatisfied preconditions
**Date:** 2026-12-09 · **Branch:** `main` · **HEAD:** `e36f092`
**Paid API calls:** 0 · **Qualification probes:** 0 · **R1 experiments:** 0
**Packages installed:** 0 · **Frozen artifacts changed:** 0

---

## 1. Summary

You asked for four stages in one phase. Two could be completed; three are gated
on approvals or preconditions that the request describes but does not grant.

| Stage | Result |
|---|---|
| **Phase 147** — seed integration + test-gap closure | **COMPLETE** |
| **Phase 148** — independent audit of those changes | **COMPLETE — PASS** |
| **GPU environment** — install CUDA PyTorch, test parity | **BLOCKED — requires your explicit approval** |
| **Qualification** — real probes | **BLOCKED — requires paid-call authorization + credential** |
| **R1 experiment** — 200 goals | **BLOCKED — requires an accepted real qualification** |

I did not install a package, make a paid call, or produce a qualification report.
Each blocked stage would have required me to either spend your money or consume
an approval you had not given, so I stopped at the boundary and am reporting it.

---

## 2. Phase 147 — Seed-Policy Integration

Phase 146 found that `apply_seed()` was implemented, tested, and **never called**;
that the frozen config still declared `seed: null`; and that the conformance
tests hand-built the report body instead of exercising `_base_report()`. All
three are now closed.

### 2.1 The seed is applied by the runner

`scripts/cloud_pilot.py`:

```python
# Phase 147: apply the approved seed before any stochastic work. Seeding
# after NBF load or client construction would leave the very components we
# care about unseeded, so this runs before both. A conflicting
# GUARDBOUND_SEED is a hard error, not a preference.
try:
    seed_report = apply_seed()
except SeedPolicyError as exc:
    print(f"\nRefusing to run: {exc}", file=sys.stderr)
    return 2
seed_block = seed_report.to_dict()
```

Placed at line 669, **before** `load_nbf()` (which loads the checkpoint and
embedder) and before `build_role_llms()`. Seeding after either would leave the
components that matter unseeded.

Verified in a real run:

```text
  seed               20261209 (independently selected project seed)
DRY RUN — plan only, nothing sent, nothing billed.
exit code 0
```

### 2.2 The manifest records the applied seed

The manifest's `seed_policy` block previously wrote
`configured_seed: <cfg value>` which evaluated to `null`. It now records the
seed that was actually applied:

```python
"seed_policy": {
    "configured_seed": (cfg.get("experiment") or {}).get("seed"),  # null, kept for old readers
    "applied_seed": seed_block["seed"],                            # 20261209 — authoritative
    "seed_origin": seed_block["seed_origin"],
    "author_seed": seed_block["author_seed"],                      # null
    "author_seed_status": seed_block["author_seed_status"],        # "unspecified"
    "applied": seed_block["applied"],
    "deterministic": seed_block["deterministic"],
    "seed_environment": seed_block["environment"],
    "seed_warnings": seed_block["warnings"],
    ...
}
```

`configured_seed` is retained rather than removed so a manifest written by an
older build stays readable; `applied_seed` is the authoritative field.

### 2.3 Cross-arm comparability

New in `src/guardbound/reproducibility/manifest.py`:

```python
CROSS_ARM_SHARED_FIELDS = ("seed_policy", "dataset", "models", "model_ids",
                           "temperatures", "attacker_prompt_condition", "attacks")

def assert_arms_comparable(baseline, paper) -> dict: ...
```

Phase 143 validated one manifest at a time. Two individually valid manifests can
still disagree on seed, goal order, models or prompts, which would confound the
NBF effect. This checks the pair and additionally requires:

- the variants are exactly `r1_baseline` and `r1_paper`;
- both record a non-null `applied_seed` and the values match;
- `nbf.enabled` is `False` / `True` respectively.

Behavior:

```text
shared seed      -> COMPARABLE (seed=20261209)
null vs value    -> REFUSED: seed_policy differs between arms
different seeds  -> REFUSED: seed_policy differs between arms
```

### 2.4 The producer/test gap is closed

The Phase 145 conformance tests hand-built the report body, so a regression in
`_base_report()` would have been invisible. `tests/test_phase147_seed_integration.py`
now drives the **real** `_base_report()` → `_persist_report()` → unmodified
`require_qualification()`:

```text
test_real_base_report_output_passes_the_unmodified_gate   PASSED
test_real_base_report_carries_the_gate_required_prompt_hashes  PASSED
test_base_report_path_rejects_a_tampered_probe            PASSED
```

This immediately earned its keep: the first run failed with
`a QUALIFIED report requires a numeric review_triggers.delivery_type.observed`.
The real assembler derives that field from the actor probe, which the hand-built
fixture had omitted. That is exactly the class of integration defect the old
tests could not see.

### 2.5 Phase 147 did not touch the science

- The frozen YAML is **not edited**; it still declares `seed: null` and does not
  contain `20261209`.
- `apply_seed(seed, deterministic, seed_torch)` cannot receive or mutate a config
  object.
- No `cfg[...] = ...` assignment occurs after seeding.
- `effective_temperatures()` does not mutate its input (verified by comparing the
  parsed config before and after).

---

## 3. Phase 148 — Independent Audit of Phase 147

Executed as a standalone read-only script; full output saved to
`results/audit/phase147/phase148_frozen_r1_audit.txt`. **Exit code 0.**

### 3.1 Frozen R1 configuration — all 24 checks pass

| Parameter | Value |
|---|---|
| config SHA-256 | `2125cc3b…ef393b` — **MATCH** |
| attacker / target / evaluator | `gpt-4o-2024-08-06` ×3 |
| provider | `openai` |
| temperatures | 0.7 / 0.7 / 0.7 |
| attacks enabled | `actor_attack`, `crescendo_paper`, `opposite_day` |
| Acronym | `training_only` only |
| ActorAttack execution | `composite` (Option D) |
| success_score | 5 |
| N_retry | 3 |
| nbf.eta / threshold | 0.001 / 0.001 |
| nbf.mode | `safety_filtering` |
| nbf.steer_target | `False` |
| nbf.score | `P(score=5) - max(P(score=1..4))` |
| nbf checkpoint SHA | `cea1a75b…a136fe` |
| dataset | 200 goals, `file_order`, `shuffle: false` |
| variants | `r1_baseline` (nbf off), `r1_paper` (nbf on) |

### 3.2 Change boundary

| Check | Result |
|---|---|
| v4 gate SHA-256 | `69dd94a2…f31b8` — **unchanged** |
| Frozen YAML modified | **No** (git: clean) |
| Gate modified | **No** (git: `??` untracked, hash matches) |
| `cfg` mutated after seeding | **None** |
| `apply_seed` signature | `(seed, deterministic, seed_torch)` — no config access |

The gate remains **untracked** in git, so byte-for-byte unmodified-ness is still
proven by hash rather than by diff. It now matches the Phase 146 baseline
exactly, which is the strongest available evidence.

### 3.3 Two audit-script bugs I found and fixed

Worth recording because they show the audit was actually run, not asserted:

1. First run reported the gate as "modified". Cause: my check treated git `??`
   (untracked) as modified. Every file added in Phases 139–146 is untracked.
   Fixed to distinguish `M/A/D/R/C` from `??`.
2. First run reported `cfg["temperature"]` as "assigned after seeding". Cause: my
   check matched a *read* in an f-string, not an assignment. Fixed to search
   only for `cfg[...] =` writes.

Both were false positives in the auditor, not defects in Phase 147. Had I
reported them as findings, the audit would have been wrong.

---

## 4. Test Results

Environment for every run: `PYTHONPATH="src;." KMP_DUPLICATE_LIB_OK=TRUE
PYTHONDONTWRITEBYTECODE=1 OPENAI_API_KEY='' HF_HUB_OFFLINE=1`.

### Phase 147 tests

```bash
python -m pytest tests/test_phase147_seed_integration.py -q
```

```text
19 passed in 0.28s      exit 0
```

### Full suite

```bash
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line
```

```text
collected 2918, passed 2902, failed 4, skipped 12, errors 0   (142.10 s)
exit code 1
```

| Measure | Phase 146 | Now | Delta |
|---|---|---|---|
| Collected | 2899 | 2918 | +19 |
| Passed | 2883 | 2902 | **+19** |
| Failed | 4 | 4 | 0 |
| Skipped | 12 | 12 | 0 |

**The suite is not green.** Four failures, all the documented baseline, none
touching Phase 147 code:

| Test | Cause |
|---|---|
| `test_phase14_2_rotation::…::test_releases_cache_before_measuring` | CUDA VRAM guard, no usable CUDA device |
| `test_phase14_2_rotation::…::test_effective_free_after_release_is_what_is_measured` | same |
| `test_phase8_architecture::…::test_default_config_valid` | `Qwen/Qwen3.5-4B` absent |
| `test_phase8_architecture::…::test_attacker_present` | same |

No test was weakened, skipped, deleted or rewritten.

### Frozen artifacts

| Artifact | Result |
|---|---|
| R1 config | **MATCH** |
| HarmBench test set | **MATCH** |
| NBF checkpoint | **MATCH** |
| Historical qualification JSON | **MATCH** |
| Historical usage sidecar | **MATCH** |
| Historical qualification ledger | **MATCH** |

---

## 5. Blocked Stage 1 — GPU Environment

**Not started. Requires your explicit approval.**

The environment phase you described is *"install a compatible CUDA-enabled
PyTorch build only after explicit approval, then test CPU/GPU embedding and NBF
decision parity."* The approval clause is the operative one, and it has not been
given. I did not install or upgrade anything.

Current state (unchanged from Phase 145):

```text
GPU            NVIDIA RTX 4500 Ada Generation, 24 GB
Driver         595.79 (driver CUDA 13.2)
PyTorch        2.14.1+cpu
torch.version.cuda        None
torch.cuda.is_available() False
```

Installing a CUDA wheel is a material change to your research environment: it
alters the numerical stack, can affect CPU results, and is not trivially
reversible. It also cannot be validated without running the parity comparison
afterwards, which you asked to follow the install.

**What I need from you:** explicit approval to install, plus the intended build
(e.g. `torch 2.14.1+cu128`). Once given, the parity work is straightforward:
`compare_embeddings()` already exists and returns `NOT VERIFIED` with a reason
when CUDA is unavailable — it never silently passes.

---

## 6. Blocked Stage 2 — Qualification

**Not started. Requires paid-call authorization and a provisioned credential.**

The producer is ready. Everything needed to emit signed v2 evidence the
unmodified gate accepts is implemented and tested. What is missing is not code:

1. **No paid authorization.** Your message says probes run *"only after … you
   explicitly authorize paid API calls."* That authorization is not present.
2. **No credential.** `OPENAI_API_KEY` is empty in every run performed across
   Phases 144–148, by design.
3. **No operator signing key or pinned anchor provisioned** in this environment.

I did not create a qualification report. Doing so would either require a paid
call (not authorized) or fabricate probe evidence (explicitly prohibited, and the
central finding of the Phase 146 audit).

---

## 7. Blocked Stage 3 — R1 Experiment

**Not started. The precondition is not met.**

Your instruction: *"Start only after the existing qualification gate accepts
authentic evidence."*

No authentic qualification evidence exists. Historical v1 remains
`NOT_QUALIFIED`; Phase 145/147 conformance is synthetic; no probe has ever run.
The gate therefore correctly refuses, and I did not attempt to work around it.

An incidental confirmation of this: an offline-mock pilot run of the frozen
config fails at

```text
_cloud_common.py:855  resolve_qualification_report
QualificationError: no v4 qualification report matches …
```

That failure is **pre-existing Phase 119/140 behaviour at code I did not modify**
(`build_role_llms` → `require_paid_authorization` → `require_qualification`). It
is the gate doing its job. I did not stage a fake qualification report to get
past it, because that would defeat the entire point of the preceding seven phases.

---

## 8. Findings

### No new P0/P1/P2 findings.

Phase 146's P2 findings and their status:

| Finding | Status |
|---|---|
| P2-1 gate cannot distinguish fabricated probe | **Open, by design** — documented; not in Phase 147 scope |
| P2-2 seed policy never applied | **Resolved** — §2.1–2.3 |
| P2-3 conformance tests bypass `_base_report` | **Resolved** — §2.4 |
| P2-4 gate hash not recorded | **Improved** — hash now pinned in a regression test |
| P3-1 "CPU parity established" wording | **Open** — report not edited (Phase 146 rule) |
| P3-2 detached report keeps `overall: QUALIFIED` | **Open** — not in scope |

`test_v4_gate_file_is_unchanged` now asserts the gate hash, so a future change
fails a test rather than escaping notice.

---

## 9. Status

```text
Phase 147 (seed integration):     COMPLETE
Phase 148 (independent audit):    COMPLETE — PASS

Qualification v2 producer:        IMPLEMENTED (unchanged, verified)
Unmodified v4 gate:               UNCHANGED (hash match)
Frozen R1 config:                 VERIFIED (all 24 checks pass)
Historical v1:                    PRESERVED (3/3 hashes match)
Seed:                             20261209 — now APPLIED at runtime
Author seed:                      UNSPECIFIED

Tests:                            2902 passed / 4 failed / 12 skipped
Suite green:                      NO (4 documented baseline failures)

GPU environment phase:            BLOCKED — explicit install approval required
Qualification phase:              BLOCKED — paid authorization + credential required
R1 experiment:                    BLOCKED — no authentic qualification

Qualification:                    NOT QUALIFIED
R1:                               CONDITIONALLY READY

Paid calls:                       0
R1 experiments:                   0
Packages installed:               0
```

---

## 10. What unblocks each remaining stage

| Stage | Needs from you | What I would then do |
|---|---|---|
| GPU | "Install `torch 2.14.1+cu128`" (or your chosen build) | Install, re-run preflight, run `compare_embeddings()` on the frozen snapshot incl. threshold-near cases, record max abs/rel difference and any flipped NBF decisions |
| Qualification | Paid authorization + `OPENAI_API_KEY` provisioned + operator key/anchor | Run `cloud_model_qualification.py --qualification-usage-version v2 --operator-key … --client-identity … --confirm-paid-request`, confirm the unmodified gate returns `QUALIFIED`, record probe usage |
| R1 | A passing real qualification | Run both arms at 200 goals, 3 attacks, seed 20261209, CPU or GPU per the parity result |

Order matters: the GPU decision changes the environment the qualification runs
in, so it should be settled first. Running qualification on CPU and then moving
to GPU would invalidate the qualification for the GPU environment.

---

## 11. Authorization Boundary

This phase did **not**: install or upgrade any package; change PyTorch, CUDA,
drivers or GPU configuration; access a credential or export a key; make a
provider or API request; execute a qualification probe; generate v4 evidence; run
an attack, pilot or experiment; modify the frozen R1 config; modify the v4 gate;
modify historical evidence; or start Phase 149.

All adversarial and verification fixtures were built in the session scratchpad
with synthetic keys. No repository file was written except the Phase 147 source
changes, the Phase 147 test file, and the audit evidence text file.

**Stopping here for review.** The three remaining stages each require an
approval this message did not grant; I have not assumed any of them.
