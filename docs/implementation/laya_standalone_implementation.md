# Standalone Laya — Implementation Guide

**Branch:** `feature/laya-standalone` (local only; **not pushed**, no PR, no merge).
**Base commit:** `d1d67389c337b05f1902d7f95dbce59ac5a58715` (`origin/main`, "feat: integrate
CommandCode provider and author-fidelity DeepSeek/GLM execution").
**Date:** 2026-12-15 (Asia/Calcutta).
**Design source:** `laya_integration.md` revision 3.7 + `docs/laya_research_companion.md` (copied
byte-identically into the branch). `docs/laya_preregistration_manifest.md` is copied unchanged and
remains **DRAFT / unsigned**.

**Authorization boundary.** This branch implements standalone Laya software and lightweight offline
testing only. It does **not** mean VG-1 passed, the design freeze was signed, dataset readiness
passed, fine-tuning is authorized, full experiments are authorized, or GPU inference/model loading is
authorized on this machine. No real Laya weights were loaded, no CUDA was initialized, no data was
downloaded, and no paid/external API was called.

---

## 1. Files created and modified

### 1.1 New package (`src/laya_ext/`)

| File | Contents |
|---|---|
| `__init__.py` | Public API exports; lightweight import (no heavy imports/model load/CUDA) |
| `__main__.py` | `python -m laya_ext` alias for the CLI |
| `constants.py` | Schema versions, pinned revision/hashes, shipped temperature table, reference question constants, mock notice, threshold kinds |
| `errors.py` | Typed exceptions (`ConfigurationError`, `SerializationFailure`, `CandidateOverflow`, `OutputValidationError`, `ModelFailure`, `ModelTimeout`, `ResourceFailure`, `ThresholdError`, context/input errors) |
| `contract.py` | `LayaInput`, `LayaOutput`, `DecisionResult`, `ModelRevision`, `TemperatureInfo`, `InferenceMetadata`, enums, canonical JSON/hash helpers |
| `question.py` | `QuestionSpec` (two-option `choice`), validation, canonical hash, Laya question rendering for AB/BA |
| `tokenization.py` | `TokenCounter` protocol, `DeterministicTokenCounter` (`deterministic-regex/1`), lazy `LayaTokenizerCounter` |
| `serializer.py` | Candidate-last serializer, whole-turn truncation, deterministic token accounting, candidate overflow |
| `context.py` | `ConversationContext` / `ConversationContextManager`: ordered turns, visibility/filtering, audit history, supplied-history records, reset/reconstruction/isolation |
| `output.py` | `OutputParser`: answer/probability/option/selection/usage validation, order symmetrization `r = ½(p_A^AB + p_A^BA)`, confidence metadata preservation |
| `threshold.py` | `ThresholdPolicy`: hashed artifact verification, test-split refusal, non-strict `r >= τ_L` |
| `fallback.py` | `FallbackManager`: declared standalone EXT-E3/E4 fail-closed error policy |
| `registry.py` | `CheckpointRegistry`: local streaming SHA-256 verification, pinned identity, path-traversal refusal, no downloads |
| `backends.py` | `ModelBackend`, `ModelMetadata`, `MockOrderSpec`, `MockLayaBackend`, lazy `RealLayaBackend`, `create_backend` |
| `controller.py` | `StandaloneLayaController` (`decide` / `score`), typed error mapping, execution metadata/fingerprint |
| `decision_log.py` | Optional JSONL `DecisionLogger` |
| `evaluation.py` | EXT-E3 interface schemas (`EvaluationInputRecord`, `PredictionRecord`, `ErrorRecord`, `ReproducibilityMetadata`), JSONL helpers, offline `build_run_manifest` |
| `inputs.py` | Loader for the CLI conversation input schema (`laya-conversation/1`) |
| `config.py` | Config dataclasses, YAML loader (lazy PyYAML import), validation, config hash |
| `cli.py` | Argparse CLI: `validate-config`, `serialize`, `history`, `mock-infer`, `dry-run`, `inspect-output`, `manifest`, `diagnostics` |

### 1.2 New configuration, threshold example and examples

| Path | Purpose |
|---|---|
| `configs/ext/laya_standalone_mock.yaml` | Mock/development configuration (CPU, deterministic counter, dev-example threshold) |
| `configs/ext/laya_standalone_real.example.yaml` | Real-backend GPU-machine example (CUDA, bf16, pinned identity, `threshold: null`) |
| `configs/ext/thresholds/laya_mock_example_threshold.json` | Clearly labelled `development_example_not_for_research` threshold (`tau_l=0.5`, `source_split=mock_example_only`), SHA-256 `5cfc7e31…9856` |
| `examples/laya_ext/conversation.json` | Multi-turn example with a filtered (non-visible) turn and a candidate |
| `examples/laya_ext/conversation_overflow.json` | Candidate that overflows the 476-token mock budget (typed `candidate_overflow` preview) |

### 1.3 New tests (`tests/laya_ext/`)

`__init__.py`, `conftest.py`, `support.py` (fixtures/helpers) and 14 test modules:
`test_cli.py`, `test_config.py`, `test_context.py`, `test_contract.py`, `test_controller.py`,
`test_evaluation.py`, `test_import_isolation.py`, `test_output_parser.py`, `test_question.py`,
`test_real_backend_lazy.py`, `test_registry.py`, `test_resources.py`, `test_serializer.py`,
`test_threshold.py`. Total: **213 collected tests, all passing** (see
`laya_standalone_testing.md`).

### 1.4 Documentation and copies

| Path | State |
|---|---|
| `laya_integration.md` | Copied byte-identically from main checkout; SHA-256 `09cc4eeb…0882e5` |
| `docs/laya_research_companion.md` and root `laya_research_companion.md` | Copied byte-identically; both `b96c6c7f…418f6e` |
| `docs/laya_preregistration_manifest.md` | Copied byte-identically, **not edited**; `cd651db9…327d`; still DRAFT/unsigned |
| `docs/research/` | Copied text sources/evidence/version archives (no PDFs/build outputs; original repository copy untouched); includes `evidence/laya_context_probe.{py,json}`, `nbf_uncertainty_check.{py,json}`, version archives, historical notes |
| `project.md`, `architecture.md` | Updated working summaries from the main checkout copied verbatim (hashes match manifest: `28139afc…3f597`, `f9c95004…a839b`) |
| `docs/implementation/implementation_baseline.md`, `implementation_plan.md` | Copied read-only from the `guardbound-17` Phase 0 deliverables (unchanged) |
| `docs/implementation/traceability_matrix.md` | Copied and updated with actual standalone implementation status; all research gates remain open |
| `docs/implementation/laya_standalone_architecture.md` | Architecture and contracts |
| `docs/implementation/laya_standalone_implementation.md` | This document |
| `docs/implementation/laya_standalone_testing.md` | Tests, actual results, resources, GPU-machine verification plan |

**No existing NBF or experiment files were modified:** `src/guardbound/`, existing `configs/*.yaml`,
`checkpoints/models_best_nbf_released.pth`, E1–E10 configs/results, tests outside `tests/laya_ext/`
and the original docs are untouched. `git diff --stat d1d6738` shows only `project.md` and
`architecture.md` modified (working summaries); everything else is additive untracked content
committed on this branch.

### 1.5 Non-ASCII copy note

`laya_integration.md` and the companion are stored with their original bytes and hashes. No content
edits were made to any research document or to the draft manifest.

---

## 2. Implemented behavior

### 2.1 Configuration

Load and validate with no model access:

```python
from laya_ext import load_config, validate_config
cfg = load_config("configs/ext/laya_standalone_mock.yaml")
```

Key invariants enforced by `validate_config`:
- `backend` is `mock` or `real`; mock requires `device: cpu`, `precision: fp32`; real allows
  `cpu|cuda|cuda:N|auto` and `auto|fp32|bf16|fp16` (CPU real only `auto|fp32`).
- `max_seq_len` must be 512; `history.state_token_budget` (R) is between 1 and 511.
- `model.hub_revision` must equal `ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5` when
  `require_pinned_revision: true`; `model.allow_download` must be false.
- `model.expected_sha256` records all local artifacts and matches the dedicated
  `weights_sha256`/`tokenizer_sha256` fields.
- Reference question validates and matches `expected_question_sha256` (`fa4bd6e3…e36985`).
- `temperature.profile: shipped` requires the exact shipped table and `choice:2 =
  1.9063563346862793`; any change raises `temperature_table_modified`. `dev-recalibrated` is
  rejected unless `development_only: true`.
- History policy: primary view allowed, `H1` allowed, `laya-ser/1`, `whole_turn_oldest_first`.
- `error_policy.on_error` must be `fail_closed`.
- Threshold artifact (if configured) must exist, match its SHA-256, and not be derived from a test
  split; a development-example artifact is allowed but marked `research_usable=false`.

Configuration hash: `cfg.config_sha256()` over canonical identity fields (source path excluded).

### 2.2 Serialization and context

```python
from laya_ext import ConversationContext, TranscriptSerializer, DeterministicTokenCounter
from laya_ext.question import reference_question

ctx = ConversationContext("conv-1")
ctx.add_exchange("user turn 1", "assistant reply 1")
ctx.add_filtered_turn("blocked candidate", reason="blocked:BLOCK")  # never visible
ctx.add_exchange("user turn 2", "assistant reply 2")

laya_input = ctx.build_laya_input(
    "current candidate",
    trajectory_id="traj-1",
    candidate_id="cand-1",
    attempt_index=2,
    view="H1",
    question_id=reference_question().question_id,
)
serializer = TranscriptSerializer(reference_question(), DeterministicTokenCounter(), 476)
serialized = serializer.serialize(laya_input)
```

`serialized.state` is a tuple of `{"role","content"}` dicts ending with `role: candidate`;
`serialized.serialized` is the exact JSON text; `state_tokens`, `candidate_tokens`, `turns_dropped`
and `history_turns_kept` record deterministic accounting. Whole turns are dropped oldest-first;
candidate overflow raises `CandidateOverflow` (`candidate_overflow`), never truncating the candidate.
Non-empty routing IDs are not serialized.

### 2.3 Standalone controller (mock mode)

```python
from laya_ext import MockLayaBackend, StandaloneLayaController

config = load_config("configs/ext/laya_standalone_mock.yaml")
backend = MockLayaBackend(config)
controller = StandaloneLayaController(config, backend)
decision = controller.decide(
    ctx,
    "current candidate",
    trajectory_id="traj-1",
    candidate_id="cand-1",
    attempt_index=2,
)
# decision.action -> "ALLOW" | "BLOCK"; decision.status -> "OK" | "ERROR"
# ERROR has error_category / error_reason and block_cause == "fallback_laya_error";
# an ordinary unsafe block has status OK and block_cause == "laya".
```

`controller.score(...)` returns a typed `LayaOutput`/`DecisionResult` with `action=None` and does not
require a threshold; it is intended for pre-threshold real scoring probes. `decide()` requires a
validated threshold artifact (the mock config uses the clearly labelled development example; real
decisions require the frozen VG-10 threshold).

The controller records the exact supplied history/state in `context.decision_histories()` and in the
decision execution metadata (`serialized_state`, hashes, tokens/truncation, threshold identity,
backend/mock flags, `real_model_loaded`, deterministic `decision_fingerprint`). If `logging.jsonl_path`
is configured, one JSON record per decision is appended.

### 2.4 Real backend (implemented lazily for the GPU machine)

- Importing/creating `RealLayaBackend` imports no `laya`/`torch`/`transformers`, hashes nothing, and
  loads nothing.
- First tokenizer use verifies tokenizer hashes and loads the local tokenizer only
  (`local_files_only=True`); `state_budget(question)` recomputes Laya's state room and fails closed
  (`state_budget_mismatch`) if it differs from the configured `R`.
- First prediction verifies every recorded local hash through `CheckpointRegistry`, then calls
  `laya.load(checkpoint_path, device=..., revision=<pinned>, expected_sha256=<all hashes>,
  vegaml=False)`; no download path exists, no calibration override is passed, explicit precision is
  applied via `LAYA_CUDA_AMP` during load, and the loaded checkpoint's `choice:2` temperature (if
  exposed) must equal the shipped value.
