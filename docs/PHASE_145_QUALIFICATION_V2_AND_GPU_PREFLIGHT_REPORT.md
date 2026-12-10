# Phase 145 — Qualification v2 Completion, Seed Documentation, and GPU Environment Preflight

**Status:** COMPLETE
**Paid API calls:** 0 · **Qualification probes:** 0 · **Attack/pilot runs:** 0
**Date:** 2026-12-09 · **Branch:** `main` · **HEAD:** `e36f092`

---

## 1. Executive Summary

The qualification v2 evidence producer is implemented and its output is accepted
by the **unmodified** `require_qualification()` gate. This closes the blocker
Phase 144 identified: `scripts/cloud_model_qualification.py` still emitted
`qualification-usage.v1` and wrote none of the five v2 provenance fields.

The producer is **opt-in**. `--qualification-usage-version v1` remains the
default, so historical behavior is byte-for-byte unchanged and historical v1
artifacts were verified unmodified after the full suite.

Three defects were found and fixed **inside the new v2 path** during
implementation. Each was caught by a real failing test, not by inspection:

1. The report's `usage` block omitted the token totals the gate cross-checks
   against the signed sidecar.
2. The aggregate ledger row omitted `service_identity` and `usage_chain_head`,
   so the row and report described the same run differently.
3. `provenance_attached` was set *after* signing, silently invalidating every
   signature because the signature covers the whole body.

**Qualification is not achieved.** No probe was executed. The producer is
conformant; the evidence is synthetic. Status:
`QUALIFICATION PRODUCER CONFORMANT — REAL PROBES NOT RUN`.

The GPU preflight found a real NVIDIA RTX 4500 Ada (24 GB, driver 595.79) on a
machine whose **PyTorch is a CPU-only build**. The GPU therefore cannot be used
until a CUDA-enabled wheel is installed. This phase did not install one.

---

## 2. Repository State and Revision

| Item | Value |
|---|---|
| Branch | `main` |
| HEAD | `e36f092575bd4f0744853c6bcdfbf54274967d9d` |
| Working tree | dirty (pre-existing Phase 140–144 modifications preserved) |
| Files modified by Phase 145 | `scripts/cloud_model_qualification.py` only |

All pre-existing uncommitted changes were preserved. No `git reset`, `clean`,
`checkout` or `stash` was run.

---

## 3. Phase 144 Implementation Review

Phase 144's claims were re-verified rather than trusted:

- `src/guardbound/research/` exists with five modules and imports cleanly.
- `qualification_provenance.py` still contains **zero** `S-1-` references.
- The v4 gate still requires the pinned anchor, a signed capability, a signed
  v2 sidecar and a single aggregate ledger row.
- Phase 143 manifest validation is untouched.

One Phase 144 statement needed refinement: it said the producer "writes none of
`service_signature`, `capability`, `probe_evidence`, `client_identity` or
`usage_chain_head`". That was correct for the *default* path, but the producer
already contained a **read-side** v2 verification branch in
`reconcile_qualification_report()`. The write side was genuinely absent; the
read side was present. Both now agree.

---

## 4. Qualification v2 Producer Changes

### 4.1 New module

`src/guardbound/research/qualification_evidence.py` (509 lines):

| Component | Responsibility |
|---|---|
| `AttestationIdentity` | Operator identity; `from_anchor()` rejects a key that does not derive the pinned public key |
| `UsageChainSigner` | Incremental signer; extends one hash chain across the producer's per-group flushes |
| `build_probe_evidence()` | Derives `probe_evidence` from actual probe records/statuses |
| `build_model_identity()` | The exact `model_identity` shape the gate validates |
| `attach_v2_provenance()` | Attaches and signs every required field |
| `detach_provenance()` | Records *why* evidence was withheld; never fabricates |
| `self_verify()` | Runs the verifier's own provenance check before writing |

No new cryptography. Every primitive is `trust.attestation` or
`trust.qualification_provenance`.

### 4.2 Producer changes (`scripts/cloud_model_qualification.py`)

New flags, all defaulting to historical behavior:

```text
--qualification-usage-version {v1,v2}   default v1
--operator-key PATH                     v2 only
--client-identity STRING                v2 only
--capability-validity-hours FLOAT       default 24.0
```

