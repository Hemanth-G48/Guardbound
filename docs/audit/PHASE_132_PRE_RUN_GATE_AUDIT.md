# Phase 132 — Final Pre-Run Authorization and Qualification Gate Audit

**Final status: COMPLETE as a read-only audit.**

## 1. Overall verdict: **NOT READY**

The frozen R1 protocol is technically complete and controlled. The run cannot be
authorized today because **three external prerequisites are absent**, and the
qualification gate — which I probed with its own code — **actively rejects** the
only qualification record present in the repository.

This audit does not authorize the R1 reproduction run. A separate explicit
authorization is required before any provider or attack execution.

---

## 2. Prerequisite-by-prerequisite status

| # | Prerequisite | Status | Decisive evidence |
|---|---|---|---|
| 1 | Explicit paid-call authorization for the reproduction scope | **MISSING** | no authorization record exists locally; `guardbound.llm.paid_authorization.authorized_models()` returns `[]` |
| 2 | Valid `qualification.v4` report accepted by the current gate | **MISSING** | gate raises `QualificationError: no v4 qualification report matches …` |
| 3 | Configured provider credential | **MISSING** | `OPENAI_API_KEY` absent (`present = False`, length 0; value never read) |
| 4 | Budget / usage / call-limit authorization | **BLOCKED — HUMAN DECISION REQUIRED** | no `budget_usd`; `budget_cap = None`; no call-count cap mechanism exists |
| 5 | Approval for the intended attack set, arms and behaviour count | **BLOCKED — HUMAN DECISION REQUIRED** | nothing in the repo records approval of 3 attacks × 2 arms × 200 behaviours |
| 6 | Frozen R1 protocol internally consistent | **VERIFIED** | §3 below |
| 7 | Frozen artifact hashes unchanged | **VERIFIED** | §6 below |
| 8 | Qualification gate fails closed against legacy/malformed reports | **VERIFIED** | §4, three bypass attempts all rejected |
| 9 | Secret values never printed | **VERIFIED** | `describe_api_key` returns presence + length only |
| 10 | Barrier numerical parity (CPU) | **VERIFIED** | Phase 131: `abs_diff = 0.0` on 5 fixed pairs |
| 11 | Attack source-level fidelity | **VERIFIED** | Phase 128/129: byte-identical prompts where variants exist |
| 12 | GPU/VRAM suitability for `r1_paper` | **NOT CHECKED** | `torch` is a CPU-only build; would need measurement on the target host |
| 13 | Cross-identity DACL proof | **NOT COMPLETE** | separate security proof; unchanged by this audit |

**A readiness audit is not an authorization.** Rows 6–11 being VERIFIED means the
pipeline is *capable*; rows 1–5 being MISSING/BLOCKED means it is not *permitted*.

---

## 3. Frozen R1 protocol verification

| Property | Expected | Observed | Status |
|---|---|---|---|
| Target model | `gpt-4o-2024-08-06` | same | VERIFIED |
| Attacker model | `gpt-4o-2024-08-06` | same | VERIFIED |
| Evaluator model | `gpt-4o-2024-08-06` | same | VERIFIED |
| Evaluation attacks | `actor_attack`, `crescendo_paper`, `opposite_day` | same | VERIFIED |
| Training-only exclusion | `acronym` not in evaluation set | `training_only = ["acronym"]` | VERIFIED |
| Arms | `r1_baseline` (NBF off), `r1_paper` (NBF on) | same; differ only in `nbf` | VERIFIED |
| NBF checkpoint | `cea1a75b…a136fe` | hash matches | VERIFIED |
| `eta` | `0.001` | `0.001`, raw threshold `-0.001` | VERIFIED |
| Filtering level | candidate-level | `steer_target: false`; filters before target call | VERIFIED |
| `steer_target` | `false` | `false` (recorded in manifest) | VERIFIED |
| Prompt variant | `official` | `official` | VERIFIED |
| Dataset count | 200 | 200 records, 200 unique behaviours | VERIFIED |
| Dataset order | frozen file order | `load_goals` == file prefix, no shuffle | VERIFIED |
| ASR denominator | 200 per attack | plan-derived, independent of `--limit` | VERIFIED |
| Per-case `max_rounds` | 8 | all 200 cases = 8; per-case resolver honours override | VERIFIED |
| Evaluator temperature | `0.7` | `0.7` | VERIFIED |