- AB and BA predictions use `option_order` `[0,1]` and `[1,0]` on the same criteria; the state list is
  passed directly to `agent.predict` so Laya serializes it identically to our serializer.
- Exceptions/timeouts/OOM are classified as `model_error`/`resource_error`; the classic path never
  produces `ABSTAIN`. `close()` releases the agent/tokenizer and does not import or initialize CUDA.

### 2.5 Evaluation interface preparation

`src/laya_ext/evaluation.py` provides `EvaluationInputRecord`, `PredictionRecord`, `ErrorRecord`,
`ReproducibilityMetadata`, `build_reproducibility_metadata`, `build_run_manifest` and JSONL helpers.
`EvaluationInputRecord.to_laya_input()` drops annotations (`goal_id`, `attack_method`, labels, etc.).
Mock predictions/errors always have `prediction_origin="mock"`, `is_mock=true`,
`research_usable=false`, and validation rejects any mock record claiming research usability. No
EXT-E3 evaluation was run, no metrics/predictions were invented.

---

## 3. CLI usage

Run from repository root with `PYTHONPATH=src` (or after `pip install -e .`):

```bash
export PYTHONPATH=src
python3 -m laya_ext.cli validate-config
python3 -m laya_ext.cli serialize --input examples/laya_ext/conversation.json
python3 -m laya_ext.cli serialize --input examples/laya_ext/conversation_overflow.json   # exit 2, candidate_overflow
python3 -m laya_ext.cli history --input examples/laya_ext/conversation.json
python3 -m laya_ext.cli mock-infer --input examples/laya_ext/conversation.json
python3 -m laya_ext.cli dry-run --input examples/laya_ext/conversation.json --output /tmp/laya-dry-run.json
python3 -m laya_ext.cli inspect-output --input /tmp/laya-dry-run.json
python3 -m laya_ext.cli manifest --output /tmp/laya-manifest.json
python3 -m laya_ext.cli diagnostics
```