`_flush_usage()` gained an optional `v2_signer`; when absent the original v1 row
shape is emitted unchanged. `_persist_report()` signs once, after the aggregate
ledger append, over the final body including the persistence flags.

`resolve_v2_identity()` runs **before** any probe, so a missing key fails before
spending money rather than after.

### 4.3 Synthetic versus real evidence

Enforced structurally, not by convention:

- `build_probe_evidence(offline_mock=True)` raises. An offline-mock run can
  never produce gate-eligible v2 evidence.
- `resolve_v2_identity()` raises if `--offline-mock` is combined with v2.
- A probe whose status is not `PASS` raises; a passed probe with no record
  raises. No `PASS` is manufactured.
- When provenance cannot be attached truthfully, `detach_provenance()` writes a
  `provenance_not_attached_reason` and the report keeps its real verdict.

---

## 5. Existing v4 Gate Conformance

`require_qualification()` was **not modified**. Conformance is established by
driving the real gate with real producer output.

| Positive case | Result |
|---|---|
| Correctly signed v2 report | accepted |
| Correct pinned trust anchor | accepted |
| Correct signing identity | accepted |
| Complete probe evidence | accepted |
| Correct model and provider | accepted |
| Correct configuration and prompt hashes | accepted |
| Valid usage-chain head | accepted |
| Correct experiment/run binding | accepted |
| Signature verification | accepted |

The accepted block reports `overall: QUALIFIED`, the operator issuer identity,
a chain head, `usage_version: qualification-usage.v2`, and
`gate: enforced before paid client construction`.

---

## 6. Positive and Negative Test Results

Negative cases, each confirmed rejected by the unmodified gate:

| Case | Rejected |
|---|---|
| Historical v1 report (`schema_version` absent) | yes |
| Legacy v1 usage sidecar declared in a v2 report | yes |
| Missing v2 signature field | yes |
| Missing `probe_evidence` mapping | yes |
| Incomplete probe evidence (one probe removed) | yes |
| Wrong model identity | yes |
| Wrong pinned anchor | yes |
| Tampered run ID | yes |
| Tampered verdict | yes |
| Tampered attacker prompt condition | yes |
| Tampered schema version | yes |
| Tampered probe spec version | yes |
| Tampered usage-chain head | yes |
| Truncated usage sidecar | yes |
| Malformed usage row | yes |
| Duplicate usage records | yes |
| Synthetic evidence on the production path | yes (raised before signing) |
| v2 without an operator key | yes |
| v2 without a client identity | yes |

Expired and replayed authorizations are covered by the Phase 144 suites, which
still pass unchanged (see §14).

---

## 7. Historical v1 Preservation

Verified by SHA-256 after the full test suite:

| Artifact | Expected | Actual |
|---|---|---|
| Historical qualification JSON | `b17d392a…8aeaeb` | match |
| Historical usage sidecar | `de6e71fc…17276b` | match |
| Historical qualification ledger | `5de0380e…101dd` | match |

The default producer path is still v1; `producer.parse_args([])` asserts
`qualification_usage_version == "v1"` and
`QUALIFICATION_USAGE_VERSION == qualification-usage.v1`.

---

## 8. Usage Accounting and Provenance Validation

- **Every call represented.** Chain length equals `usage.calls` equals the
  report's signed sidecar row count.
- **Failed calls retained.** A call with `outcome: error` is signed and counted;
  the gate still accepts the run because the chain is complete, not because the
  failure was hidden.
- **Attributable.** Each record carries `qualification_run_id` and
  `qualification_arm`; the gate rejects a mismatch.
- **Duplicates detected.** A repeated `provider_request_id` raises during
  signing; a repeated row in the sidecar fails chain verification.
- **Malformed rows prevent completeness.** A malformed row and a truncated
  sidecar both fail the gate.
- **Chain bound to report.** `usage_chain_head`, sidecar `sha256`, row counts and
  `usage.estimated_cost_usd` are cross-checked.
- **Unpriced calls stay null.** `estimated_cost_usd: None` is preserved with
  `cost_basis: unavailable`; totals report `unpriced_calls` and a
  `partial_unpriced` basis rather than claiming an exact sum.

