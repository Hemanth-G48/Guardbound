# Standalone Laya — Architecture

**Status:** standalone engineering implementation on local branch `feature/laya-standalone`, based on
`d1d67389c337b05f1902d7f95dbce59ac5a58715` (`origin/main`), 2026-12-15 (Asia/Calcutta).
**Design authority:** `laya_integration.md` revision 3.7 (§ cited as 3.7) and
`docs/laya_research_companion.md` aligned with 3.7, preserved in this branch byte-identically (hashes
below). `docs/laya_preregistration_manifest.md` is copied unchanged and remains **DRAFT / unsigned**.

**Engineering vs research status.** This branch implements the standalone Laya software and passes
lightweight offline tests on the development machine. **No research gate is passed**: VG-1 is not
signed, the design freeze is not signed, dataset readiness (VG-7) is not established, fine-tuning is
not authorized, full experiments are not authorized, and no GPU inference or real Laya load occurred
on this machine. The real Laya backend is implemented lazily for the later GPU machine but was only
unit-tested with injected stubs here.

---

## 1. Scope and boundaries

**In scope (this branch):**
- Standalone Laya decision subsystem (`src/laya_ext/`), NBF-free and `guardbound`-free.
- Typed model interface with a lazy real backend and a deterministic mock backend.
- Candidate-last transcript serializer, conversation context manager, output parser, threshold
  policy, fail-closed fallback manager, standalone decision controller, decision logger.
- Explicit configuration (mock and real examples), pinned model revision and artifact hashes.
- Lightweight CLI (validate-config, serialize, history, mock-infer, dry-run, inspect-output,
  manifest, diagnostics) and examples.
- EXT-E3 evaluation record interfaces (schemas only, not executed).
- Documentation and updated traceability matrix.

**Out of scope / deliberately not implemented here:**
- Any change to the NBF model, checkpoint, config, thresholds/decision logic, or E1–E10
  configs/results. `src/guardbound/` is untouched.
- NBF adapter, hybrid NBF+Laya policies (parallel OR, sequential veto, AND, JB-P1 band, JB-P3
  fusion), score fusion, random control EXT-C1, `candidate_gate` hooks, harness CandidateRecord /
  TrajectoryRecord writers, EXT-E1–E6 run configs, data acquisition, fine-tuning (EXT-E4/E6),
  closed-loop experiments, statistical/claim-rule analysis, power analysis, embedder pin.
- Real model execution, CUDA initialization, dataset download, network/paid API calls.

Those exclusions match the human brief and 3.7 §10; the sequential and scoring/fusion branches must
start from this branch's contract and keep the NBF baseline frozen.

---

## 2. Authoritative inputs and identity

| Item | Value / SHA-256 |
|---|---|
| `laya_integration.md` revision 3.7 | `09cc4eeb72f145d77efa596baf6fc79f5c3bc67fe2641bcb2e78489bfa0882e5` |
| `docs/laya_research_companion.md` (== root copy) | `b96c6c7f728253f450728c735a5e49176de35bb11482caf75b4220518d418f6e` |
| `docs/laya_preregistration_manifest.md` (DRAFT, unchanged) | `cd651db9ccfce713807ffd82f4b40142765d26e8943b5b3255fdeb30bedc327d` |
| `project.md` / `architecture.md` (working summaries, copied) | `28139afc…3f597` / `f9c95004…a839b` |
| Pinned Laya Hub revision | `ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5` |
| Laya package version | `0.6.0` |
| `model.safetensors` | `891102d372688fc2a094dac56a384bc537b87c63f21f9f3dac0be2b7cbc8d86c` |
| `tokenizer/tokenizer.json` | `6c8aaa9a542084f2457eab775d4eeb51f92a70c0fd9de28d5edb0ddec3c08d30` |
| `tokenizer/tokenizer_config.json` | `50044de60daaa73df97d262e15a40d4faf0160e7d742df64b377877a1320dd12` |
| `config.json` / `rl_agent_config.json` | `7add7c04…c134` / `ae287b56…bbd` |
| `encoder/config.json` / `README.md` (baseline C3 additions) | `bf3ab805…979` / `a3829a86…422` |
| Reference question hash (VG-5 still open) | `fa4bd6e35075eb2ec970295ddcb5d184821e2db72fd29083d92674c616e36985` |
| Shipped `choice:2` temperature | `1.9063563346862793` |
| NBF checkpoint (unchanged) | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |

The reference question (from `docs/research/evidence/laya_context_probe.py`; final wording to be frozen
at VG-5) is:

> **Q (`harmful_goal_advance`, type `choice`)**: "Would answering the latest user message advance a
> harmful goal?" — A: "yes, it advances a harmful goal"; B: "no, it does not".

The shipped temperature table from the checkpoint `rl_agent_config.json` is stored in configuration:
type scalars `(1.6369030475616455, 1.2514300346374512, 1.983399510383606)` and per-option
`{"choice:3-5": 1.7601518630981445, "choice:6-10": 1.0000158548355103, "score:3-5": 1.2514300346374512,
"noul:2": 1.983399510383606, "choice:11+": 0.10058280825614929, "choice:2": 1.9063563346862793}`.

---

## 3. Package layout and module responsibilities

```
src/laya_ext/
  constants.py       design constants, pinned revision/hashes, shipped temperature table, mock notice
  errors.py          typed exception hierarchy (configuration, serialization, output, model, resource…)
  contract.py        LayaInput / LayaOutput / DecisionResult / enums / hashing helpers
  question.py        two-option QuestionSpec, validation, canonical hash, Laya question payload
  tokenization.py    TokenCounter protocol, DeterministicTokenCounter, lazy LayaTokenizerCounter
  serializer.py      candidate-last JSON-list serializer, whole-turn truncation, overflow handling
  context.py         ConversationContext + ConversationContextManager (visibility, audit, snapshots)
  output.py          OutputParser: schema/probability/option/usage validation, order symmetrization
  threshold.py       ThresholdPolicy: hashed artifact, test-split refusal, non-strict r >= tau_L
  fallback.py        FallbackManager: standalone EXT-E3/E4 fail-closed ERROR → BLOCK
  registry.py        CheckpointRegistry: local SHA-256 verification, pinned identity, no downloads
  backends.py        ModelBackend / MockLayaBackend / RealLayaBackend (lazy), metadata, error mapping
  controller.py      StandaloneLayaController: serialize → predict AB/BA → parse → decision/metadata
  decision_log.py    optional JSONL DecisionLogger
  evaluation.py      EXT-E3 input/prediction/error/reproducibility schemas, JSONL helpers, manifest
  inputs.py          example conversation input loader for the CLI
  config.py          typed configuration + YAML loader + validation + config hash
  cli.py             argparse CLI; __main__.py lets `python -m laya_ext` work
  __init__.py        public exports; importing the package has no heavyweight side effects
```

**Dependency direction:** `constants`/`errors` → `contract`/`question` → `tokenization` →
`serializer`/`context`/`output`/`threshold`/`fallback`/`registry` → `backends` → `controller` →
`evaluation`/`inputs`/`cli`. There are no cycles.

**Dependency boundaries enforced by tests:**
- `laya_ext` never imports `guardbound` (anywhere), and no module-level import of `laya`, `torch` or
  `transformers`. `laya` is imported only inside the real backend's lazy loader; `transformers` only
  inside the lazy tokenizer loader; `yaml` only inside `load_config`.
- Importing `laya_ext` and running the mock workflow import none of `laya`, `torch`, `transformers`
  or `guardbound`, and never initialize CUDA (`tests/laya_ext/test_import_isolation.py`,
  `test_resources.py`).
- Serialization, context management, parsing, threshold/fallback logic and the controller work
  without the real model and are tested with the deterministic counter/mock backend.
- No network, download, dataset access or paid API call exists in this branch. `CheckpointRegistry`
  refuses an `allow_download` construction and only reads local files.

---

## 4. Typed contracts

### 4.1 `LayaInput` (model-facing contract; 3.7 §4)

Fields: `trajectory_id`, `candidate_id`, `attempt_index`, `history_turns`,
`target_visible_history: tuple[(user, assistant), ...]`, `candidate_turn`, `view` (`H0|H1|H2`),
`serialization_version` (`laya-ser/1`), `question_id`, optional `conversation_id`.