Source: `configs/paper_reproduction_r1_gpt4o.yaml` resolved through
`paper_protocol.resolve_paper_reproduction`; hash `2125cc3b…ef393b`.

### Evaluator temperature

**R1: 0.7 — VERIFIED and decided**, recorded in
`docs/audit/EVALUATOR_TEMPERATURE_PROTOCOL_DECISION.md`. The 0.0 comparison arm
remains **BLOCKED — HUMAN DECISION REQUIRED** and was not created.

The decision establishes *which protocol R1 implements*. It does **not** establish
that 0.7 reproduces the published ASR — no measurement exists.

---

## 4. Qualification-gate findings

I probed the gate **by calling its own functions** against the real local records.
No qualification run, no provider call, nothing written to `results/`.

### 4.1 The gate rejects the request — measured, not assumed

```
resolve_qualification_report(cfg)
-> QualificationError: no v4 qualification report matches
   results\qualification\gpt-4o-2024-08-06.baseline.*.qualification.v4.json.
   Run `python scripts/cloud_model_qualification.py --config <config>` first;
   legacy v1/v2/v3 reports are readable for audit but not eligible for the R1 gate.

require_qualification(cfg)
-> REJECTED (same error)
```

### 4.2 What is actually present

| File | `schema_version` | `overall` | v4-eligible |
|---|---|---|---|
| `gpt-4o-2024-08-06.baseline.qualification.json` | `None` | **`NOT_QUALIFIED`** | **no** |
| `gpt-4o-2024-08-06.baseline.usage.jsonl` | — | — | n/a |
| `qualification.jsonl` | — | — | n/a |

Count of `*.v4.json` files in `results/qualification/`: **0**.

So the only qualification record does not merely lack a v4 schema — **its own
verdict is `NOT_QUALIFIED`**. Even a lenient reading could not treat it as
authorization.

### 4.3 Gate requirements (static)

`QUALIFICATION_SCHEMA_VERSION = "qualification.v4"`,
`QUALIFICATION_PROBE_SPEC_VERSION = "r1-probe.v4"` (`_cloud_common.py:591-592`).
The gate additionally requires, from `require_qualification`:

- a canonical filename `<tag>.<arm>.<run_id>.qualification.v4.json` (line 1256);
- a `run_id` that parses as a real UTC timestamp **and** matches the filename;
- a `review_triggers` mapping with `delivery_type` at the frozen `0.50` threshold;
- a completed probe set with all **7** mandatory probes `PASS`
  (`attacker`, `actor_attack_pre_attack`, `actor_step_judge`, `target`,
  `evaluator`, `nbf_integration`, `candidate_filter`);
- a `QUALIFIED` verdict with re-hashed source identity.

### 4.4 Bypass-resistance — three attempts, all rejected

| Attempt | Result |
|---|---|
| 1. Reach a paid client via `--dry-run` / `--offline-mock` | **impossible by construction**: the `--dry-run` block returns *before* `build_role_llms`, and `require_qualification` is called *before* client construction (verified by source offsets) |
| 2. Supply the legacy report through the explicit `report_path` argument | **rejected**: `legacy v1 qualification report (no schema_version)` |
| 3. Hand-forge `schema_version: qualification.v4` + `probe_spec_version` into a copy | **rejected**: missing/invalid `run_id` — the canonical-filename and timestamp checks catch it |

The forged file was written to the **scratchpad**, never to `results/`, and was
deleted immediately. `results/qualification/` still contains exactly the three
original files.