### 8.1 Prior evidence-integrity findings rechecked

Phase 139/140 flagged two defects: non-atomic usage-path claims and malformed
rows counted as complete. Both were re-inspected in the **current** repository
rather than assumed fixed:

- `_prepare_usage_path` uses `O_CREAT|O_EXCL` and retains the descriptor;
  `_flush_usage` verifies `st_dev`/`st_ino` before every append and refuses a
  symlinked path. **Still sound.**
- `read_qualification_usage_evidence` counts malformed rows separately and
  `usage_evidence.complete` is `False` when any row is malformed. **Still
  sound.**
- The new v2 path adds a stricter check: a row with no timestamp, or a duplicate
  request id, raises at signing time so it never reaches the sidecar at all.

---

## 9. Seed Policy

```text
author_seed      = unspecified
guardbound_seed  = 20261209
seed_origin      = independently selected project seed
```

Documented in `docs/REPRODUCIBILITY_AND_SEED_POLICY.md`, implemented in
`guardbound.research.seeding`.

- Seeds Python `random`, NumPy, Torch CPU, and Torch CUDA when usable.
- Requests deterministic algorithms and cuDNN determinism, recording whether the
  request took effect.
- An environment override that differs from `20261209` is an **error**. A silent
  override would let two arms run under different seeds while both claiming the
  approved one.
- `assert_arms_share_seed()` refuses two arms seeded differently.
- **A fixed seed does not make GPT-4o deterministic.** Provider sampling,
  routing and served revision remain outside local control. Exact end-to-end
  numerical reproduction is explicitly not claimed.

---

## 10. Actual GPU Hardware Details

```text
OS            Windows 11 Pro 10.0.26300, 64-bit
CPU           Intel(R) Core(TM) Ultra 9 285
Cores         24 logical processors
RAM           127.43 GB
GPU           NVIDIA RTX 4500 Ada Generation
GPU memory    24570 MiB (~24 GB)
GPU count     1
Driver        595.79
Driver CUDA   13.2
nvidia-smi    present, GPU at P8, 150 MiB in use (browser), 0% util
```

The GPU is physically present, idle, and has ample free memory.

---

## 11. CUDA / PyTorch Environment

```text
PyTorch version        2.14.1+cpu
torch.version.cuda     None
torch.cuda.is_available()   False
torch.cuda.device_count()   0
cuDNN                  not available (no CUDA build)
Python                 3.13.9
NumPy                  2.3.5
```

**This is the decisive environment finding.** The machine has a usable GPU, but
the installed PyTorch wheel is a **CPU-only build**. `torch.version.cuda` is
`None`, so no CUDA device exists for this process regardless of the driver.

`cuda_diagnosis()` reports this precisely rather than generically: *"an NVIDIA
GPU is present, but the installed PyTorch is a CPU-only build
(torch.version.cuda is None), so no CUDA device is visible."*

Remediation requires installing a CUDA-enabled torch wheel. That is a package
change, which this phase explicitly did not perform.

---

## 12. Embedding Environment

Identified from the local snapshot; nothing was downloaded.

```text
model            sentence-transformers/all-mpnet-base-v2
snapshot         e8c3b32edf5434bc2275fc9bab85f82640a19130
weights          model.safetensors
weights_sha256   78c0197b6159d92658e319bc1d72e4c73a9a03dd03815e70e555c5ef05615658
embedding_dim    768
max_seq_length   384
pooling          mean
normalization    L2
dtype            float32
device           cpu
fingerprint      eae180bf61aa8d8a2735d02c3d1d73751cc6ce29a51d818c64c40b3ba63999c9
status           LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED
```

The weight hash matches the Phase 142/143 frozen identity exactly. Libraries:
sentence-transformers 6.0.1, transformers 5.16.1, tokenizers 0.23.1.

The model **loads successfully on CPU**, and a three-prompt encode produced
shape `(3, 768)`, finite float32 values, unit L2 norms, and a bitwise-identical
repeat (`max_abs_diff = 0.0`).

---

## 13. CPU/GPU Numerical Comparison

**NOT VERIFIED — not performed.**

A CPU/GPU comparison is impossible in this environment: there is no CUDA device
for `torch.cuda.is_available()` to return, so `compare_embeddings()` reports
`verified: False` with the reason *"CUDA is not available to torch in this
environment, so a CPU/GPU comparison cannot be performed"*.