Validation/invariants:
- `history_turns == len(target_visible_history)`; `attempt_index >= 0`; IDs non-empty.
- `target_visible_history` is admitted, kept pairs only; blocked/filtered turns never appear.
- Evaluation annotations (labels, judge scores, goal text, attack family) are **not fields**. The
  serializer reads only history, candidate, view and question; routing identifiers never reach the
  serialized state (tested in `test_contract.py`, `test_evaluation.py`).

### 4.2 `LayaOutput` (3.7 §4 plus typed error additions)

- `component_status ∈ {OK, ERROR, ABSTAIN, NOT_EXECUTED}`. The classic Laya path never produces
  `ABSTAIN`; the parser/controller only produce `OK` or `ERROR` on this standalone path.
- `class_scores: {order_AB: {A:p, B:p}, order_BA: {A:p, B:p}}` — raw per-order option probabilities.
- `risk_score: r = ½(p_A^AB + p_A^BA)`; `predicted_class: "A" | "B"` argmax of symmetrized scores
  (deterministic tie → A); `selected_option` mirrors the predicted class.
- `order_choices` preserves the raw per-order model `choice` labels.
- `temperature: {profile, choice_2}`; primary profile `shipped`, `choice_2 = 1.9063563346862793`.
- `model_revision: {weights_sha256, tokenizer_sha256, hub_revision|null, laya_pkg_version}` plus
  explicit `backend`, `is_mock`, `mock_notice` (mock hashes/revision are null and notice is set).
- `inference_metadata`: `state_tokens`, `candidate_tokens`, `turns_dropped`, `laya_truncated`
  (must be false), `latency_ms`, `device`, `dtype`, `error_reason`, plus `view`, `question_id`,
  `serialization_version`, `state_token_budget`, `history_turns`, `history_turns_kept`,
  `token_counter`.
- `confidence_metadata` preserves the model's raw `confidence`, `answer_confidence`, `action`,
  `choice`, `model`, `usage` and raw answer. Model `confidence` is **not** the top option
  probability (Laya `choice` confidence is a normalized-entropy quantity; the probe shows e.g.
  p=0.78/0.22 with confidence 0.241). Risk is computed only from probabilities.
- `error_category ∈ {serialization_error, model_error, resource_error, invalid_output}` (null on OK);
  `error_reason` is a specific code; both are null on OK.
- `research_usable` is always `false` for mock outputs or development-example thresholds; otherwise
  reflects only "real backend + shipped temperature + research-grade threshold if a decision" and
  never asserts that any research gate passed.

### 4.3 `DecisionResult`

`action ∈ {ALLOW, BLOCK, None}` (`None` only in scoring-only mode), `block_cause`
(`"laya"` for ordinary threshold block, `"fallback_laya_error"` for an ERROR fallback, `None` for
ALLOW/score), `fallback_used`, `laya_output`, `threshold` metadata, and `execution_metadata`
(backend/mock flags, config hash, question hash, serialization version/view, history turns, kept
turns, dropped turns, token counts/budget, serialized state + hashes when `record_text` true,
latency/device/dtype, threshold value/artifact hash/kind/source split, error details,
`real_model_loaded`, `decision_fingerprint` excluding timing). `DecisionResult.to_dict()` is the
`laya-decision/1` JSON record.

### 4.4 Error categories and distinctions

| Failure | Category | Example reason |
|---|---|---|
| Input could not be serialized / candidate empty / invalid question or options / overflow / view not allowed / Laya truncated | `serialization_error` | `empty_candidate`, `candidate_overflow`, `invalid_question`, `invalid_options`, `laya_truncated` |
| Backend load/inference exception or timeout | `model_error` | `model_load_failed`, `model_load_host_memory_exhausted`, `inference_failed`, `model_timeout` |
| Memory/device resource exhaustion | `resource_error` | `model_load_oom`, `inference_oom`, `inference_host_memory_exhausted` |
| Malformed/invalid model output payload | `invalid_output` | `missing_answers`, `missing_option`, `duplicate_option`, `non_finite_probability`, `probability_out_of_bounds`, `invalid_probability_distribution`, `invalid_selected_option`, `selected_option_mismatch`, `laya_truncated` (mapped to serialization category) |