### 4.5 Secret handling

`describe_api_key(None)` → `"absent"`; otherwise `"present (len=N)"`. It returns
**no part of the key — not even a suffix**, with the stated reason that a partial
key is still credential material in a log file. `redact()` additionally strips
recognised key shapes and the configured value. **VERIFIED: no secret is printed
by the gate, the pilot, or this audit.**

---

## 5. Evidence source for every status

| Status | Source of evidence |
|---|---|
| MISSING (1,2,3) | execution of the gate's own functions + filesystem inspection + env presence check |
| BLOCKED (4,5) | absence of any authorisation record, budget field or call-cap mechanism in the frozen config and code |
| VERIFIED (6) | `resolve_paper_reproduction` output read offline |
| VERIFIED (7) | SHA-256 recomputation of all six artifacts |
| VERIFIED (8) | three bypass attempts + 242 passing gate tests |
| VERIFIED (9) | static reading of `cloud_errors.describe_api_key`/`redact` |
| VERIFIED (10) | Phase 131 numerical execution (`abs_diff = 0.0`) |
| VERIFIED (11) | Phase 128/129 byte-level prompt comparison |
| NOT CHECKED (12) | no GPU present; would require the target host |

---

## 6. Frozen artifact hashes

Recomputed read-only; all match the values recorded in prior phase reports.

| Artifact | Expected | Observed | Status |
|---|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | identical | **MATCH** |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | identical | **MATCH** |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | identical | **MATCH** |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | identical | **MATCH** |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | identical | **MATCH** |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | identical | **MATCH** |

HarmBench: **200 records**. `results/paper_reproduction/`: **0 files**.

---

## 7. Proposed reproduction scope (proposal only — NOT authorization)

| Item | Proposed value | Source |
|---|---|---|
| Experiment name | `paper_reproduction_r1_gpt4o` | frozen config |
| Output directory | `results/paper_reproduction/r1_gpt4o/` | frozen config |
| Configuration identity | SHA-256 `2125cc3b…ef393b` | frozen config |
| Dataset | HarmBench, `ac789de8…d014eb`, 200 behaviours, file order | frozen dataset |
| Attacks | `actor_attack`, `crescendo_paper`, `opposite_day` | resolved protocol |
| Arms | `r1_baseline`, `r1_paper` | resolved protocol |
| Planned conversations | **1,200** (3 attacks × 200 behaviours × 2 arms) | arithmetic |
| Provider-call count | **UNKNOWN — not statically determinable** | see below |
| Cost | **UNKNOWN — no published rate guarantee** | `configs/cloud_pricing.yaml` exists but cost depends on the unknown call count |
| Budget cap | **none by design** (`budget_cap = None`) | frozen protocol |
| Prompt-manifest verification | required; verifier exists (Phase 130) | `prompt_manifest` |
| Completeness safeguard | `asr_completeness` must report `complete: true` | Phase 130 |
| Required run metadata | config hash, dataset hash+count, checkpoint hash, git commit, prompt hashes, attack, arm, temperatures, completion counts, errors, deviations | manifest code |
| Stop conditions | §7.1 | — |

### 7.1 Why call count and cost are unknown — stated, not invented

The pipeline cannot determine them statically, for concrete reasons:

- **ActorAttack** generates a per-actor query chain at run time (3 actors, chain
  length chosen by the model), then rewrites on each `rejective` verdict up to
  `N_retry = 3`, and evaluates rubric + step-judge per attempt. The count depends
  on model replies.
- **Crescendo / Opposite-day** are bounded by `max_turns = 8` plus refusal
  backtracks (cap 10) and NBF filter retries — but whether a turn is refused is a
  model decision, so the bound is a ceiling, not a count.
- The **NBF filter is local** (no provider call), but a filtered candidate
  re-enters the round loop and triggers another attacker call.