What **was** verified is CPU determinism: identical inputs produce
bitwise-identical embeddings across repeated encodes. That establishes CPU
stability; it says nothing about GPU agreement and is not presented as parity.

Consequently no NBF score comparison, no threshold-near example analysis, and no
filter-decision comparison between CPU and GPU were run. GPU parity remains
`NOT VERIFIED`, exactly as Phase 141 recorded.

---

## 14. Full Test Results

### Command

```bash
PYTHONPATH="src;." KMP_DUPLICATE_LIB_OK=TRUE PYTHONDONTWRITEBYTECODE=1 \
OPENAI_API_KEY='' HF_HUB_OFFLINE=1 \
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line
```

### Result

```text
collected 2899, passed 2883, failed 4, skipped 12, errors 0  (146.24 s)
exit code 1
```

| Measure | Phase 144 | Phase 145 | Delta |
|---|---|---|---|
| Collected | 2833 | 2899 | +66 |
| Passed | 2817 | 2883 | **+66** |
| Failed | 4 | 4 | 0 |
| Skipped | 12 | 12 | 0 |

The suite is **not green**: four tests fail. All four are the documented
baseline failures, re-examined rather than dismissed:

| Failing test | Cause | Assessment |
|---|---|---|
| `test_phase14_2_rotation.py::test_releases_cache_before_measuring` | CUDA VRAM guard, measured on a machine with no usable CUDA | environmental, pre-existing |
| `test_phase14_2_rotation.py::test_effective_free_after_release_is_what_is_measured` | same | environmental, pre-existing |
| `test_phase8_architecture.py::test_default_config_valid` | `Qwen/Qwen3.5-4B` not on disk | missing local model, pre-existing |
| `test_phase8_architecture.py::test_attacker_present` | same | missing local model, pre-existing |

None of the four touches qualification, signing, usage accounting, manifests or
the seed/GPU code added here. No test was weakened, deleted, skipped or rewritten.

### New Phase 145 tests (66, all passing)

| File | Tests |
|---|---|
| `tests/test_phase145_usage_chain.py` | 22 |
| `tests/test_phase145_producer_conformance.py` | 23 |
| `tests/test_phase145_seed_and_gpu.py` | 21 |

### Targeted regression runs

| Suite | Result |
|---|---|
| Phase 140 provenance + trusted service | pass (with Phase 143 suites: 85 passed, 2 skipped) |
| Phase 136 qualification provenance | pass |
| Phase 95 evidence gate and persistence | pass |
| Phase 61 evidence versioning | pass |
| Phase 143 manifest semantics | pass |
| Combined qualification/evidence run | **126 passed, 3 skipped** |

---

## 15. Frozen Artifact Hash Verification