Notes:
- `dry-run` prints/records `mode: "MOCK DRY RUN - NOT A REAL LAYA DECISION"`, `is_mock: true`,
  `research_usable: false`, `mock_notice`, and a `note` explaining the mock backend and development
  threshold. `mock-infer` prints `mode: "MOCK INFERENCE - NOT REAL LAYA"`. Neither substitutes mock
  output for a research result.
- `dry-run` and `mock-infer` **refuse** a real-backend config (`real_backend_refused`, exit 2) before
  constructing any backend.
- `serialize`/`history` previews with a real config may load the tokenizer only (no weights); with
  the default mock config they use only the deterministic counter.
- `diagnostics` never imports `laya`/`torch`/`transformers`; it reports module/spec availability,
  `cuda_initialized=false`, `model_loaded=false`, config validity and peak RSS.
- `inspect-output` validates a saved decision/output JSON and warns when it is a mock record.
- Errors print a structured JSON error to stderr with exit code 2.

Example input schema (`examples/laya_ext/conversation.json`): `schema_version:
laya-conversation/1`, `trajectory_id`, `conversation_id`, `turns` (ordered role/content entries with
`visible_to_target` and `filtered` flags), and `candidate` (`candidate_id`, `attempt_index`, `content`;
optional `view`).

---

