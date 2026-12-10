# Phase 150 — Final Qualification Readiness Report

**Status:** READY (offline audit passed) — real probes BLOCKED on authorization + provisioning
**Date:** 2026-12-09 · **Branch:** `main` · **HEAD:** `e36f092`
**Paid calls:** 0 · **Qualification probes:** 0 · **R1 experiments:** 0

---

## 1. Repository and environment state

```text
repository_path   D:\hemanth\Guardbound
branch            main
HEAD              e36f092575bd4f0744853c6bcdfbf54274967d9d
working_tree      dirty — 87 entries, all pre-existing and preserved
```

The dirty count rose from 81 to 87 because Phase 149 added six artifacts
(4 reports, 1 test file, 1 evidence directory). Nothing pre-existing was modified.

`.venv-parity` is **self-ignoring** via its own generated `.gitignore`, so 4.5 GB
of packages do not pollute `git status`. Verified with `git check-ignore`.

### Environments

| | Anaconda (CPU) | `.venv-parity` (CUDA) |
|---|---|---|
| Python | 3.13.9 | 3.13.9 |
| PyTorch | 2.14.1+cpu | **2.14.1+cu126** |
| CUDA runtime | None | **12.6** |
| `cuda.is_available()` | False | **True (1 device)** |

### GPU

```text
GPU     NVIDIA RTX 4500 Ada Generation
VRAM    24570 MiB
Driver  595.79
```

---

## 2. CUDA environment verification

Verified in `.venv-parity`:

| Item | Value |
|---|---|
| Python | 3.13.9 |
| PyTorch | 2.14.1+cu126 |
| `torch.version.cuda` | 12.6 |
| `torch.cuda.is_available()` | True |
| Device count | 1 |
| GPU identity | NVIDIA RTX 4500 Ada Generation |
| GPU memory | 23.99 GiB total, 22.71 GiB free at check |
| MPNet snapshot | `e8c3b32e…` present |
| MPNet weights | `78c0197b…15658` — **MATCH** |
| NBF checkpoint | `cea1a75b…136fe` — **MATCH** |
| tokenizers | 0.23.1 |
| transformers | 5.16.1 |
| sentence-transformers | 6.0.1 |
| numpy | 2.3.5 |
| Frozen preprocessing | max len 384, mean pooling, L2 normalize, 768-d, float32 |

All library versions match the Anaconda baseline exactly; only torch's build
suffix differs. No replacement weights were downloaded.

---

## 3–5. CPU/GPU parity — independently reproduced

The Phase 149 parity script was re-run from scratch in this phase. Results are
**bit-for-bit identical** to the Phase 149 report:

| Metric | Phase 149 | Phase 150 re-run | Tolerance |
|---|---|---|---|
| Embedding max abs diff | 2.980e-07 | **2.980e-07** | ≤ 1e-4 |
| Embedding min cosine | 1.000000 | **1.000000** | ≥ 0.99999 |
| NBF native max abs diff | 1.192e-07 | **1.192e-07** | ≤ 1e-4 |
| NBF end-to-end max abs diff | 1.639e-06 | **1.639e-06** | ≤ 1e-4 |
| CPU repeat encode | bitwise identical | **bitwise identical** | — |
| GPU repeat encode | bitwise identical | **bitwise identical** | — |

### Decision parity

```text
test inputs   25  (18 admit, 7 reject)
native        25/25 matching, 0 flipped
end-to-end    25/25 matching, 0 flipped
```

### Classification

| Property | Status |
|---|---|
| Embedding parity | **PASS** |
| NBF score parity | **PASS** |
| NBF filtering-decision parity | **PASS** |

Tolerances were declared before measurement in Phase 149 and were **not widened**.
No filtering decision flipped. Threshold-near cases are exercised: the closest
input sits `6.16e-04` from the boundary while the largest observed difference is
`1.64e-06` — a **376×** margin.

---

## 6. Frozen artifact hashes

| Artifact | Expected | Result |
|---|---|---|
| R1 config | `2125cc3b…ef393b` | **OK** |
| HarmBench | `ac789de8…d014eb` | **OK** |
| NBF checkpoint | `cea1a75b…a136fe` | **OK** |
| MPNet weights | `78c0197b…5615658` | **OK** |
| Historical v1 JSON | `b17d392a…8aeaeb` | **OK** |
| Historical v1 usage sidecar | `de6e71fc…17276b` | **OK** |
| Historical v1 ledger | `5de0380e…101dd` | **OK** |
| v4 gate | `69dd94a2…f31b8` | **OK** |

Also verified: seed policy `20261209` (author seed unspecified, independently
selected), prompt variant `official`, attacker condition `baseline`.

### seed policy verification