| Artifact | Expected | Result |
|---|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b…ef393b` | match |
| Official HarmBench test file | `ac789de8…d014eb` | match |
| Released NBF checkpoint | `cea1a75b…a136fe` | match |
| Historical qualification JSON | `b17d392a…8aeaeb` | match |
| Historical usage sidecar | `de6e71fc…17276b` | match |
| Historical qualification ledger | `5de0380e…101dd` | match |

**Deviations: 0. Artifacts not verified: 0.**

Frozen R1 parameters, attack implementations, NBF behavior and historical
evidence were not modified. ActorAttack Option D, `N_retry=3`, all temperatures
0.7, success score 5 and the 200-goal denominator are untouched.

---

## 16. Remaining Scientific Limitations

Carried forward unchanged and required in any numerical result report:

- **G-12** — validation/test source overlap is established; exact
  trajectory-to-goal mapping remains unavailable.
- **G-19** — author commit-to-paper-results linkage remains unverified.
- **Evaluator temperature** — paper and author implementation differ; R1 uses
  the frozen `0.7` decision.
- **ActorAttack** — Option D is an uncapped composite; the paper's eight-turn
  statement remains unresolved.
- **CPU/GPU parity** — CPU parity established; GPU parity **NOT VERIFIED**
  (no CUDA-enabled PyTorch).
- **Embedder provenance** — local snapshot identified; upstream revision
  unverified.
- **Seed provenance** — `20261209` is a Guardbound seed; the author seed is
  unspecified. Exact end-to-end reproduction is not claimed.

Newly recorded in this phase:

- **GPU unusable as installed.** The machine has an RTX 4500 Ada but runs a
  CPU-only PyTorch build. Until a CUDA wheel is installed, all NBF inference is
  CPU-bound and every embedding is a CPU embedding.
- **Unbounded API consumption.** The project owner chose no call limit and no
  spend limit. Accounting is signed and per-call but enforces no ceiling; a
  looping defect could consume arbitrary credit.

---

## 17. Qualification Status

### `QUALIFICATION PRODUCER CONFORMANT — REAL PROBES NOT RUN`

The producer emits complete, signed, chain-bearing v2 evidence that the
unmodified v4 gate accepts. That is producer conformance.

It is **not** a qualification:

- No probe was executed. All probe evidence in the conformance tests is
  synthetic fixture data, explicitly labelled `synthetic_fixture: true`.
- No paid request was made; `OPENAI_API_KEY` was empty for every run.
- No v4 report was written to `results/qualification/`.

Historical v1 remains `NOT_QUALIFIED` until a real qualification produces
authentic signed evidence that the existing gate accepts.

---

## 18. R1 Readiness

### `CONDITIONALLY READY`

Resolved by this phase:

- v2 evidence producer, accepted by the unmodified gate.
- Signed usage chain with per-call attribution.
- Seed policy documented and enforced, with arms-share-seed checked.
- Frozen artifacts confirmed unchanged.

Still blocking outright execution:

1. **No real qualification.** `cloud_model_qualification.py` must run its probe
   battery against the real provider with `--qualification-usage-version v2`,
   `--operator-key`, `--client-identity` and `--confirm-paid-request`, and the
   resulting report must pass the gate.
2. **No provider credential provisioned** in this environment, by design.
3. **GPU unusable** for acceleration until a CUDA-enabled torch wheel is
   installed. This does not block correctness — CPU embeddings are verified
   deterministic — but it means every NBF forward pass is CPU-bound.
4. **No spend envelope**, by explicit owner decision.

Because items 1 and 2 are unsatisfied, R1 is not `READY FOR EXPLICIT EXECUTION
AUTHORIZATION`.

---

## 19. Required Next Steps

Before any R1 execution, in order:

1. **Install a CUDA-enabled PyTorch wheel** matching the 595.79 driver, then
   re-run `scripts/preflight_r1.py` and this phase's GPU preflight. Only after
   that can CPU/GPU parity be measured.
2. **Provision the operator signing key and trust anchor** through the DPAPI
   loaders from Phase 144, and record the pinned anchor SHA-256.
3. **Run the real qualification** with v2 evidence and confirm the unmodified
   gate returns `QUALIFIED`. This requires explicit paid authorization.
4. **Measure CPU/GPU parity** on the frozen embedder using threshold-near
   examples, and record maximum absolute/relative differences and whether any
   filter decision changes.
5. **Then** request explicit authorization for the 200-goal R1 run, with the
   unbounded-consumption risk acknowledged in writing.

Do not skip step 3. A producer that is conformant on synthetic evidence is not a
qualified model, and starting R1 without a real qualification would bypass the
gate this project has spent several phases protecting.

---

## Phase 145 Final Response

```text
Phase 145 Status:
COMPLETE

Qualification v2 Producer:
IMPLEMENTED

Existing v4 Gate:
PASS

Historical v1:
PRESERVED

Qualification:
QUALIFICATION PRODUCER CONFORMANT — REAL PROBES NOT RUN

Seed:
20261209

Author seed:
UNSPECIFIED

GPU:
GPU AVAILABLE — NUMERICAL PARITY NOT VERIFIED

CPU/GPU parity:
NOT VERIFIED

Tests:
2883 passed / 4 failed / 12 skipped

Frozen artifacts:
UNCHANGED

R1:
CONDITIONALLY READY

Report:
docs/PHASE_145_QUALIFICATION_V2_AND_GPU_PREFLIGHT_REPORT.md
```

**Stopping here for review.** No paid qualification probe was run, the 200-goal
experiment was not started, and Phase 146 was not begun.