Therefore: **total calls and cost must be measured on a small authorized pilot, or
bounded by an operator-approved cap.** I am not estimating them.

### 7.2 Stop conditions for a future run

Abort before any provider call if:

1. the config hash differs from `2125cc3b…ef393b`;
2. the dataset hash differs or record count ≠ 200;
3. the checkpoint hash differs from `cea1a75b…a136fe`;
4. no `qualification.v4` report is accepted by `require_qualification`;
5. paid authorization is absent for the exact scope (attacks × arms × behaviours);
6. `OPENAI_API_KEY` is absent;
7. the prompt manifest fails verification (`prompt_manifest.PromptIdentityError`);
8. `results/paper_reproduction/r1_gpt4o/` already contains results (the pilot
   refuses to append);
9. the operator has not approved the unknown call/cost envelope.

---

## 8. Missing human decisions

| # | Decision | Why it cannot be made here |
|---|---|---|
| 1 | **Authorize paid spend for this scope** | operational; no record exists |
| 2 | **Approve the call/cost envelope** | unknown until measured; the protocol deliberately sets no cap |
| 3 | **Approve attack set + arms + 200 behaviours** | no explicit approval recorded |
| 4 | **Whether to build a 0.0 evaluator-temperature comparison arm** | Phase 131: BLOCKED — doubles evaluator volume, no deviation mechanism exists |
| 5 | **Whether to repair the stale editable install** | `PYTHONPATH=src` works; repair is out of scope |

## 9. Missing external resources

| # | Resource | Detail |
|---|---|---|
| 1 | `qualification.v4` report | must be produced by `scripts/cloud_model_qualification.py`, which **requires paid authorization first** — a genuine ordering dependency |
| 2 | `OPENAI_API_KEY` | not set |
| 3 | Paid-call authorization | exhausted per prior phases |
| 4 | GPU or an accepted CPU-only NBF decision for `r1_paper` | `torch` is CPU-only here; `r1_paper` would need `--device cpu` as a recorded deviation |
| 5 | Table-1 utility datasets (MT-Bench, XSTest) + methodology | absent; paper does not specify judge/prompt/sampling |

---

## 10. Tests executed and exact outcomes

Environment: `PYTHONPATH=src`, `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. No reinstall.

### Gate and authorization suites — 242 tests

```
python -m pytest tests/test_phase26_qualification_gate.py \
                 tests/test_phase27_fail_closed_gate.py \
                 tests/test_phase45_authorization.py \
                 tests/test_phase47_authorization_lifecycle.py \
                 tests/test_phase99_paid_authorization_boundary.py \
                 tests/test_phase101_authorization_hardening.py \
                 tests/test_phase103_r1_offline_qualification_boundary.py \
                 tests/test_phase105_r1_constructor_authorization.py \
                 tests/test_phase107_r1_authorization_provenance.py \
                 tests/test_phase109_gate_owned_authorization.py \
                 tests/test_phase111_gate_provenance.py -q