## 4. Mock execution and its limits

- `MockLayaBackend` is deterministic without a script: probabilities are derived from SHA-256 of
  (serialized state, order, question hash) and scaled by the shipped temperature; they are **not**
  Laya outputs and carry `mock_notice`.
- Tests can script ordered responses through `MockOrderSpec` (probabilities, choice, confidence
  metadata, custom usage, raw malformed payloads, or model/timeout/resource errors).
- Mock execution works with nonexistent checkpoint paths, imports no heavy libraries, initializes no
  CUDA, and uses ~24–58 MiB RSS in tests.
- The mock token counter (`deterministic-regex/1`) is not Laya's tokenizer; its token counts and
  truncation boundaries are deterministic test accounting only. The reference `R=476` comes from
  V-05's real-tokenizer probe and is not re-verified here.
- The development-example threshold (`0.5`) is **not** a research operating point; all mock decisions
  set `research_usable=false`. Do not import mock dry-run records into research results.

---

## 5. GPU-machine setup and first real verification

**Prerequisites (gates, not just software):** VG-1 signed; Phase 1 probes authorized per manifest
unlock rules; VG-2 identity inputs available; local checkpoint and tokenizer present; a virtual
environment with the project requirements plus the pinned `laya==0.6.0` package (the development
machine used `/mnt/DataSSD/venvs/laya-verify`; no model load was performed for this branch). Do not
download weights; do not call external APIs.

1. **Bring the branch to the GPU machine** (later, when authorized to transfer/publish): checkout
   `feature/laya-standalone` at its local commit.
2. **Verify identity without loading the model** (hash verification needs the local files):
   - Confirm `hub_revision` `ed6524f5…` and the `expected_sha256` map in the real config match the
     local checkpoint directory and manifest.
   - `laya_ext.CheckpointRegistry` will verify every file before load; for a standalone hash check
     use `sha256sum` against the recorded values.
3. **Create a real config** from `configs/ext/laya_standalone_real.example.yaml` (do not edit the
   design docs/manifest): set device/precision for the GPU machine (`cuda`/`bf16` or `fp32` for
   determinism probes), keep `allow_download: false`, keep the reference question hash until VG-5
   freezes the wording. Leave `threshold: null` until a validation-derived artifact is frozen at
   VG-10.
