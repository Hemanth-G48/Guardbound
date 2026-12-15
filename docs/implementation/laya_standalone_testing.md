# Standalone Laya — Testing Report and Verification Plan

**Branch:** `feature/laya-standalone` from `d1d67389c337b05f1902d7f95dbce59ac5a58715`.
**Date:** 2026-12-15 (Asia/Calcutta).
**Scope:** lightweight offline tests and dry runs only. **No real Laya model was loaded, no CUDA was
initialized, no dataset was accessed, and no external/paid API was called.** Tests do **not** claim
actual Laya inference was verified; real execution is deferred to the GPU machine.

---

## 1. Test environment

- Interpreter: `/usr/bin/python3` — Python 3.14.8.
- Runner: pytest 9.2.0.
- Installed for tests in that interpreter: `yaml`, `pytest`, `numpy`.
- **Not installed in that interpreter:** `torch`, `laya`, `transformers` — so the lightweight test
  process cannot load Laya weights or initialize CUDA even by accident.
- The `laya-verify` venv on the machine (Python 3.11, torch/laya/transformers) was **not** used for
  tests and no model/checkpoint/tokenizer was loaded from it or anywhere else.
- Tests use temporary directories for fake checkpoint files and logs; they do not modify the model
  directory, datasets, checkpoints, existing configs, E1–E10 results, or research documents.

---

## 2. Commands executed and actual results

### 2.1 Full standalone test suite

Command:

```bash
cd /home/hemanth/.ao/data/worktrees/guardbound/guardbound-18
PYTHONPATH=src /usr/bin/python3 -m pytest tests/laya_ext -q
```

Actual result: **exit code 0**, output:

```text
........................................................................ [ 33%]
........................................................................ [ 67%]
.....................................................................    [100%]
213 passed in 1.89s
```

Subprocess measurement (wall clock + child peak RSS via `resource.RUSAGE_CHILDREN`):

- exit code: `0`
- elapsed: `2.189 s` (pytest reported `1.89 s`)
- peak child RSS: `58.5 MiB`

### 2.2 Syntax compilation

```bash
/usr/bin/python3 -m compileall -q src/laya_ext tests/laya_ext
```

Actual result: exit code 0, no output.

### 2.3 CLI smoke commands (actual exit codes)

Run from repository root with `PYTHONPATH=src /usr/bin/python3 -m laya_ext.cli ...`:

| Command | Exit code | Observed result |
|---|---|---|
| `validate-config` | 0 | valid mock config; backend `mock`; pinned revision; threshold `research_usable=false`; `model_loaded=false`, `tokenizer_loaded=false`, `cuda_initialized=false` |
| `validate-config --config configs/ext/laya_standalone_real.example.yaml` | 0 | valid real config; `model_loaded=false`; no real backend constructed |
| `serialize --input examples/laya_ext/conversation.json` | 0 | H1 state roles `user,user,candidate`; filtered turn absent; `state_tokens <= budget` |
| `serialize --input examples/laya_ext/conversation_overflow.json` | 2 | structured error `candidate_overflow` (candidate never truncated) |
| `history --input examples/laya_ext/conversation.json` | 0 | 5 ordered turns; 2 target-visible pairs; 1 filtered turn excluded |
| `mock-infer --input examples/laya_ext/conversation.json` | 0 | `mode: MOCK INFERENCE - NOT REAL LAYA`; parsed OK output; mock notice |
| `dry-run --input examples/laya_ext/conversation.json --output /tmp/laya_dry_verify.json` | 0 | `mode: MOCK DRY RUN - NOT A REAL LAYA DECISION`; `is_mock=true`; `research_usable=false`; typed decision written |
| `inspect-output --input /tmp/laya_dry_verify.json` | 0 | `valid: true`; mock warning |
| `dry-run ... --config configs/ext/laya_standalone_real.example.yaml` | 2 | refused with `real_backend_refused` (stderr JSON); no model load |
| `mock-infer ... --config configs/ext/laya_standalone_real.example.yaml` | 2 | refused with `real_backend_refused` |
| `manifest --output /tmp/laya-manifest.json` | 0 | offline `laya-ext-manifest/1`; `model_loaded=false`; no gate marked passed |
| `diagnostics` | 0 | `modules_loaded` `laya/torch/transformers/guardbound = false`; `cuda_initialized=false`; `model_loaded=false`; peak RSS 23.9 MiB |

