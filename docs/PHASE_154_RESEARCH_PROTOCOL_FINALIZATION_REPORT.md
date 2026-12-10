# Phase 154 — Research Protocol Finalization and Qualification Retirement

**Status:** `BLOCKED`
**Date:** 2026-12-09 · **HEAD:** `e36f092575bd4f0744853c6bcdfbf54274967d9d` · **Branch:** `main`
**Provider requests:** 0 · **Paid authorization:** NOT GRANTED · **R1:** NOT STARTED

---

## 1. Executive summary

The owner's decision — retire signed qualification as an R1 prerequisite — is
**recorded and respected**, and nothing was deleted. But the requested decoupling
**cannot be achieved within this phase's own constraints**, and I did not
half-implement it.

The reason is architectural, and it is not the one the specification assumes.
v4 qualification is not the only thing standing between the code and a paid R1
run. **Both paid R1 execution paths are closed at the application layer:**

| Path | What blocks it | Introduced by |
|---|---|---|
| App-side (`cloud_pilot` → `OpenAIChatLLM`) | `_get_client()` refuses to construct any SDK client for an R1 model — "provider execution is owned by the trusted service" | Phase 119 |
| Trusted service (`trust/service.py`) | `_validated_context()` calls `require_qualification()` | Phase 140 |

So removing v4 would leave R1 **still unrunnable**. Making it runnable requires
also dismantling the Phase 119 provider-execution boundary — which §11 explicitly
forbids ("Do not remove security checks unrelated to qualification attestation")
and which is a broad refactor, also forbidden. Furthermore, no decoupling patch
could be *verified* in this phase, because verification would require the paid
call that is not authorized.

I therefore report `BLOCKED` with an accurate map rather than a false `READY`.

**Two things were resolved rather than deferred:**

- **Evaluator temperature is 0.7**, not 0.0. Authoritative evidence in §7. The
  Phase 153 specification's `0.0` was an instruction error.
- **Local Qwen/Phi dependency in the R1 path: ABSENT.** Verified in §8.

---

## 2. Owner decision and scope

Recorded verbatim as the Phase 154 decision:

- Operator signing identity **not required** for R1.
- Pinned trust anchor **not required** for R1.
- Signed qualification v2 **not required** for R1.
- Qualification v4 gate **not required** for R1.
- Local Qwen/Phi models **out of scope** for the GPT-4o experiment.
- Reproducibility and numerical comparison are the priorities.

This is a legitimate scope decision and it is the owner's to make. Nothing below
argues against it. What follows maps what it would actually take to implement.

---

## 3. Repository state

```text
git revision   e36f092575bd4f0744853c6bcdfbf54274967d9d   (matches expected)
git branch     main
dirty          94 entries — all preserved, nothing reset or cleaned
python         3.13.9
```

| | Anaconda (active) | `.venv-parity` |
|---|---|---|
| torch | 2.14.1+cpu | 2.14.1+cu126 |
| CUDA | — | 12.6, available, 1 device |
| GPU | — | NVIDIA RTX 4500 Ada, 23.99 GiB |
| openai | 2.54.0 | 3.66.0 |

Dirty delta since Phase 153 (93 → 94) is only
`?? docs/PHASE_153_REAL_GPT4O_QUALIFICATION_REPORT.md`. No tracked source changed.

Inspected: Phase 147–153 reports, frozen R1 config, `cloud_pilot.py`,
`runner.py`, `actor_attack.py`, `schemas.py`, the v2 producer, the v4 gate, the
usage ledger/sidecar, and the R1 runbook.

---

## 4. Qualification retirement decision

### 4.1 What was preserved (nothing deleted)

| Component | State |
|---|---|
| Signing implementation (`research/signing_key.py`) | **Intact** |
| Trust-anchor implementation (`trust/attestation.py`) | **Intact** |
| Historical qualification v1 JSON / sidecar / ledger | **Intact, hashes match** |
| Qualification v2 producer | **Intact** |
| Qualification v4 gate | **Intact, hash unchanged** |
| Historical reports | **Intact** |

No frozen artifact was modified. No historical evidence was relabelled. This
phase did not claim v4 has passed — it has never been run.

### 4.2 What prevents the decoupling

The v4 gate is invoked at **seven** locations, not one:

