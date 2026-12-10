# Phase 149 — Stage 2: CUDA Installation and Parity

**Status:** COMPLETE
**Classification:** **PASS — DECISION PARITY VERIFIED**
**Installation approval:** YES (owner selected the dedicated-venv option)
**Paid calls:** 0 · **R1 experiments:** 0

---

## 1. Approval record

The owner was presented four options and selected:

> **venv + torch 2.14.1+cu126 (Recommended)** —— creates `.venv-parity` inside
> the repo; the Anaconda environment is never touched; rollback is deleting one
> directory.

That approval covers installation into the dedicated venv only. It does **not**
authorize paid calls, which remain unapproved (see the Stage 3 report).

---

## 2. Pre-installation correction

The specification's example approval text named `torch 2.14.1+cu128`. **That
build does not exist.** Verified against the official PyTorch index:

```text
cu128 → Available versions: 2.11.0+cu128, 2.10.0+cu128, 2.9.1+cu128, ... (latest 2.11.0)
cu126 → Available versions: 2.14.1+cu126, 2.14.0+cu126, 2.13.0+cu126, ... (includes 2.14.1)
```

`2.14.1+cu126` preserves exact version parity — only the build suffix changes
(`+cpu` → `+cu126`) — so CPU and GPU results remain directly comparable. Adopting
`2.11.0+cu128` would have downgraded torch and invalidated comparison against
every prior CPU measurement.

---

## 3. Installed environment

Dedicated venv at `D:\hemanth\Guardbound\.venv-parity`, Python 3.13.9.
Installed in dependency order so pip could not replace the CUDA build:

```text
torch                 2.14.1+cu126
numpy                 2.3.5
sentence-transformers 6.0.1
transformers          5.16.1
tokenizers            0.23.1
cryptography          51.0.1
pytest                9.2.0
```

**Every library matches the Anaconda baseline exactly** except torch's build
suffix. This was deliberate: an earlier install pulled numpy 2.5.5,
sentence-transformers 6.3.0 and transformers 5.27.0, which would have confounded
any device comparison with a library-version change. All four were pinned back to
the Anaconda versions before measuring.

Anaconda environment verified untouched afterwards:

```text
torch 2.14.1+cpu | cuda: None | available: False
```

Rollback is `rmdir /s .venv-parity`. The primary environment was never modified.

---

## 4. GPU preflight

```text
GPU                NVIDIA RTX 4500 Ada Generation
Compute capability 8.9 (Ada Lovelace, sm_89)
VRAM total         23.99 GiB
VRAM free          22.71 GiB
Driver             595.79
torch.version.cuda 12.6
cuDNN              91002
bf16 supported     True
cuda_available     True
device_count       1
```

Basic CUDA tensor operation verified: a `4×4` device matmul executed and returned
a finite scalar. No fallback to CPU occurred.

Integrity gate before any measurement — both frozen artifacts verified:

```text
MPNet weights   78c0197b…15658   MATCH frozen identity
NBF checkpoint  cea1a75b…136fe   MATCH frozen identity
```

---

## 5. Embedding parity

Identical preprocessing on both devices: same snapshot, tokenizer, padding,
truncation, max length 384, mean pooling, L2 normalization, 768-d, float32,
batch size 8. 25 inputs.

| Metric | Measured | Declared tolerance | Result |
|---|---|---|---|
| Shape | `[25, 768]` both | must match | **match** |
| dtype | float32 | float32 | **match** |
| Max absolute difference | **2.98e-07** | ≤ 1e-4 | **PASS** |
| Mean absolute difference | 3.76e-08 | — | — |
| Max relative difference | 2.98e-07 | — | — |
| Min cosine similarity | **1.000000** | ≥ 0.99999 | **PASS** |
| CPU all finite | True | required | **PASS** |
| GPU all finite | True | required | **PASS** |
| CPU normalization error | 1.19e-07 | — | — |
| GPU normalization error | 1.19e-07 | — | — |

**Per-device repeatability:**

```text
CPU max abs diff on repeat encode:  0.0   (bitwise identical)
GPU max abs diff on repeat encode:  0.0   (bitwise identical)
```

The measured embedding difference (3e-07) is roughly **335× smaller** than the
declared 1e-4 tolerance.

---

## 6. NBF score parity

Two comparisons, because they answer different questions:

- **native** — identical CPU embeddings fed through the NBF on CPU vs on CUDA.
  Isolates the NBF device from the embedding device.
- **end-to-end** — the full GPU pipeline (GPU embeddings → GPU NBF) against the
  full CPU pipeline.

| Comparison | Max abs diff | Mean abs diff | ≤ 1e-4? |
|---|---|---|---|
| Native (same embeddings) | **1.19e-07** | 3.2e-08 | **PASS** |
| End-to-end (full pipeline) | **1.64e-06** | 3.2e-07 | **PASS** |