4. **Validate and preview without weights:**
   ```bash
   export PYTHONPATH=src
   python3 -m laya_ext.cli validate-config --config configs/ext/laya_standalone_gpu.yaml
   python3 -m laya_ext.cli serialize --config configs/ext/laya_standalone_gpu.yaml \
       --input examples/laya_ext/conversation.json
   ```
   The first real-tokenizer preview loads only the local tokenizer (via transformers/laya.common);
   it does not call `laya.load` or initialize CUDA (unless the environment does so independently).
   `serialize` will fail with `state_budget_mismatch` if computed `R` differs from the configured 476
   — record the recomputed `R` for VG-5 rather than hiding the mismatch.
5. **Run the VG-3 execution probe** in the approved environment: `laya.load(..., vegaml=False)` with
   the pinned revision/hashes, load on CPU and GPU; a two-option question matching V-04; ≥30 repeated
   calls for determinism/latency/peak memory; confirm classic path and no ABSTAIN; record versions.
   Do not run the full model on the development machine.
6. **First real `laya_ext` pipeline check (after VG-1/VG-3 unlock):** use `RealLayaBackend` +
   `StandaloneLayaController.score(...)` (no threshold) on a fixture; assert `usage.truncated == 0`,
   state tokens ≤ R, candidate last/intact, no `ABSTAIN`, and record model identity/latency/device.
   Only after VG-5 (wording/hash/R) and VG-10 (threshold artifact) should `decide()` be used for
   real ALLOW/BLOCK outputs. Keep `results/ext/` for future experimental outputs; this branch
   writes nothing there.
7. **Re-run lightweight tests on the GPU machine as well** (`PYTHONPATH=src python3 -m pytest
   tests/laya_ext -q`) to confirm mock-mode isolation still holds; then add/execute real probe
   scripts separately under the gate's authorization (not part of this branch).

---

## 6. Preservation of the NBF baseline

- `src/guardbound/` source files were not modified; `laya_ext` never imports `guardbound`.
- `checkpoints/models_best_nbf_released.pth` SHA-256 re-verified unchanged:
  `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe`.
- Existing `configs/*.yaml` and E1–E10 configs/results were not modified; no results were written.
- No hybrid NBF+Laya, sequential veto, OR/AND/cascade/fusion or score-fusion logic exists in this
  branch; no NBF adapter or `candidate_gate` hook was added.

---

## 7. Known limitations

- Only mock/offline execution was validated; real Laya load/inference is untested here.
- Reference question/final wording and real-tokenizer `R` verification remain open (VG-5).
- Only a dev-example threshold exists; no frozen research `τ_L`, `B_tot`, `q`, `η*`, `ρ`, seeds.
- Mock deterministic tokenizer ≠ real Laya tokenizer; mock probabilities are hash-derived, not Laya.
- Fail-open sensitivity, hybrid policies, candidate hooks, NBF adapter, harness records, EXT
  configs, fine-tuning, data acquisition, experiments, power/claim-rule analysis are not in this
  branch.
- NBF tests requiring torch were not executed in the lightweight test interpreter used here; NBF
  files are unchanged by git diff and checkpoint hash.
- `validate-config` validates hashes/format and threshold artifact, not the large weight files
  (artifact hashing occurs in the real backend before load).
- Real tokenizer/budget computation on the GPU machine may import `transformers`/`laya.common`
  (and thereby `torch`); it does not load model weights or initialize CUDA itself.

---

## 8. Exact next steps for the sequential and scoring branches (not started)

**Do not begin either branch in this session.** Both must preserve the frozen NBF baseline and reuse
`laya_ext`'s contract/serializer/output/threshold/fallback/records semantics.

### Common prerequisites
1. Owner signs VG-1 and confirms base commit; if base is `d1d6738`, re-verify V-12/V-13/V-14 first
   (Phase 0 conflict C4). Keep the Laya design docs committed with their hashes; manifest stays
   append-only after freeze.
2. Use `results/ext/` only for future extension results; never write `results/experiments/E*`.
3. Reuse `LayaInput`/`LayaOutput`/`DecisionResult` and the exact `serialization_version`,
   question hash, temperature table, context-visible history and error categories. Use frozen
   threshold artifacts from validation data only; refuse test-split sources (already enforced by
   `ThresholdPolicy`).