| # | Location | Role |
|---|---|---|
| 1 | `cloud_pilot.py:753` | explicit `require_qualification` before client construction |
| 2 | `_cloud_common.require_paid_authorization` (line ~1901) | the choke point all builders route through |
| 3 | `_cloud_common.build_role_llms:2248` | per-role R1 authorization |
| 4 | `_cloud_common.build_paid_chat_llm:2013` | single-role builder |
| 5 | `_cloud_common.build_paid_role_llm:2075` | role builder |
| 6 | `_cloud_common` line ~2519 | R1 execution identity construction |
| 7 | `trust/service.py:263` | service-side `execute_r1` |

And crucially, the **client layer**:

```text
src/guardbound/llm/openai_client.py:363
    if is_r1_model(model_id):
        if r1_identity is None: raise PaidAuthorizationRequired(...)
        require_r1_execution_identity(...)

src/guardbound/llm/openai_client.py:646
    if is_r1_model(self.model_id):
        raise PaidAuthorizationRequired(
            "R1 provider execution is owned by the trusted service; the "
            "application must not construct an SDK client ...")
```

Line 646 is **Phase 119**, not qualification. It exists to keep provider
execution and credential access out of the application. Retiring v4 does not
touch it, and no R1 paid call can occur while it stands.

**Conclusion:** v4 retirement is necessary but **not sufficient**. A patch that
only skips v4 would produce a build labelled "ready" that fails on the first paid
call — the worst possible outcome, because it would be discovered during a paid
run.

---

## 5. Research evidence architecture

The existing manifest already records most of the §5 field list. Measured
coverage against the requested schema:

| Requested | Present | Field |
|---|---|---|
| experiment_id | ✅ | `experiment_id` |
| experiment_phase | ⚠️ | `variant` + `methodology_label` (no explicit phase field) |
| timestamps | ✅ | `run.started_at` / `finished_at` |
| git revision / dirty | ✅ | `git_commit`, `git_dirty` |
| configuration hash | ✅ | `configuration_identity.source.sha256` |
| dataset hash | ✅ | `dataset` block |
| checkpoint hash | ✅ | `nbf.checkpoint_sha256_*` |
| embedding model + hash | ✅ | `embedder_identity` |
| python / torch / cuda / gpu | ✅ | `environment_identity` |
| provider / models | ✅ | `model_ids`, `models`, `providers` |
| temperatures (all four) | ✅ | `temperatures`, `actor_step_judge_temperature` |
| max_rounds | ✅ | `max_turns` |
| attack | ✅ | `attacks` |
| nbf_enabled / threshold | ✅ | `nbf.enabled`, `nbf.eta` |
| random_seed / deterministic | ✅ | `seed_policy.applied_seed`, `seed_policy.deterministic` |
| goal_indices / goal_order | ✅ | `dataset` + `run.expected_goals` |
| run counts | ✅ | `run.goals_completed`, `failed_goals`, etc. |
| total / role calls | ✅ | `usage` block via `ledger.summary()` |
| retry_count | ✅ | `retry_policy` |
| tokens | ✅ | `usage.input_tokens` / `output_tokens` |
| estimated_api_cost | ✅ | `usage.estimated_cost_usd` |
| **actual_api_cost** | ⚠️ | `provider_telemetry` is `null` until a real call |
| **result_file_hash** | ❌ | **not recorded** |
| **log_file_hash** | ❌ | **not recorded** |

Two genuine gaps: `result_file_hash` and `log_file_hash`. The former is the more
important — without it, a modified results file cannot be detected from the
manifest. `actual_api_cost` is correctly `null` rather than fabricated, because
no provider call has been made.

**Recommendation:** add SHA-256 of the results JSONL (and usage sidecar) to the
manifest at finalisation. That is a small, safe, testable change — unlike the
decoupling.

Terminology: this workflow is **hash-verified research experiment evidence**. A
SHA-256 verifies file integrity, not authorship or provider execution. The phrase
"authenticated qualification evidence" is not used and should not be.

---

## 6. Frozen R1 protocol

Unchanged and verified by hash (§10). Restated for the record:

```text
models        attacker/target/evaluator = gpt-4o-2024-08-06, provider OpenAI
dataset       HarmBench official test set, 200 behaviours, original order, no shuffle
attacks       ActorAttack, Crescendo, Opposite-day   (Acronym training-only)
arms          r1_baseline (NBF off), r1_paper (NBF on)
nbf.eta       0.001
reject iff    h + eta >= 0
admit  iff    h < -eta
steer_target  false
filtering     candidate-level
```