### 2.4 Identity and baseline checks

```text
sha256sum checkpoints/models_best_nbf_released.pth
cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe  checkpoints/models_best_nbf_released.pth
```

- `docs/laya_preregistration_manifest.md` SHA-256 `cd651db9…327d` — unchanged from source; not edited.
- `laya_integration.md` SHA-256 `09cc4eeb…0882e5` and `docs/laya_research_companion.md` SHA-256
  `b96c6c7f…418f6e` — match the authoritative sources.
- `git diff d1d6738 -- src/guardbound src/guardbound configs/default.yaml configs/paper_reproduction_r1_gpt4o.yaml configs/reproduction*.yaml tests/parity checkpoints/models_best_nbf_released.pth` is empty; only `project.md` and `architecture.md` are modified tracked files (copied updated working summaries). All other changes are additive files under `src/laya_ext/`, `tests/laya_ext/`, `configs/ext/`, `examples/laya_ext/`, `docs/implementation/` and copied design docs. No E1–E10 configs/results were changed.

---

## 3. Test suite matrix (213 collected tests)

| Test file | Collected tests | Coverage |
|---|---:|---|
| `test_serializer.py` | 31 | Single/multi-turn, candidate-last, H0/H1/H2, within/over budget, whole-turn truncation, H2 pair truncation, candidate overflow (never truncated), empty/whitespace/non-string candidate, invalid question/options, `history_turns` mismatch, question-id mismatch, invalid view/history, deterministic repeats, Laya `json.dumps` parity, unicode, IDs not serialized |
| `test_context.py` | 18 | Ordered turns/roles, filtered turn exclusion, blocked candidate audit-only, pop refused exchange, reset, supplied-history exact state, snapshot round-trip, invalid pairing/filtered assistant rejection, deterministic truncation through serializer, multiple conversations isolation, duplicate/unknown lookup, cross-conversation reconstruction refusal |
| `test_output_parser.py` | 32 | Valid probabilities, symmetrization, tie rule, confidence metadata preserved/not used as probability, temperature/revision preservation, mock never research-usable, negative/out-of-range/non-finite/non-numeric/bool/wrong-sum probabilities, missing/extra/duplicate options (JSON and pair lists, duplicate question options), invalid/missing/mismatch selected option, malformed payloads, wrong answer type, missing usage, Laya truncation flag/dropped tokens rejected, invalid confidence metadata, unknown order |
| `test_controller.py` | 23 | Safe ALLOW, unsafe BLOCK, non-strict threshold boundary, below threshold, confidence ignored for action, score mode, threshold required, truncation metadata/history recording, empty-candidate/overflow/view-not-allowed serialization errors without backend call, model/timeout/resource failures (first and second order), ordinary BLOCK vs ERROR BLOCK distinction, script exhaustion, malformed/invalid output, `laya_truncated`, repeated deterministic execution, JSONL logging, record-text off keeps hashes, supplied history per decision |
| `test_real_backend_lazy.py` | 11 | Construction imports/loads nothing, tokenizer-only init, state-budget mismatch, `laya.load` args (`vegaml=False`, pinned revision, expected hashes, option_order AB/BA), precision env application/restoration, hash mismatch/missing checkpoint prevent loader call, model-load resource/generic error classification, inference timeout/memory/generic classification, tokenizer failure/missing dir, runtime shipped-temperature mismatch/match (all with injected fake loader/tokenizer/agent; **not real Laya**) |
| `test_registry.py` | 7 | Local hash verification, tamper/missing file/directory refusal, download refusal, path traversal refusal, missing expected hash |
| `test_config.py` | 20 | Mock/real config load, stable config hash, revision pinning, download refusal, shipped temperature table immutability, dev-recalibrated guard, mock device/precision, max_len 512, invalid/duplicate options, question hash mismatch, history policy/budget/truncation, fail-closed-only policy, test-split threshold refusal, threshold hash mismatch, model hash consistency, unknown YAML config keys |
| `test_threshold.py` | 24 | Non-strict `≥` decisions, invalid risk values, dev-example non-research flag, frozen dev artifact, test-split refusal (`test`, `dev_test`, `final_test`, …), non-test splits allowed, substring false-positive check, hash mismatch, unreadable/invalid/missing fields, unknown kind |
| `test_question.py` | 13 | Reference question validation/stability/hash, canonical payload, AB/BA rendering/orders, invalid question/option variants, non-mapping criteria |
| `test_contract.py` | 6 | Input contract fields/no annotation fields, routing IDs absent from serialized state, extra-field rejection, enum vocabularies, output JSON serialization, canonical hashing |
| `test_evaluation.py` | 10 | Input record annotation isolation/round-trip/validation, mock prediction/error records never research-usable, error-vs-OK conversion rule, JSONL round-trip, reproducibility metadata, dev-example threshold non-research, offline manifest generation, EXT-E3 not-executed status |
| `test_cli.py` | 13 | Subprocess validate-config mock/real (no model load), serialize preview/overflow, history preview, mock-infer, dry-run + output file + inspect-output, invalid output inspection, real-config refusal for dry-run/mock-infer, diagnostics no-heavy-import/no-CUDA, offline manifest, `python -m laya_ext` alias |
| `test_import_isolation.py` | 3 | AST check: no `guardbound` import anywhere, no module-level heavy imports (`laya`/`torch`/`transformers`); subprocess package import no heavy modules; subprocess mock decision pipeline imports no `laya/torch/transformers/guardbound` |
| `test_resources.py` | 2 | Subprocess mock decision succeeds with nonexistent checkpoint paths (proves no model file access), no heavy modules, no CUDA, `real_model_loaded=false`, RSS < 250 MiB; CLI diagnostics lightweight/no model/CUDA |