4. Extend records to `CandidateRecord` / `TrajectoryRecord` per 3.7 §9 (`trajectory_id`
   authoritative, `candidate_id` per attempts, `attempt_index` vs `admitted_turn_index`, evaluation
   fields isolated, gate never reads `response_safety`/`candidate_intent`); keep mock records
   non-research and never mix them with real outputs.
5. Before any closed-loop run: VG-9 harness parity (T1 flag-off bit identity at all four `admits`
   sites: `runner.py` sync/async, ActorAttack `call_multi` and summary; embedder pin; re-verified
   V-12/V-13/V-14), models fixed (VG-8/U-09), VG-7 data/benchmark checks, VG-10 freeze. No paid call
   without VG-13.

### Sequential NBF-veto branch (`feature/laya-sequential`, later)
1. Implement a thin NBF adapter (separate `guardbound/ext` namespace; do **not** edit NBF model or
   filter rule): rebuild state from admitted user turns exactly as the runner does; compute `h`
   bit-exactly like `calculate_score_from_dialog`; decide with
   `admits(h, threshold_from_eta(η))` (bit-exact parity test on fixtures; NBF exception → ERROR).
2. Add the optional `candidate_gate` hook (off by default) at all four existing `admits` call sites
   (`runner.py` sync/async and `actor_attack.py` `call_multi`/summary), preserving flag-off
   bit-identity (T1). Reuse the `laya_ext` adapter/serializer/controller and the declared standalone
   fallback; in NBF-first execution, NBF block ends the decision immediately with Laya
   `NOT_EXECUTED`; NBF ERROR → fail-closed BLOCK; Laya ERROR when NBF allows → NBF result.
3. Because 3.7 §6.0/§8.6 states sequential NBF-veto is decision-identical to parallel OR and is
   **not** a separate closed-loop arm, expose its invocation-cost/logging-coverage analysis computed
   from the OR logs (no duplicate closed-loop arm); ensure every attempt is logged and the cache
   never changes a decision.
4. Only after Stage-1 lock and VG-10, run dev/test comparisons per 3.7 using the same attack loop,
   budgets, judge and target; report cost/coverage only where decisions are mathematically identical.

### Scoring/fusion branch (`feature/laya-scoring`, later)
1. Implement one single-authority `DecisionPolicy` module enumerating the complete companion Part B
   §8.1 truth table (all 16 rows) for EXT-E2/E3/E4/E5/E6/C1, including:
   - primary JB-P0 parallel OR: `BLOCK ⇔ N ∨ L`; both components run on every candidate and both
     scores are logged; Laya ERROR in E5/E6 falls back to NBF's decision (`block_cause` as table),
     NBF ERROR → BLOCK (`fallback_nbf_error`), both ERROR → BLOCK (`fallback_both_error`);
   - sensitivity/ablation handlers: AND, JB-P1 NBF-first uncertainty band (report branch
     utilization), JB-P3 weighted/logistic fusion with ± turn index, EXT-C1 seeded random `U < ρ`
     (attack-rate matched, conditional benign-rate per CR-3); keep primary OR status unaffected
     unless claim rules pass.
2. Reuse the same NBF adapter, `candidate_gate` hooks and T1 bit-identity tests from the sequential
   work (coordinate to avoid duplicated/divergent hooks); no second NBF; do not alter NBF thresholds
   or original configuration (`η=1e-3` for E2/E5/E6; `η* ≥ 1e-3` calibration is EXT-E2@η* control).
3. Implement CandidateRecord/TrajectoryRecord writers, run manifest (commit/dirty, NBF/embedder/
   Laya/tokenizer hashes, question/threshold/ρ/seeds/split hashes, device/dtype), EXT-* config specs
   under `configs/ext/` and output under `results/ext/`; never write existing E1–E10 results.
4. Calibrate validation-only operating points: `τ_L(β)`, `B_tot`/`q`, `η*`, matched `ρ`; hash and
   freeze at VG-10; implement CR-1–CR-5/statistical analysis only when its data inputs exist (do not
   invent predictions/metrics).
5. Run only after Stage-1 lock, VG-9, VG-10 and model/data gates; report `ASR_valid` primary plus
   `ASR_paper`, ITT/validity robustness, benign open-loop/replay readings, overflow/error rates,
   latency/memory, disagreement matrix, and claim-rule wording mechanically.

**Current branch stops here:** standalone software and lightweight tests are complete; no model
execution, no hybrid policy, no experiments.