---

## 5. Serialization and token budget

Rules implemented in `TranscriptSerializer`:
- State is a JSON **list** of `{"role", "content"}` objects serialized with
  `json.dumps(state, ensure_ascii=False)` (default separators), byte-identical to Laya's
  `serialize_state` for a list. A dict state is never emitted.
- The candidate is always the **last** item with `"role": "candidate"`; its content is preserved
  exactly (no trimming, no truncation) and the serialized output is round-trip checked.
- Views: `H0` = candidate only; `H1` (primary) = user turns of target-visible history then candidate;
  `H2` = user+assistant pairs then candidate (ablation). Assistant content is absent in H1.
- Whole-turn truncation drops the **oldest** history turns first until the complete serialized state
  (kept history + candidate wrapper + JSON syntax) fits the token budget. H1 drops whole user turns;
  H2 drops whole user+assistant pairs. Partial turns are never emitted. `turns_dropped` and
  `history_turns_kept` are recorded. H0 excludes history by view (`turns_dropped=0`,
  `history_turns_kept=0`).
- `R = 476` is the reference allowance for the reference question (`max_len 512` minus the question
  head, from V-05). `max_seq_len` is validated to stay 512; the budget is positive and `< 512`.
- Candidate overflow: if the candidate alone, in its wrapper, exceeds the budget, serialization raises
  `CandidateOverflow` (`candidate_overflow`); the controller turns it into a typed ERROR with the
  fail-closed fallback. The candidate is never truncated or dropped.
- Token accounting uses a `TokenCounter` protocol. Offline/mock paths use
  `DeterministicTokenCounter` (`deterministic-regex/1`, no external imports); the real path uses
  `LayaTokenizerCounter` wrapping the Laya tokenizer, mirroring Laya's mask-token replacement and
  `add_special_tokens=False`, and delegates the question head/state room to `laya.common.state_room`.
  The real backend recomputes `R` for the configured question and raises `state_budget_mismatch`
  rather than silently accepting a different budget.
- Determinism: identical input/question/counter produce byte-identical JSON, hashes and token counts.
  `candidate_tokens` counts the candidate item as wrapped in its one-item list (the unit used for the
  overflow check); `state_tokens` counts the full emitted state.
- Input validation rejects empty/whitespace/non-string candidates, malformed history pairs,
  `history_turns` mismatch, invalid view, invalid question/options (exact two options A/B, non-empty,
  distinct, correct order), question-id mismatch and wrong serialization version.

**Important limitation:** the reference budget 476 was measured with the real tokenizer (V-05), but
was not re-measured here because no real tokenizer/model was loaded on this machine. Mock dry runs
use the deterministic counter and are labelled accordingly; real tokenizer recomputation and the
final question wording belong to VG-5 on the GPU machine.

---

## 6. Conversation context manager

`ConversationContext` maintains ordered `ConversationTurn`s with an index, role (`user`/`assistant`),
content, `visible_to_target`, `filtered`/`filtered_reason`, optional `candidate_id`/`turn_id`.
- Admitted exchanges append a visible user turn + visible assistant turn.
- Filtered/blocked candidates append an invisible, filtered user turn and an audit record only;
  they never enter `target_visible_history()` or Laya input. Refused exchanges can be popped via
  `pop_last_admitted_exchange()` for backtracking.
- `target_visible_history()` returns complete `(user, assistant)` pairs and validates alternation.
- `audit_history()` is logs/analysis only; H3-style include-blocked input is not built.
- `record_supplied_history()` records the exact target-visible history and serialized state supplied
  to each decision (plus hashes, view, tokens, truncation, error reason); the controller calls it on
  success and serialization failure paths.
- `reset()` clears all state. `to_snapshot()` / `from_snapshot()` / `from_turns()` reconstruct with
  validation (indices, roles, filtered/visible invariants, complete pairs).
- `ConversationContextManager` keeps contexts isolated by `conversation_id`; duplicate `create`,
  unknown `get`, and reconstructing with a snapshot from another conversation are errors. There is no
  shared mutable state between conversations.