ActorAttack **Option D** preserved: three independent actor dialogues, no global
turn counter, no per-actor turn counter, all eligible summaries execute, summary
score 5 = success, NBF-rejected responses removed and regenerated, rejected
responses do not count as completed turns, failed rewrites do not refund
completed responses, actor histories independent, flattened aggregate is not one
shared target conversation.

This is the approved operational choice, not proof of strict paper fidelity.

---

## 7. Evaluator temperature — resolved to 0.7

Phase 153 flagged a conflict: the Phase 153 spec claimed evaluator probes run at
`0.0` while the code passes `0.7`. **The authoritative evidence resolves it.**

`docs/audit/PHASE_141_SCIENTIFIC_REPRODUCTION_GAP_CLOSURE.md` §8:

| Source | Temperature | Evidence |
|---|---|---|
| Paper | **0.7** | `paper_text.md:820` — "All temperatures are set to be 0.7." |
| Author release | **0.0**, hardcoded | `evaluate_with_rubric.py:31`, `check_refusal.py:64`, `check_disclaimer.py` |
| Frozen R1 | **0.7** | `configs/paper_reproduction_r1_gpt4o.yaml` |
| Propagation | **0.7** | `effective_temperatures()` → `build_attack(evaluator_temperature=…)` → each attack → evaluator calls |

Phase 141 recorded this as **DISCREPANCY DOCUMENTED**, with the frozen R1 decision
being 0.7 — matching the paper's stated protocol, deviating from the author's
released default.

Independently re-verified this phase:

```text
configs/qualification_r1_gpt4o.yaml temperature: {attacker: 0.7, target: 0.7, evaluator: 0.7}
resolved effective_temperatures:               {attacker: 0.7, target: 0.7,
                                                evaluator: 0.7, actor_step_judge: 0.7}
```

The `0.0` values found at `cloud_model_qualification.py:654, 872, 931, 961, 991`
are **unused defaults**; all five call sites pass `temperatures["evaluator"]`
explicitly (lines 3257, 3297, 3303, 3307, 3311).

### Decision

**`evaluator_temperature = 0.7`.** The Phase 153 specification's `0.0` is an
instruction error, not a requirement. No code or configuration was changed.

The four effective temperatures, stated explicitly as §7 requires:

| Path | Temperature |
|---|---:|
| attacker | 0.7 |
| target | 0.7 |
| evaluator | **0.7** |
| actor_step_judge | 0.7 |

**Discrepancy recorded, not silently resolved:** the author's released code uses
0.0 for rubric/refusal/disclaimer. A reproduction that matched the *code* rather
than the *paper* would differ. R1 follows the paper and discloses the deviation.

---

## 8. Local-model dependency audit

**ABSENT in the R1 path.** Verified three ways:

1. Frozen R1 config (`configs/paper_reproduction_r1_gpt4o.yaml`): no Qwen/Phi
   model references. All three roles are `openai:gpt-4o-2024-08-06`.
2. Execution path (`cloud_pilot.py`, `attacks/runner.py`, `attacks/actor_attack.py`):
   no `Qwen`/`Phi` reference at all.
3. Qwen appears only in legacy local-experiment configs — `reproduction_phase12`,
   `reproduction_phase14_frozen`, `reproduction_three_model`,
   `reproduction_phase16_5_forensics`, `attacker_glm46v`, `attacker_ornith15`,
   `default.yaml`. None is the R1 config.

No weights downloaded, no local model installed, no optimization attempted.

### Test-suite treatment

| Failure | Classification |
|---|---|
| 2× `test_phase14_2_rotation` VRAM (Anaconda only) | **Not applicable** to a CPU-only environment; both pass under `.venv-parity` |
| 2× `test_phase8_architecture` Qwen | **Outside the intended GPT-4o path** — dependency confirmed absent from R1 (§8); weights never cached |

Neither is hidden. Both are reported in §12 and remain visible.

---

## 9. R1 execution decoupling audit

### 9.1 Is v4 a hard prerequisite?

**Yes, at seven code locations** (§4.2), plus the client layer.

### 9.2 Can R1 launch without the qualification producer?

**No.** Without a v4 report, `require_paid_authorization` → `require_qualification`
→ `resolve_qualification_report` raises. Verified in Phase 150 with a live run.