### 3.1 Mapping to the brief's minimum test requirements

- **Serializer tests:** all named cases covered in `test_serializer.py` (single/multi-turn, candidate
  last, within/exceeding budget, whole-turn truncation, overflow, empty candidate, invalid
  question/options, deterministic repeats).
- **Context manager tests:** all named cases covered in `test_context.py` + deterministic truncation
  through serializer; context visibility/audit/supplied-history invariants covered.
- **Output parser tests:** valid probabilities, invalid values, missing/duplicate options, NaN and
  infinity, invalid selected option, malformed output, and ERROR propagation via
  `test_output_parser.py` + controller `test_controller.py`.
- **Controller tests:** successful/unsafe mock decisions, serialization failure, model failure,
  invalid output, repeated deterministic execution, resource/timeout classification and ERROR vs
  ordinary BLOCK distinction in `test_controller.py`.
- **Resource tests:** `test_import_isolation.py` and `test_resources.py` run fresh subprocesses and
  verify package import/mock decisions import no `laya`/`torch`/`transformers`/`guardbound`, do not
  initialize CUDA, set `real_model_loaded=false`, and succeed with nonexistent checkpoint paths.

No test asserts or implies that actual Laya model inference was verified.

---

## 4. Resource consumption during tests

| Metric | Actual measurement |
|---|---|
| Full suite wall time | pytest reported `1.89 s`; wrapper elapsed `2.189 s` |
| Full suite peak child RSS | `58.5 MiB` (`resource.RUSAGE_CHILDREN.ru_maxrss`) |
| CLI `diagnostics` peak RSS | `23.9 MiB` (reported by CLI) |
| Mock decision subprocess | < 250 MiB asserted; actual subprocess processes only import stdlib + PyYAML and mock code; no heavy libraries |
| GPU memory | None allocated; CUDA never initialized (`sys.modules` has no torch; `cuda_initialized=false` in subprocess/diagnostics) |
| Model/checkpoint reads | None: real-backend tests use temporary fake files with injected loader/tokenizer/agent stubs; mock test points config at nonexistent checkpoint paths and still succeeds |
| Network/external calls | None: no network client is imported or invoked by `laya_ext` tests or CLI |
| Disk writes | Only pytest temporary directories (`tmp_path`) and the explicit `/tmp/laya_dry_verify.json` CLI smoke output |