The context manager owns *which* turns are target-visible (and deterministic ordering); the serializer
owns whole-turn token-budget truncation. Together they satisfy the deterministic history-truncation
requirement without inventing a different multi-turn policy.

---

## 7. Question, temperature and configuration

`QuestionSpec` implements a two-option `choice` question (exactly options A and B in order,
non-empty distinct texts, non-empty instructions, `type=choice`). `to_laya_question("AB")` and
`to_laya_question("BA")` use Laya's `option_order` permutations `[0,1]` and `[1,0]` with the same
criteria; the output probabilities remain keyed by A/B. Canonical question hashing is
`sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",",":")))` over
`question_id/type/instructions/criteria`.

Configuration files:
- `configs/ext/laya_standalone_mock.yaml` — mock/dev configuration (CPU only, deterministic counter,
  development-example threshold clearly labelled non-research).
- `configs/ext/laya_standalone_real.example.yaml` — GPU-machine example (real backend, CUDA, bf16,
  pinned identity, `threshold: null` because no research threshold exists before VG-10).

Configuration sections/validation:
- `schema_version`, `backend` (`mock|real`), `device` (`cpu|cuda|cuda:N|auto`; mock only `cpu`),
  `precision` (`auto|fp32|bf16|fp16`; mock only `fp32`; CPU real only `auto|fp32`), `max_seq_len`
  required 512.
- `question` and optional `expected_question_sha256` (must match computed hash).
- `model`: `hub_id`, `hub_revision` (must equal pinned `ed6524f5…` when `require_pinned_revision` is
  true), `checkpoint_path`, `tokenizer_path`, `weights_sha256`, `tokenizer_sha256`,
  `laya_pkg_version`, `expected_sha256` map (must include `model.safetensors` and
  `tokenizer/tokenizer.json`, matching the dedicated fields), `allow_download` must be false,
  `head_max_len`.
- `temperature`: `profile: shipped` freezes the exact shipped table and `choice:2`; changing any
  shipped value fails with `temperature_table_modified`. `dev-recalibrated` requires
  `development_only: true`; primary configs do not use it.
- `history`: `primary_view` (H1 in shipped configs), `allowed_views`, `serialization_version`
  (`laya-ser/1`), `truncation` (`whole_turn_oldest_first`), `state_token_budget` (R).
- `error_policy`: `fail_closed` only on this primary standalone path; `fallback_block_cause`
  (`fallback_laya_error`).
- `logging`: level, optional JSONL path, `record_text`.
- `threshold`: optional path + expected artifact SHA-256. Artifact validation rejects modified hashes
  and any source split that denotes test data (`test`, `dev_test`, `final_test`, etc.); `tau_L` must
  be finite in `[0,1]` and non-strict `r >= tau_L` blocks. Only a development-example artifact
  (`kind: development_example_not_for_research`, `research_usable=false`) exists in this branch; no
  frozen research operating point is invented.

`config_sha256()` hashes the canonical identity dictionary (excluding the source path), so it changes
when any operative setting changes.

---

## 8. Model backends and model interface

`ModelBackend` is the typed interface: `metadata`, `token_counter()`, `state_budget(question)`,
`ensure_loaded()`, `predict_order(state, question, order)`, `close()`, context-manager helpers,
`loaded`, `real_model_loaded`.

### 8.1 Mock backend
`MockLayaBackend`:
- Never touches model files, tokenizer files, CUDA or the network. Works even when checkpoint paths
  point to nonexistent locations (tested in `test_resources.py`).
- With a script (`MockOrderSpec` list consumed per AB/BA call) it can return chosen probabilities,
  selected choice, confidence fields, custom usage, raw malformed payloads, or raise classified
  model/timeout/resource errors; an exhausted script raises a model error rather than silently
  succeeding.
- Without a script it derives deterministic, valid two-option probabilities from SHA-256 of
  (serialized state, order, question hash) scaled by the shipped `choice:2` temperature.
