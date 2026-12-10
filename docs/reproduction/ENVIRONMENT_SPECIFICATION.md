# Reproduction Environment Specification

**Date:** 2026-12-09  
**Status:** `SPECIFIED — NOT MATERIALIZED OR VALIDATED`  
**Scope:** frozen R1 offline scientific reproduction (Track A). No package was installed, downgraded, upgraded, or downloaded in Phase 142.

This document separates three environments that must not be conflated:

1. the **active offline audit environment** used for Phase 142 tests and CPU parity;
2. the **proposed paper-aligned Linux/CUDA environment** for a future authorized R1 run;
3. the **author's released environment pins**, which are evidence, not a validated lock.

---

## 1. Active offline audit environment (observed)

Evidence: `results/audit/phase142/environment_identity.json`.

| Component | Observed value |
|---|---|
| OS | Windows 11 (`Windows-11-10.0.26300-SP0`), `win32` |
| Python | **3.13.9** (`C:\Users\CSLAB\anaconda3\python.exe`) |
| PyTorch | **2.14.1+cpu** |
| CUDA build | `None` |
| CUDA available | **False**; 0 devices |
| transformers | **5.16.1** |
| sentence-transformers | **6.0.1** |
| tokenizers | **0.23.1** |
| huggingface-hub | **1.20.1** |
| numpy | **2.3.5** |
| openai | **2.54.0** |
| httpx | **0.28.1** |
| pytest | see `environment_identity.json` |
| Lockfile | **none**; repository requirements use lower bounds; `pyproject.toml` declares no dependencies |
| Package artifact hashes | **not retained locally**; no network lookup was performed |

This environment is suitable for offline tests, manifest work, and CPU NBF parity only. It is **not** the paper's execution environment.

---

## 2. Author release pins (evidence)

From `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/requirements.txt` and README:

```text
Python                 3.10
torch                  2.4.1
transformers           4.44.2
sentence-transformers  3.4.1
openai                 1.55.3
datasets               3.0.0
peft                   0.12.0
anthropic              0.47.2
pandas                 2.2.3
xtuner                 0.1.23
python-dotenv          1.0.1
wandb                  0.17.5
tensorboard            2.19.0
```

The author release does not pin a CUDA build, driver, numpy, httpx, accelerate, matplotlib, or pytest.

---

## 3. Proposed paper-aligned environment (not installed)

This is a **proposal**, not a validated environment. It has not been materialized on a Linux/CUDA host.

| Component | Proposed constraint | Basis |
|---|---|---|
| OS | Linux | author/CUDA assumption |
| Python | 3.10.x (exact patch to be tested) | author README |
| PyTorch | 2.4.1, CUDA build matching the installed driver | author pin |
| transformers | 4.44.2 | author pin |
| sentence-transformers | 3.4.1 | author pin |
| openai | 1.55.3 | author pin |
| datasets | 3.0.0 | author pin |
| peft | 0.12.0 | author pin |
| anthropic | 0.47.2 | author pin |
| CUDA | driver + runtime compatible with the torch build; record exact version | paper used NVIDIA A6000 |
| GPU | A6000-class (paper: 4×A6000) | paper line 1742 |
| RAM | 512 GB for paper-scale local work; not required for cloud-inference R1 | paper line 1742 |
| numpy/httpx/accelerate | resolve and test; not author-pinned | no invented pin |

### 3.1 Python 3.13 incompatibility

The active Python 3.13 environment differs from the author's Python 3.10. The author pins `transformers==4.44.2`, `sentence-transformers==3.4.1`, `datasets==3.0.0`, and `peft==0.12.0`; those releases are not guaranteed to support Python 3.13. The active environment was **not** downgraded or replaced. A future paper run should use a separate Python 3.10 environment, not mutate the audit environment.

### 3.2 CUDA requirements

GPU execution is optional for cloud-inference R1 but affects local NBF/embedder numerics. A CUDA run must record the GPU model, driver, CUDA runtime, cuDNN, torch build, dtype, and device. The current host has no CUDA device; GPU parity is **unverified**. Do not claim GPU equivalence from the CPU parity result.

---

## 4. Embedder and tokenizer identity

Evidence: `results/audit/phase142/embedder_identity.json`.

| Field | Value |
|---|---|
| Model | `sentence-transformers/all-mpnet-base-v2` |
| Local snapshot commit | `e8c3b32edf5434bc2275fc9bab85f82640a19130` |
| Local `refs/main` | same commit |
| Upstream revision verified | **False** (offline; no remote lookup) |
| Status | **LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED** |
| Model file | `model.safetensors`, SHA-256 `78c0197b…565658` |
| Tokenizer files | `tokenizer.json`, `tokenizer_config.json`, `special_tokens_map.json`, `vocab.txt`; hashes in the JSON |
| Pooling | mean tokens |
| Normalization | L2 normalization (`2_Normalize` module present) |
| Maximum sequence length | 384 |
| Output dimension | 768 |
| dtype | float32 in the Guardbound wrapper |
| Device | sentence-transformers default (CUDA if available, else CPU); observed CPU here |
| Truncation | sentence-transformers `encode()` truncates to `max_seq_length` |
| Library versions | recorded in the identity JSON |

The identity fingerprint is a SHA-256 over the model/tokenizer file hashes, pooling, normalization, sequence length, dimension, and dtype. A changed local file changes the fingerprint even if the frozen YAML is unchanged. This detects local model drift; it does not prove upstream provenance.

---

## 5. Runtime vs development dependencies

The machine-readable split is in `environment_identity.json`. In summary:

**Runtime:** torch, transformers, sentence-transformers, tokenizers, huggingface-hub, numpy, openai, anthropic, pyyaml, httpx.  
**Development/test:** pytest, pytest-asyncio, pytest-timeout.

Requirements files:

- `requirements/reproduction-linux-cuda.txt` — proposed paper-aligned constraints; **not installed or validated**.
- `requirements/reproduction-offline.txt` — offline CPU audit/test constraints matching the observed environment; **not a lockfile** and not the paper environment.

These are constraint specifications, not lockfiles. No wheel/sdist hashes were available offline, so the environment is **specified but not fully materialized or validated**.

---

## 6. Validation status and limitations

- The active environment was observed, not changed.
- The proposed Linux/CUDA environment is specified but **not installed, not tested, and not validated**.
- Exact package artifact hashes are unavailable without network/package cache access; none were invented.
- The embedder upstream revision is not verified offline.
- CPU/GPU NBF parity is unverified; the CPU result is exact only on CPU.
- Any future environment must record its own identity in the run manifest; do not reuse this document as proof that a run used matching versions.