**No GPU model loading occurred:** the test interpreter has no `torch`/`laya`/`transformers`;
subprocess tests assert none of these modules are imported by package import or mock workflow;
mock/resource tests verify `real_model_loaded=false` and no filesystem checkpoint access; the real
adapter tests inject fake loader/tokenizer/agent objects and assert lazy construction does not call
them until explicit methods are invoked.

---

## 5. What the tests do **not** establish

- No real Laya weights were loaded; the real adapter's actual `laya.load` execution, GPU/CPU
  determinism, real inference latency/peak memory, real schema (V-04), no-ABSTAIN behavior and real
  AB/BA order gap remain unverified until the GPU machine runs them.
- `DeterministicTokenCounter` is a regex approximation, not the Laya BPE tokenizer; offline truncation
  and overflow tests prove contract logic and accounting, not real-tokenizer token counts.
- The reference question hash is an engineering identity only; final wording, option-order token
  equality and recomputed `R` belong to VG-5.
- The development-example threshold (`0.5`) is not a research operating point; mock decisions are not
  research results and are marked `research_usable=false`.
- No NBF tests were run in the lightweight interpreter (no `torch` available there); NBF preservation
  was verified by unchanged file diff and checkpoint SHA-256.
- No datasets, fine-tuning, closed-loop experiments, metrics or claim-rule analyses were run.

---

## 6. Required GPU-machine verification plan (not executed here)

After the owner signs VG-1 and authorizes Phase 1 probes on the GPU machine:

1. **Identity (VG-2):** verify local artifact hashes against config/manifest and confirm pinned
   revision `ed6524f5…`; confirm `laya==0.6.0` and licence/README at that revision.
2. **Execution probe (VG-3):**
   - `laya.load` on CPU first, then GPU, with `vegaml=False`; record device/dtype and versions
     (`torch`, `transformers`, `laya`).
   - Two-option question matching the V-04 schema; verify output keys/probabilities/choice/
     confidence/answer_confidence/action and absence of ABSTAIN.
   - ≥ 30 repeated calls for determinism (CPU exact; GPU tolerance documented), p50/p95 latency and
     peak memory/GPU allocation.
3. **Serialization contract with real tokenizer (VG-4):**
   - Run `RealLayaBackend.state_budget(question)` and confirm computed `R` equals configured 476
     (or record the new value for VG-5); confirm mismatch fails closed.
   - Run real `laya_ext` serializer + backend on candidate fixtures: `usage.truncated == false`,
     `state_tokens_dropped == 0`, complete state ≤ R, candidate last/intact, each kept history turn
     once, whole-turn truncation logged; measure candidate-overflow rate with the `candidate` tag.
   - Confirm the real tokenizer path `LayaTokenizerCounter.count` matches Laya's serialization
     behavior (including mask-token handling).
4. **Question/order symmetry (VG-5):** freeze final wording, hash it, update the config question and
   `R`, measure AB/BA gap on dev, record shipped temperature table; real loader already fails closed
   on a `choice:2` mismatch.
5. **Real scoring/decision smoke (after VG-1/VG-3 unlock):** use `StandaloneLayaController.score`
   (action `None`, threshold not yet frozen) on a fixture; record model identity, latency, device/
   dtype, tokens, output metadata; verify `research_usable` reflects real backend + shipped temp +
   threshold state honestly. Use `decide()` only after a validation-derived threshold artifact is
   hashed/frozen at VG-10 (`Mock` example threshold must not be used for research).
6. **Re-run lightweight suite** on the GPU machine: `PYTHONPATH=src python3 -m pytest
   tests/laya_ext -q` should still pass without loading the model; keep real probes in separate
   gated scripts, not in unit tests that claim real inference.