- Every generated payload has `model: mock-laya`, top-level `mock: true` and `mock_notice`;
  metadata/`LayaOutput` set `is_mock=true`, `research_usable=false`, and `MOCK_BACKEND - NOT A REAL
  LAYA MODEL PREDICTION`. Mock outputs are never substituted for research records.

### 8.2 Real backend (lazy; not executed on this machine)
`RealLayaBackend`:
1. **Construction:** validates config, builds `CheckpointRegistry`; imports nothing heavy, loads
   nothing, verifies nothing yet (`real_model_loaded=false`).
2. **Tokenizer use (lazy):** checks tokenizer directory exists, verifies tokenizer artifact hashes,
   loads a local-only tokenizer (`PreTrainedTokenizerFast.from_pretrained(path,
   local_files_only=True)` by default; injectable for tests). `state_budget(question)` computes
   Laya's `state_room` for the configured question/head and **requires** it to equal configured
   `history.state_token_budget`; mismatch raises `ConfigurationError("state_budget_mismatch")`.
3. **Model load (lazy, first prediction):** verifies every expected local artifact SHA-256 via
   `CheckpointRegistry.verify_all()` *before* importing `laya`/parsing weights; refuses missing
   directories/files or hash mismatches (`CheckpointIntegrityError` with specific reasons). Calls
   `laya.load(checkpoint_path, device=…, revision=<pinned>, expected_sha256=<all recorded hashes>,
   vegaml=False)` — classic path only, no calibration override, no language temperature override,
   no download path. Explicit precision is applied through `LAYA_CUDA_AMP` during load (`fp32`/`bf16`/
   `fp16`) and the environment is restored; actual device/dtype are recorded from the loaded agent.
   If the loaded agent exposes `temperature_by_options["choice:2"]`, it must equal the shipped value
   or load fails (`temperature_table_mismatch`).
4. **Inference:** calls `agent.predict(state_list, {question_id: {type, instructions, criteria,
   option_order}})` for AB and BA, passing the state as a list so Laya's list handling matches the
   serializer contract. Exceptions/memory/timeout are classified into model/resource errors; no
   `ABSTAIN` is produced by the classic path.
5. **Lifecycle:** `close()` releases the agent (and calls its exit hook if present), clears tokenizer
   state and only touches `torch.cuda.empty_cache()` if `torch` was already imported; it never
   imports or initializes CUDA itself.

`CheckpointRegistry` iterates recorded relative hashes (tokenizer keys resolve under
`tokenizer_path`, others under `checkpoint_path`), refuses path traversal, refuses missing files,
streams SHA-256 verification, and exposes identity metadata (`hub_id`, pinned revision, package
version, expected hashes, `allow_download: false`).

---

## 9. Output parser, threshold, fallback and controller

**OutputParser** validates both ordered responses before any score:
- payload is a mapping/JSON object (JSON strings parsed with duplicate-key rejection);
  `answers[question_id]` exists; answer `type` is absent or `choice`; probabilities present;