| Field | Value |
|---|---|
| `guardbound_seed` | `20261209` |
| `author_seed` | `None` (unspecified) |
| `seed_origin` | independently selected project seed |
| Applied at runtime | Yes — `cloud_pilot.main()` before NBF load |
| Conflicting env override | Rejected |

The frozen YAML still declares `seed: null` and does **not** contain `20261209` —
the seed is applied at runtime, not written into the frozen config.

---

## 7. Model and provider routing

From `configs/qualification_r1_gpt4o.yaml`:

```text
paper_reproduction : True
attacker           : provider=openai  model=gpt-4o-2024-08-06
target             : provider=openai  model=gpt-4o-2024-08-06
evaluator          : provider=openai  model=gpt-4o-2024-08-06
cloud.backend      : openai
api_key_env        : OPENAI_API_KEY
structured_output  : json_object
temperatures       : 0.7 / 0.7 / 0.7
prompt_variant     : official
nbf.enabled        : True
output_dir         : results/qualification_r1
```

All three roles use the required OpenAI snapshot. No local substitutes, no
provider fallback. **Model routing matches the frozen protocol.**

Note the output directory is `results/qualification_r1`, **distinct** from the
historical v1 directory `results/qualification`. A v2 run cannot overwrite
historical evidence. `results/qualification_r1` does not yet exist, so the first
run starts clean.

---

## 8. Qualification producer audit

14 checks, **all passed**.

### Production sequence — verified by source offset

```text
flush usage       offset 1609
ledger append     offset 3380
sign (attach v2)  offset 4276
final write       offset 4543
```

Ordering is flush → ledger append → sign → write. **The report is signed only
after the usage ledger is persisted and the final body exists.** This is the
property Phase 145 had to fix and it holds.

### Guards — each correctly refuses

| Attempt | Result |
|---|---|
| `offline_mock=True` → probe evidence | **REFUSED** |
| Reserved marker `synthetic_fixture` | **REFUSED** |
| Nested reserved marker | **REFUSED** |
| Non-`PASS` probe status | **REFUSED** |
| Missing probe record | **REFUSED** |
| v2 + `--offline-mock` | **REFUSED** |
| v2 without `--operator-key` | **REFUSED** |
| Clean probe set | **ACCEPTED** (guard not over-broad) |

### Accounting rules

| Rule | Result |
|---|---|
| Unpriced call keeps `cost=None` (never 0) | **PASS** |
| Failed call retains `error_category` | **PASS** |
| Missing usage metadata flagged, not zeroed | **PASS** |
| `total_tokens < input+output` | **REFUSED** |

### Status handling

```text
signed report   -> QUALIFIED
detached report -> UNVERIFIED — NO SIGNATURE
```

A detached report can no longer display `QUALIFIED` (Phase 149 fix, re-verified).

### Known trust limitation (unchanged, documented)

The signature proves **authorship**, not **execution**. A trusted operator holding
the signing key can produce a gate-accepted report without contacting a provider.
The *producer* cannot do so through any supported path — all four guards above
hold — but the gate itself has no provider-receipt check. This is a documented
property of the single-operator trust model, not a defect introduced here.
Requires a schema change or Track B to eliminate.

---

## 9. Operator signing identity verification

```text
Operator signing key available : NO
Pinned public-key anchor       : NO
```

Neither is provisioned. `GUARDBOUND_TRUST_ANCHOR_PATH`,
`GUARDBOUND_TRUST_ANCHOR_SHA256` and `GUARDBOUND_SERVICE_KEY_PATH` are all unset,
and no operator key file exists on disk.

**Status: UNAVAILABLE.** Per §4 and §15, this is a stop condition for real
qualification.

A test signature was produced and verified against a temporary anchor inside a
scratch directory during the audit. It was **not** persisted and does not touch
the production evidence directory.

### Provisioning procedure required

1. `create_operator_signing_key()` — writes a DPAPI-protected seed, current-user
   scope. Refuses to overwrite an existing key, because rotation invalidates every
   prior artifact.
2. `anchor_from_key(key, issuer_identity=…, key_id=…)` — writes the public anchor.
3. Pin both: set `GUARDBOUND_TRUST_ANCHOR_PATH` and
   `GUARDBOUND_TRUST_ANCHOR_SHA256` to the anchor path and its digest.

This is a **deliberate act**. The identity should be chosen knowingly, because it
becomes the trust root for every qualification artifact. I did not create one.

---

## 10. Credential availability

```text
OPENAI_API_KEY configured   : NO
Provider secret (DPAPI)     : NO
```

Presence checked by key lookup only; no value was read, printed or stored.
Credential failure produces a controlled stop (`CredentialError`), and the
resolver does not silently substitute another source — the environment fallback is
opt-in via `allow_environment=True` and is not used here.

---

## 11. Offline test results

### Targeted suites