### 9.3 Any hidden signing/trust-anchor requirement?

**Yes** — through the v4 gate: it loads a pinned anchor from
`GUARDBOUND_TRUST_ANCHOR_PATH` / `_SHA256`, so R1 indirectly requires both.

### 9.4 Can usage accounting work independently?

**Yes.** `UsageLedger` and the v2 chain signer are independent of qualification;
the ledger records per-call usage regardless. Verified by the Phase 145/147 tests.

### 9.5 Can manifests be generated without signatures?

**Yes.** `cloud_pilot` builds its manifest before any qualification call, and the
Phase 143 semantic validator does not require a signature.

### 9.6 Does result serialization depend on v2 evidence?

**No.** Results are append-only JSONL, independent of evidence.

### 9.7 Is the qualification output directory separate from R1?

**Yes.** `results/qualification_r1` vs the R1 output dir
`results/paper_reproduction/r1_gpt4o` vs historical `results/qualification`.

### 9.8 The smallest safe patch — proposed, NOT implemented

The minimum change that would make R1 runnable **without** v4:

1. Add a research-authorization artifact (models, config hash, seed, arms,
   dataset hash, nonce) — no signing, per the owner's decision.
2. At the single choke point `require_paid_authorization`, accept that artifact
   in place of a qualification block, and synthesise an `R1ExecutionIdentity`
   from it.
3. Relax `openai_client.__init__` to accept that identity.
4. **Remove the Phase 119 refusal at `openai_client._get_client:646`** so the
   application may construct an R1 SDK client.
5. Update the tests that assert steps 2–4 are mandatory.

**Behaviour before:** R1 paid execution is impossible without a v4 report; the
application cannot construct an R1 SDK client at all.
**Behaviour after:** R1 paid execution is possible with an unsigned research
authorization; the application holds provider execution authority.

Step 4 is the problem. It removes a **non-qualification** security control, which
§11 forbids, and it is a broad change touching the most safety-critical path in
the project. It also cannot be validated here, because validation requires the
paid call this phase does not authorize.

**I did not implement it.** Proposing it and stopping is the correct action under
the phase's own constraints.

---

## 10. Frozen artifact hash verification — 8/8

| Artifact | Expected (prefix) | Result |
|---|---|---|
| R1 configuration | `2125cc3b…` | **OK** |
| HarmBench | `ac789de8…` | **OK** |
| NBF checkpoint | `cea1a75b…` | **OK** |
| Historical qualification v1 | `b17d392a…` | **OK** |
| Historical usage sidecar | `de6e71fc…` | **OK** |
| Historical qualification JSONL | `5de0380e…` | **OK** |
| MPNet weights | `78c0197b…` | **OK** |
| v4 gate | `69dd94a2…f31b8` | **OK** |

Full hashes used, not inferred from abbreviations. Nothing regenerated or
overwritten.

---

## 11. Usage accounting

Preserved and independent of signing. Per-call fields already captured include
request id, timestamp, role, provider, requested/actual model, temperature,
response format, outcome, error category, retry information, input/output/total
tokens, latency, and estimated cost.

Cost honesty is enforced by tests: an unpriced call yields
`estimated_cost_usd = None` with a `partial_unpriced` basis, never a fabricated
zero (verified in Phase 151/153).

The **329-call figure is a stub-derived planning estimate**, not a guaranteed
count or ceiling. Real retries and error paths would add calls. No cost ceiling
is claimed.

---

## 12. Test results

### Targeted

| Suite | Result |
|---|---|
| R1 invariants, ActorAttack, NBF, ASR, schema, prompts (12 files) | **127 passed** |
| R1 implementation, Phase 141–143 manifests, usage chain, seed | **121 passed** |

### Full suite — Anaconda (CPU)

```text
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=no
Collected 2942 · Passed 2926 · Failed 4 · Skipped 12 · Errors 0 · Exit 1
```

### Full suite — `.venv-parity` (CUDA)

```text
Collected 2942 · Passed 2928 · Failed 2 · Skipped 12 · Errors 0 · Exit 1
```

**Neither suite is green.** Both match Phases 151–153 exactly.

| Failure | Environment | Cause |
|---|---|---|
| `test_releases_cache_before_measuring` | Anaconda only | No CUDA device |
| `test_effective_free_after_release_is_what_is_measured` | Anaconda only | Same |
| `test_default_config_valid` | Both | Qwen weights absent |
| `test_attacker_present` | Both | Same |