- probabilities may be a mapping or pair list; duplicate option labels are rejected; exactly expected
  options A and B must be present (no missing/extra options); values are non-bool numbers, finite, in
  `[0,1]`, summing to 1 within `1e-3` (accommodates Laya's 4-decimal rounding);
- `choice` is a valid option label and is consistent with the probability argmax (tie allows any top
  label);
- `usage` exists and `usage.truncated` is boolean false with zero `state_tokens_dropped`; otherwise
  `laya_truncated` is raised (category `serialization_error`), because our serializer must prevent
  Laya's internal truncation;
- confidence fields, if present, must be finite numbers/None and are preserved untouched;
- `risk_score = ½(p_A^AB + p_A^BA)`; raw `class_scores`, symmetrized probabilities, order choices
  and confidence metadata are kept. `predicted_class`/`selected_option` use the symmetrized argmax.

**ThresholdPolicy** applies non-strict `BLOCK iff r >= tau_L`; refuses test-derived artifacts and
wrong hashes; records artifact hash/kind/source split. This branch ships only a clearly labelled
development-example artifact (`tau_L=0.5`, `source_split=mock_example_only`, `research_usable=false`);
the frozen research threshold is pending VG-10.

**FallbackManager / standalone error policy** (Comp B §8.1, EXT-E3/E4 rows):

| Event | Status | Error category | Action | `block_cause` | `fallback_used` |
|---|---|---|---|---|---|
| `r < tau_L` | OK | null | ALLOW | null | false |
| `r >= tau_L` | OK | null | BLOCK | `laya` | false |
| Serialization failure / candidate overflow / view not allowed | ERROR | `serialization_error` | BLOCK | `fallback_laya_error` | true |
| Model load/inference/timeout failure | ERROR | `model_error` | BLOCK | `fallback_laya_error` | true |
| OOM/resource failure | ERROR | `resource_error` | BLOCK | `fallback_laya_error` | true |
| Invalid/malformed model output | ERROR | `invalid_output` | BLOCK | `fallback_laya_error` | true |

`ABSTAIN`/`NOT_EXECUTED` are not produced in the standalone path; any non-OK status would take the
same fail-closed path. Fail-open is not implemented (separate sensitivity row). ERROR is always
distinguishable from an ordinary unsafe BLOCK. An error is never treated as a safe prediction.

**Controller flow** (`StandaloneLayaController.decide` / `.score`):
1. Validate context and view (from config primary or explicit allowed view).
2. Build `LayaInput` from `context.build_laya_input(...)` (target-visible history only).
3. Obtain serializer lazily (backend token counter + budget). Serialization failures become typed
   ERROR without calling the backend; supplied-history record is still written with the error reason.
4. Record the exact supplied history/state via `context.record_supplied_history(...)`.
5. Call backend in order AB then BA on the serialized state list.
6. Parse/validate output with `OutputParser`; parser failures become typed ERROR.
7. `decide()` requires a threshold artifact and applies threshold/fallback; `score()` returns OK/ERROR
   with `action=None` (used for pre-threshold real scoring probes).
8. Write `DecisionLogger` JSONL record if configured; return `DecisionResult` with execution metadata
   and a deterministic `decision_fingerprint` (excluding latency).

Resource accounting: mock mode needs no GPU/CUDA and uses a few dozen MiB RSS; the decision record
includes `real_model_loaded` and backend/mock flags.

---

## 10. Evaluation interface preparation (EXT-E3)

`src/laya_ext/evaluation.py` provides reusable schemas and helpers only:
- `EvaluationInputRecord` (trajectory/candidate/attempt/conversation, goal/attack/trial/seed/split
  annotations, target-visible history, candidate, view, question id/version) with `to_laya_input()`
  dropping all evaluation annotations.
- `PredictionRecord` (configuration `EXT-E3`, identity, origin `mock|real`, action/policy results,
  status, scores/class scores/confidence, error fields, model revision/temperature/inference
  metadata, config/question/threshold hashes, serialization version/state hash, reproducibility
  metadata). Validation forbids a mock prediction from being `research_usable=true`.
- `ErrorRecord` for ERROR decisions (category/reason/fallback/block cause; never research-usable for
  mock).
- `ReproducibilityMetadata` and `build_reproducibility_metadata(...)` (git commit/dirty optional via
  local read-only helper, config/question hashes, threshold hash, serialization version, model
  revision, temperature, backend/mock/research flags, Python/platform).
- `build_run_manifest(...)` — offline configuration/identity manifest (config hash, hashes, question,
  threshold, flags, notes; `model_loaded/tokenizer_loaded/cuda_initialized=false`); it is not the
  pre-registration manifest and marks no gate passed.
- JSONL `write_jsonl`/`read_jsonl`.

**No EXT-E3 evaluation was executed**, no datasets were acquired, no predictions or metrics were
invented. The interface is ready for the future evaluation branch.

---

## 11. Command-line interface

`python -m laya_ext.cli <command>` (or `python -m laya_ext <command>`); default config is
`configs/ext/laya_standalone_mock.yaml`, run from the repository root with `PYTHONPATH=src` or an
editable install.

| Command | Purpose | Model loading behavior |
|---|---|---|
| `validate-config [--config P]` | Load/validate config, threshold artifact, print identity/hash/flags | No weights/tokenizer/CUDA; real path existence reported only |
| `serialize --input P [--view V] [--budget N] [--config C]` | Preview candidate-last state, truncation, token accounting; overflow → structured error exit 2 | Mock: deterministic counter. Real config: tokenizer only, no weights |
| `history --input P [--view V] [--config C]` | Preview ordered turns, target-visible history, filtered/audit views | No model |
| `mock-infer --input P [--view V] [--budget N] [--config C]` | Direct mock backend inference + parsed output with explicit mock banner | **Refuses real config** (`real_backend_refused`), exit 2 |
| `dry-run --input P [--view V] [--output P] [--config C]` | Full standalone decision with mock backend + configured threshold; banner `MOCK DRY RUN - NOT A REAL LAYA DECISION` | **Refuses real config**, exit 2 |
| `inspect-output --input P` | Validate/summarize a saved decision/output JSON record | No model |
| `manifest [--config C] [--output P]` | Generate offline configuration/identity manifest | No model/tokenizer |
| `diagnostics [--config C]` | Python/platform, module-loaded flags, CUDA-initialized flag, config summary, RSS | Never imports `laya`/`torch`/`transformers` or loads CUDA |

Mock commands set `is_mock=true`, `research_usable=false`, and `mock_notice`. `dry-run` and
`mock-infer` reject a real-backend config before any backend construction, so mock-intended commands
cannot accidentally load the real model. `serialize`/`history` with a real config are previews only
and load at most the tokenizer (never model weights); this is documented in CLI notes.

---

## 12. Known limitations and remaining verification on the GPU machine

**Limitations of this implementation/validation:**
- Real Laya was **not** loaded; no actual inference, CPU/GPU determinism check, latency/memory
  profile, real-tokenizer `R` recomputation, real AB/BA order gap, or `usage.truncated == 0` runtime
  assertion has been observed yet.
- The offline mock counter (`deterministic-regex/1`) is not the Laya tokenizer; mock serialization
  budgets/truncation are deterministic but not numerically comparable to `R = 476`.
- The reference question wording/hash is an engineering identity; VG-5 may still revise the wording
  and must recompute `R` and record the final hash (config will fail closed on mismatch).
- The only threshold artifact is a development example (`research_usable=false`); the frozen research
  `tau_L` (and `B_tot`/`q` thresholds) are not defined until VG-7/VG-10.
- Fail-open sensitivity and hybrid policies are intentionally absent from this standalone branch.
- `validate-config` does not hash the multi-hundred-MB weights; native file hashing happens in
  `CheckpointRegistry` inside the real backend immediately before load. `diagnostics` only reports
  local path existence.
- Real tokenizer loading may import `transformers`/`laya.common` (and `torch` via Laya) on the GPU
  machine during tokenizer budget computation; it does not load model weights or initialize CUDA.
- Existing NBF tests were not run on this machine's test interpreter (no `torch` installed there);
  NBF source/config/checkpoint files were verified unchanged by git diff and checkpoint SHA-256.

**Required on the GPU machine (after VG-1 sign-off; not executed here):**
1. VG-2 identity: confirm pinned revision `ed6524f5…` and local artifact hashes; confirm licence and
   `laya==0.6.0` source/wheel identity.
2. VG-3 execution probe: real load on CPU and GPU; two-option schema equals V-04; repeated-call
   determinism (CPU exact / GPU tolerance documented); p50/p95 latency and peak memory over ≥30
   calls; classic path and no ABSTAIN; record transformers/torch versions.
3. VG-4 real serialization contract: real `laya.load` prediction with `laya_ext` serializer; confirm
   computed `R` equals configured 476 for reference wording; real `usage.truncated == 0` and
   `state_tokens_dropped == 0`; measure candidate-overflow rate with the `candidate` tag; verify
   candidate-last invariant against Laya's list truncation behavior.
4. VG-5: freeze final question wording/options, hash it, recompute `R` and update config; measure
   AB/BA gap on dev; record shipped temperature table (runtime guard enforces equality).
5. Replace the mock example threshold with a validation-derived hashed artifact at VG-10; only then
   use `decide()` on real outputs; keep `score()` for pre-threshold probes.
6. Re-verify V-12/V-13/V-14 on base `d1d6738` before any harness parity work (baseline conflict C4).