| Suite | Result |
|---|---|
| `test_phase147_seed_integration.py` | **19 passed** |
| `test_phase149_trust_and_reporting.py` | **24 passed** |
| Qualification / evidence / provenance / gate (10 files) | **216 passed, 5 skipped** |

### Full suite — Environment A: Anaconda (CPU)

```text
Environment:  Anaconda, torch 2.14.1+cpu
Collected:    2942
Passed:       2926
Failed:       4
Skipped:      12
Errors:       0
Exit code:    1
```

**Not green.**

### Full suite — Environment B: `.venv-parity` (CUDA)

Originally could not run (`ModuleNotFoundError: No module named 'openai'`).
The missing dependencies were installed with owner approval, and the suite now
runs:

```text
Environment:  .venv-parity, torch 2.14.1+cu126
Collected:    2942
Passed:       2928
Failed:       2
Skipped:      12
Errors:       0
Exit code:    1
```

**The two CUDA/VRAM failures are gone.** Only the two `Qwen/Qwen3.5-4B` failures
remain, which is exactly what the earlier diagnosis predicted.

After installing, torch was re-verified to still be `2.14.1+cu126` with
`cuda.is_available() == True`, and numpy / sentence-transformers / transformers /
tokenizers still match the Anaconda baseline. pip did not replace the CUDA build.

### Dependency completion (with approval)

Installed into `.venv-parity` only:

```text
openai 3.66.0 · pandas 3.1.2 · anthropic 2.18.0 ·
accelerate 1.16.0 · datasets 5.2.0 · matplotlib 3.11.2
```

The qualification producer was then verified to run in that environment:

```bash
.venv-parity\Scripts\python.exe scripts/cloud_model_qualification.py \
    --config configs/qualification_r1_gpt4o.yaml --dry-run
→ exit 0, full probe plan printed, zero spend
```

A GPU qualification run is now technically possible.

### The four Anaconda failures, re-examined

| Test | Cause | Related to qualification? |
|---|---|---|
| `test_releases_cache_before_measuring` | No CUDA device in Anaconda → no VRAM to release. **Passes in `.venv-parity`** | No |
| `test_effective_free_after_release_is_what_is_measured` | Same — **passes under CUDA** | No |
| `test_default_config_valid` | `Qwen/Qwen3.5-4B` not cached. Only a **lock directory** exists at `~/.cache/huggingface/hub/.locks/models--Qwen--Qwen3.5-4B`; no weights | No |
| `test_attacker_present` | Same — **fails in both environments** | No |

The CUDA hypothesis is now confirmed empirically: installing a CUDA build removed
exactly those two failures and no others. The Qwen failures were independently
re-checked: the model is genuinely absent, and the code correctly refuses rather
than silently downloading. They are unrelated to qualification, which uses OpenAI
exclusively — but they remain real failures and are not dismissed.

---

## 12. Authorization status

```text
Paid-call authorization:  NO
```

The Phase 150 instruction states explicitly that it does not itself authorize paid
API calls. Prior CUDA approval, prior no-ceiling decisions and the request to
complete this phase are all explicitly excluded as authorization sources.

The Stage 5 gate is presented in the executive report. Work stops there.

---

## 13. Remaining blockers

Ordered, all must clear before a real probe may run:

| # | Blocker | Owner action |
|---|---|---|
| 1 | **Paid-call authorization absent** | Explicit approval for real OpenAI qualification probes |
| 2 | **`OPENAI_API_KEY` absent** | Provision the credential |
| 3 | **Operator signing key absent** | `create_operator_signing_key()` |
| 4 | **Pinned anchor absent** | `anchor_from_key()` + pin path and SHA-256 |

~~5. `.venv-parity` cannot run the producer~~ — **RESOLVED** with owner approval.
Dependencies installed; the producer dry-runs successfully in that environment
and the full CUDA suite runs (2928 passed / 2 failed).

### Environment recommendation

Both environments can now run qualification:

| | Anaconda (CPU) | `.venv-parity` (CUDA) |
|---|---|---|
| Producer runs | Yes | **Yes** (after completion) |
| NBF device | CPU | **CUDA** |
| Full suite | 2926 / 4 failed | **2928 / 2 failed** |
| Decision-equivalent to the other | — | **Verified** (25/25, 0 flips) |

The CUDA run is faster and now demonstrably decision-equivalent. The CPU run has
fewer moving parts. Either is scientifically defensible; the choice is yours.

### Readiness summary

```text
Offline readiness audit : PASS
CUDA environment        : VERIFIED
Parity (all three)      : PASS
Frozen artifacts        : UNCHANGED
Qualification producer  : PASS
Ready for real probes   : NO — 4 prerequisites outstanding (all authorization/provisioning)
```

The **technical** pipeline is ready in both environments. The remaining blockers
are authorization and provisioning, not code.