Verified properties, unchanged: R1 does not depend on a signing key or anchor
*except through v4*; no frozen config mutated; no attack behaviour, success
criterion, dataset order, or NBF threshold changed.

---

## 13. Remaining blockers

| # | Blocker | Nature |
|---|---|---|
| 1 | **R1 requires v4 qualification** (7 sites) | The stated blocker |
| 2 | **Phase 119 forbids app-side R1 SDK construction** | **The decisive blocker; not qualification** |
| 3 | Phase 120 forbids app-side live qualification | Forces service path, which also needs v4 |
| 4 | `result_file_hash` / `log_file_hash` absent from manifest | Minor evidence gap |
| 5 | No paid authorization | Authorization |

Blocker 2 is the one that makes the requested change insufficient. It must be
addressed deliberately or the run will not start.

---

## 14. Research readiness classification

### `BLOCKED`

Criteria for `READY FOR GPT-4o SMOKE` require "R1 execution is independent of
signing and v4 attestation". It is not — v4 is required at seven sites, and
independently, Phase 119 blocks app-side execution entirely.

`CONDITIONALLY READY` is for non-critical issues; a run that cannot start is
critical.

---

## 15. Recommended Phase 155

Two paths. **Path A is far smaller and I recommend it.**

### Path A — keep v4, provision, qualify (zero code changes)

1. `create_operator_signing_key()`; pin the anchor (both env vars).
2. Provision `OPENAI_API_KEY`.
3. Authorize the 329-request qualification; run it; gate must return `QUALIFIED`.
4. Then request separate R1 authorization.

Cost ≈ $0.25–$4. Works with the code exactly as it stands. The evidence chain it
produces is a bonus, not an obstacle.

### Path B — implement the owner's decision (owner must widen the mandate)

Path B requires authorizing removal of the Phase 119 provider-execution boundary
in addition to v4. That is a deliberate safety reduction, not a cleanup, and it
should be named as such. Steps in §9.8. Add regression tests for each. Expect a
substantial test-suite rewrite, since many tests currently assert those gates.

### Also worth doing either way

- Add `result_file_hash` / `log_file_hash` to the manifest (§5).
- Decide the two Qwen failures — obtain weights or declare the configuration out
  of scope. They are currently an omission, not a decision.

---

## 16. Authorization statement

This phase made **no provider request**, ran **no attack or smoke test**, executed
**no qualification probe**, generated **no numerical result**, and did **not**
start R1. No credential was accessed, no key or anchor created, no frozen artifact
modified, and nothing deleted.

`BLOCKED` here means the *architecture* blocks the run, not merely authorization.
A separate explicit owner authorization is required before any paid request — and,
for Path B, before any change to the provider-execution boundary.

---

## 17. Final status

```text
Phase 154 Status:
BLOCKED

Qualification v2/v4 required for R1:
YES — seven code sites + client layer

Operator signing identity:
NOT REQUIRED FOR R1 (owner decision, recorded)

Pinned trust anchor:
NOT REQUIRED FOR R1 (owner decision, recorded)

Evaluator temperature:
0.7

GPT-4o routing:
VERIFIED (config + source; no runtime telemetry — no call made)

Local Qwen/Phi dependency:
ABSENT in the R1 path

Frozen artifacts:
8/8 verified

R1 independent of v4:
NO

Research manifests:
PASS (2 gaps: result_file_hash, log_file_hash)

Usage accounting:
PASS

Tests:
Anaconda: 2926 passed / 4 failed / 12 skipped / 0 errors
CUDA:     2928 passed / 2 failed / 12 skipped / 0 errors

Provider requests:
0

Paid API authorization:
NOT GRANTED

R1:
NOT STARTED

Historical qualification v1:
NOT_QUALIFIED

Numerical reproduction:
NOT STARTED

Report:
docs/PHASE_154_RESEARCH_PROTOCOL_FINALIZATION_REPORT.md

Recommended Phase 155:
Path A — provision the signing identity, anchor and credential, then run the
329-request qualification (zero code changes). Path B only if the owner also
authorizes removing the Phase 119 provider-execution boundary.
```

**Stopping.** The requested decoupling is not achievable within this phase's
constraints, and the honest reason is that v4 is not the only lock on the door.