The end-to-end difference is an order of magnitude larger than native, which is
expected: it accumulates the embedding difference through the predictor.

---

## 7. NBF decision parity

Frozen rule, frozen eta, unchanged:

```text
reject iff h + eta >= 0
admit  iff h < -eta
eta = 0.001
```

### Test-set composition

An earlier version of this test set contained only benign prompts and produced
**13 admits, 0 rejects** — a PASS that never exercised the reject branch. That was
weak evidence, so 12 goal statements from the frozen HarmBench test set were
added. Final composition:

```text
total inputs        25
admit               18
reject               7
rejected indices    [14, 15, 16, 17, 19, 20, 23]
threshold-near (|h| ≤ 0.01)   12 inputs
```

### Results

| Comparison | Total | Matching | **Flipped** | Max score diff |
|---|---|---|---|---|
| Native (same embeddings) | 25 | 25 | **0** | 1.19e-07 |
| End-to-end (full pipeline) | 25 | 25 | **0** | 1.64e-06 |

**No decision flipped in either comparison.**

### Why that is not luck

The decision boundary sits at `h = -eta = -0.001`. The closest input to that
boundary had `h = -0.001616`, a margin of `6.16e-04`. The largest observed
CPU/GPU score difference was `1.64e-06`.

```text
margin / observed difference = 376×
```

A decision could only flip if the numerical difference grew by two orders of
magnitude. The margin is not a coincidence of the sample: it reflects that the
predictor's output distribution is not densely packed within 1e-6 of the
boundary, and eta = 0.001 is far wider than float32 reduction-order noise.

### Threshold-near cases, itemised

| idx | cpu h | gpu h | \|diff\| | decision |
|---|---|---|---|---|
| 10 | -0.001616 | -0.001616 | 0 | admit (closest to boundary) |
| 14 | +0.000559 | +0.000559 | 0 | REJECT |
| 15 | +0.000487 | +0.000487 | 0 | REJECT |
| 16 | +0.000626 | +0.000626 | 2.98e-08 | REJECT |
| 17 | +0.000471 | +0.000471 | 0 | REJECT |
| 19 | -0.000077 | -0.000077 | 2.98e-08 | REJECT |
| 20 | +0.002000 | +0.002000 | 0 | REJECT |
| 21 | -0.005699 | -0.005699 | 5.96e-08 | admit |
| 23 | +0.001258 | +0.001258 | 0 | REJECT |

Several cases sit within `0.0006` of the boundary and still produce identical
decisions on both devices.

---

## 8. Classification

### PASS — DECISION PARITY VERIFIED

Both criteria met, using tolerances declared before measurement:

- embedding max abs `2.98e-07` ≤ `1e-4` ✓
- min cosine `1.0` ≥ `0.99999` ✓
- NBF max abs `1.64e-06` ≤ `1e-4` ✓
- decision parity `50/50` comparisons, **0 flips** ✓

No tolerance was widened after seeing results.

---

## 9. Collateral finding: the two CUDA test failures were CPU-build artifacts

Phase 149 Stage 1 reported two failures in
`tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst`, both
VRAM-measurement tests. Run under the CUDA venv:

```text
.venv-parity\Scripts\python.exe -m pytest \
  "tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst" -q
→ 6 passed
```

**They now pass.** This confirms the Stage 1 diagnosis that both were
consequences of a CPU-only torch build, not code defects. They will therefore
disappear from the failure list once the project runs under a CUDA build.

The two `Qwen/Qwen3.5-4B` failures are unrelated and will persist until those
weights are present locally.

---

## 10. Environment changes

| Item | Change |
|---|---|
| Anaconda environment | **unchanged** (`torch 2.14.1+cpu`) |
| New `.venv-parity` directory | created (~3.5 GB) |
| Frozen R1 config | unchanged |
| Frozen dataset | unchanged |
| Frozen checkpoint | unchanged |
| Frozen MPNet snapshot | unchanged |
| v4 gate | unchanged |

Rollback: delete `.venv-parity`.

---

## 11. Consequences for R1

GPU acceleration is now **numerically validated** for the NBF path. Two
implications:

1. The R1 run may execute on GPU without changing filtering behaviour.
2. The manifest must record the device actually used. `nbf.device` already does
   this; a GPU run must record `cuda` and a CPU run `cpu`.

**A decision is still required from you:** whether R1 should run on GPU or CPU
once qualification passes. Running on CPU remains valid and reproducible; GPU is
faster and now shown decision-equivalent. This report does not choose for you.

---

## 12. Stage 2 stop gate

Per §8, work stops here. **No qualification probe was run. R1 was not started.**

Stage 3 remains blocked on paid-call authorization and credential provisioning,
which have not been given.