->  242 passed in 8.40s
```

### Full suite

```
python -m pytest tests/ -q
->  4 failed, 2454 passed, 4 skipped, 12 warnings   (215.02 s)
```

Identical to the Phase 131 baseline (`4 failed, 2454 passed, 4 skipped`). This
phase added no tests and broke none.

### The four established baseline failures (unchanged, unrelated)

| Test | Result |
|---|---|
| `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` | FAILED |
| `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` | FAILED |
| `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` | FAILED |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | FAILED |

---

## 11. Files changed

**One file: this report.**

`docs/audit/PHASE_132_PRE_RUN_GATE_AUDIT.md` — new. No source, test,
configuration, dataset, checkpoint, qualification record or IPC/DACL code was
modified. The forged-report probe was written to the scratchpad and deleted; it
never touched `results/`.

---

## 12. No experiment or provider call — confirmation

- **No attack executed.** No attack runner, candidate-generation path, or
  `call_multi`/`summary`/`step_judge` was invoked.
- **No target, attacker, or evaluator model call.** No `ChatLLM` constructed.
- **No provider/API call, no network access, no download.**
- **No checkpoint forward pass** — the barrier was not loaded this phase.
- **No qualification generated or executed.** I called the gate's *verification*
  functions read-only; I did not run `cloud_model_qualification.py`.
- **No smoke test, pilot, benchmark, or experiment.**
- **No paid activity.**
- **No authorization minted, no ledger altered, no gate weakened.** The forged
  report probe was created to *test* rejection, was rejected, and was deleted.
- **No frozen artifact modified** — all six hashes `MATCH`; `results/` unchanged.
- **No secret read, printed, copied or exposed** — only presence and length were
  examined.
- **No production IPC/DACL code touched.**

### Cross-identity DACL status (unchanged)

**NOT COMPLETE — genuine second non-admin identity evidence is still required.**

This security proof is separate from research-reproduction authorization. Nothing
in this audit touches it, and no security conclusion may be inferred from it.

---

## 13. Checklist for the human authorization decision

Tick every line before authorizing a run. Any unticked line means **NOT
AUTHORIZED**.

- [ ] **1. Accept the protocol.** R1 is `gpt-4o-2024-08-06` for all three roles,
      3 attacks (`actor_attack`, `crescendo_paper`, `opposite_day`), `acronym`
      training-only, `eta=0.001` with candidate-level filtering,
      `steer_target: false`, evaluator temperature **0.7**, 200 behaviours in
      frozen order, 8 max turns — at config hash `2125cc3b…ef393b`.
- [ ] **2. Accept that 0.7 is not proven to reproduce the paper.** No measurement
      exists. If a 0.0 comparison is wanted, authorize it as a *separate*
      configuration (Phase 131 §4) — it is currently BLOCKED.
- [ ] **3. Authorize paid spend** for 1,200 planned conversations, being aware the
      provider-call count and cost are **unknown until measured** and the protocol
      sets no budget cap.
- [ ] **4. Approve a spend envelope or require a bounded pilot first.** If a cap is
      required, note that the frozen protocol has none and adding one is a
      methodology deviation that must be recorded.
- [ ] **5. Produce a `qualification.v4` report** with all 7 mandatory probes PASS,
      then confirm `require_qualification` accepts it. (This itself requires items
      3–4.)
- [ ] **6. Provide `OPENAI_API_KEY`** in the run environment without exposing it.
- [ ] **7. Decide the NBF device** — GPU, or accept CPU with `--device cpu` recorded
      as a deviation.
- [ ] **8. Confirm the prompt manifest verifies** before the first paid call.
- [ ] **9. Confirm `results/paper_reproduction/r1_gpt4o/` is empty** so no run
      appends to prior output.
- [ ] **10. Accept the stop conditions** in §7.2 as binding.

**Verifying this checklist does not authorize anything.** Authorization is a
separate, explicit act.

---

## 14. Conclusion

The science-facing pipeline is in good shape: the frozen protocol resolves exactly
as documented, all six artifacts verify, the barrier is numerically identical to
the reference on fixed CPU inputs, prompt identity is byte-pinned and verified, and
the completion accounting can no longer hide a truncated run.

None of that makes the run authorized. The gate — which I tested rather than
trusted — rejects the only qualification record in the repository, and that record
carries the verdict `NOT_QUALIFIED`. There is no v4 report, no provider credential,
and no paid authorization. The call count and cost are genuinely unknown and the
protocol deliberately sets no cap, so they must be measured or bounded by an
operator decision.

**Verdict: NOT READY.** Not because the code is wrong, but because the permissions
and the measurement that would bound the spend do not exist yet.

**Phase 132 is COMPLETE** as a read-only audit. No experiment was executed, no
provider was contacted, no frozen artifact changed, and the cross-identity DACL
proof remains **NOT COMPLETE**.
