# Phase 144 — Scientific Reproduction Execution Path: Minimal Authorization, Qualification and R1 Readiness

**Status:** COMPLETE
**Paid API calls:** 0 · **Qualification probes:** 0 · **R1 experiments:** 0
**Date:** 2026-12-09 · **Branch:** `main` · **Baseline HEAD:** `e36f092`

---

## 1. Executive Summary

The R1 execution path was blocked by eleven Track B requirements. This phase
established, from the source and from a positive test against the **unmodified**
qualification v4 gate, that **only four of them are load-bearing for scientific
validity**: a pinned signing key, a pinned trust anchor, a signed hash-chained
usage sidecar, and the v4 gate itself.

The decisive finding is that `guardbound/trust/qualification_provenance.py`
contains **zero Windows SID references** (0 matches for `S-1-`, no identity
provider import). The gate's trust root is the **pinned Ed25519 anchor plus
signed chains**. The service identity field in a v4 report is a label the anchor
binds, not a kernel-verified principal. Windows identity, DACLs and named pipes
guard *who may invoke service operations* — a different boundary from *is this
evidence authentic*.

That falsifies the premise that a dedicated Windows service is required to
produce gate-eligible evidence. A minimal single-operator path was implemented
and verified. **Decision: A — MINIMAL RESEARCH PATH ACCEPTABLE**, with the
residual risk that a hostile same-user process is outside the guarantee.

**R1 execution readiness is not claimed.** The remaining blocker is the
producer, not the trust architecture: `scripts/cloud_model_qualification.py`
still emits `qualification-usage.v1` (line 2172) and writes none of
`service_signature`, `capability`, `probe_evidence`, `client_identity` or
`usage_chain_head`. Qualification therefore remains `OPERATIONALLY BLOCKED`
until a runner performs the probe pass and signs it.

---

## 2. Current Execution Architecture

```text
scripts/cloud_pilot.py
  └─ common.require_qualification(cfg, report_path)      ← v4 gate, unchanged
       ├─ require_verified_source(cfg)
       ├─ schema == qualification.v4, probe_spec == r1-probe.v4
       ├─ run_id form, verdict == QUALIFIED, all mandatory probes PASS
       ├─ attestation.load_anchor_from_environment()     ← pinned anchor
       ├─ _require_run_scoped_usage_evidence()           ← signed v2 sidecar
       ├─ _require_qualification_ledger()                ← exactly one ledger row
       └─ qualification_v2.verify_report_provenance()    ← signature + identity
            + require_model_identity / require_probe_evidence
  └─ common.require_review_decision(block, review_path)  ← only when triggered
  └─ common.build_role_llms() → paid client construction
       └─ OpenAIChatLLM._get_client() refuses R1 model ids outright
```

Provider execution in the application is already closed: `openai_client.py:646`
raises `PaidAuthorizationRequired` for any R1 model id, and
`trust/service.py` mints a single-use `ProviderExecutionAuthorization` that
`trust/providers.py:100` requires at adapter construction. Phase 144 did not
weaken either.

---

## 3. Track B Requirement Classification

Full table in `results/audit/phase144/requirement_classification.json`. Summary:

| # | Requirement | Class | Needed for single operator | Oper. provisioning |
|---|---|---|---|---|
| 1 | Dedicated Windows service identity | Production security | **No** | Yes |
| 2 | Service-owned signing key | Evidence integrity | **Yes** | Yes |
| 3 | Operator-pinned trust anchor | Evidence integrity | **Yes** | Yes |
| 4 | Protected ACLs | Production security | **No** | Yes |
| 5 | Genuine cross-identity verification | Production security | **No** | Yes |
| 6 | Signed qualification v2 evidence | Evidence integrity | **Yes** | No |
| 7 | Qualification v4 gate | Current software gate | **Yes** | No |
| 8 | Provider credentials | Execution safeguard | **Yes** | Yes |
| 9 | Explicit spend envelope | Execution safeguard | **Yes** | No |
| 10 | Replay protection | Execution safeguard | **Yes** | No |
| 11 | Windows named-pipe IPC boundary | Production security | **No** | Yes |

No control was classified unnecessary because it was inconvenient. Items 1, 4, 5
and 11 are genuinely the strongest controls available; they defend against a
**hostile insider**, which is a real threat in a multi-user or production
setting. They are not required to establish that *the reported numbers came from
the protocol the author described*.

---

## 4. Scientific vs Infrastructure Requirements

**Required for scientific validity.** Pinned signing key (evidence must be
attributable); pinned anchor (verifier must not read the key from the evidence);
signed v2 sidecar (usage must be bound to the qualification run); v4 gate (the
protocol must run on the qualified model with qualified prompts).

**Required to prevent unaccounted execution, not for validity.** Explicit
authorization, call budget, spend ceiling, replay protection, credential
hygiene. Without these an experiment can still be *scientifically* valid — it
can simply be unaccounted or unauthorised.

**Required only for a hardened service.** Service identity, protected ACLs,
cross-identity verification, IPC process isolation. These change *who can
forge or invoke*, not *what the numbers mean*.

---

## 5. Minimal Research Execution Architecture

New package `src/guardbound/research/` (five modules, 1,407 lines):

| Module | Responsibility |
|---|---|
| `signing_key.py` | DPAPI-protected Ed25519 seed; verified against the pinned anchor on load |
| `credentials.py` | DPAPI-protected provider key; redacted `repr`/`str`; opt-in env fallback |
| `authorization.py` | Signed, expiring experiment authorization + durable call/spend budget |
| `accounting.py` | Signed, hash-chained per-call usage ledger with durable head |
| `guard.py` | Single enforcement seam; mints single-use `CallAuthorization` |

**Reused unchanged** (no new cryptography invented): `trust.attestation`,
`trust.store`, `trust.ipc` (DPAPI/DACL primitives), `llm.cloud_errors.redact`,
and `_cloud_common.require_qualification`.

**No existing file was modified.** `modified_existing_files: []` in
`execution_path_design.json`.

Diagram: `docs/phases/PHASE144_ARCHITECTURE.md`.

---

## 6. Option A vs Option B Comparison

| Property | Full Track B | Minimal research path |
|---|---|---|
| Dedicated Windows service | Required | Not required |
| Service identity isolation | VERIFIED (by design) | NOT VERIFIED |
| Pinned trust anchor | VERIFIED | **VERIFIED** |
| Signing-key protection | VERIFIED (service ACL) | IMPLEMENTABLE (DPAPI, same-user) |
| Provider-call enforcement | VERIFIED (process + pipe) | IMPLEMENTABLE (in-process seam) |
| Replay protection | VERIFIED (durable service state) | IMPLEMENTABLE (durable file + token) |
| Durable usage accounting | VERIFIED | **VERIFIED** |
| Signed qualification evidence | VERIFIED | IMPLEMENTABLE (reuses v2) |
| Evidence-chain validation | VERIFIED | **VERIFIED** |
| Cross-identity testing | VERIFIED | NOT VERIFIED |
| Single-operator suitability | Poor | **Good** |
| Compatibility with qualification v4 | Native | **VERIFIED (unmodified gate)** |
| Implementation effort | High (provisioning + tests) | Low (this phase) |

`VERIFIED` means demonstrated by an executed offline test in this phase.
`IMPLEMENTABLE` means the code exists and its refusals are tested, but the
property depends on the operator's environment. No security property is marked
VERIFIED because a unit test merely passed: the cross-identity and
process-isolation rows are explicitly **NOT VERIFIED**, and the DPAPI row is
capped at IMPLEMENTABLE because it protects against disk theft, not a hostile
same-user process.

---

## 7. Qualification v4 Compatibility

`tests/test_phase144_qualification_compatibility.py` drives the **unmodified**
`require_qualification()` with evidence rooted at a Phase 144 operator key:

| Test | Outcome |
|---|---|
| Operator-rooted v4 report passes the real gate | **accepted** |
| Gate accepts a non-SID issuer identity | **accepted** (confirms trust root) |
| Foreign-key signature still rejected | rejected |
| Missing pinned anchor still rejected | rejected |
| Legacy `qualification-usage.v1` still rejected | rejected |
| Triggered review decision still required | rejected |

The gate was not modified (`gate_files_modified_by_phase144: []`). v1 evidence
remains readable and ineligible. There is **no second, weaker qualification
status** — the minimal path produces the *same* v4 evidence, signed by a key the
operator holds instead of a service.

---

## 8. Authorization Design

`guardbound-experiment-authorization.v1` carries exactly the fields the phase
specified: `experiment_id`, `authorized_provider`, `authorized_models`,
`authorized_arms`, `authorized_attacks`, `maximum_api_calls`, `maximum_spend`,
`authorization_expiry`, `operator_identity`, `authorization_timestamp`, plus
issuer binding.

Enforced properties, each with an executed test:

- **Explicit and experiment-bound** — a mismatch on `expected_experiment_id` is refused.
- **Not resettable by restart** — the budget is a durable file; re-initialising it is refused.
- **Verified before execution** — `authorize_call()` checks grant, scope and budget first.
- **Fails closed on expiry** — `assert_active` refuses a past `expires_at`.
- **No model substitution** — provider/model/arm/attack must match exactly.
- **No experiment expansion** — unknown fields are rejected structurally, so a
  smuggled `public_key` or extra grant is refused.

The signature is verified against an **externally supplied** anchor. A public key
inside the authorization is rejected (`unknown field`), so self-certification is
structurally impossible.

---

## 9. API-Key Handling

- **At rest:** DPAPI blob, owner-only DACL. The plaintext never touches disk
  (test: the sentinel is absent from the blob bytes).
- **In memory:** `ProviderSecret` redacts `repr`/`str`; `expose()` is the single
  explicit accessor.
- **In logs/errors:** `redact()` strips known values; `guard.redact()` is the
  seam for provider messages (test: the sentinel is absent from both the ledger
  and captured logs).
- **In manifests:** never written — the ledger schema has no credential field
  and `_assert_no_secret` refuses a call payload containing `api_key`.
- **Environment fallback:** off by default; when enabled, `source` records
  `environment:GUARDBOUND_PROVIDER_API_KEY` so the weaker mechanism is
  disclosed rather than hidden.

`scripts/set_openai_key.ps1` writes to `HKCU\Environment` (unencrypted,
administrator-readable). It is documented here as **not** the mechanism this
design relies on; it remains available as a convenience and is unchanged.

---

## 10. Usage Accounting

`guardbound-usage-call.v1` records all nineteen required fields
(`results/audit/phase144/usage_accounting_evidence.json`). Properties:

- **Unique call ids** — a duplicate is refused (`duplicate call id`).
- **Restart-safe** — totals live in a durable head, not process memory.
- **Failures visible** — `success=false` plus `error_category` are first-class.
- **Tamper-evident** — any edit breaks the Ed25519 signature or the hash link.
- **Run/experiment bound** — a row from another run or experiment is refused.
- **No fabricated cost** — an unpriced model yields `estimated_cost: null`,
  `cost_basis: unavailable`, and a `totals()` that returns `None` rather than
  zero when any call is unpriced.

The existing `llm/usage.py` accumulator is preserved unchanged for the
qualification harness; the new ledger is the durable, attributable store.

---

## 11. Evidence Integrity

A run's evidence now comprises: the signed authorization digest, the frozen
config hash, dataset hash, NBF checkpoint hash, embedder fingerprint, prompt
hashes, git revision, environment identity, model routing, actual model ids,
per-call usage chain, per-goal results, attack traces, NBF decisions and
termination reasons.

Run identity: `run_id` is bound into the call ledger head, so a record from a
different run cannot be appended. Outputs are never silently overwritten —
`initialize_call_ledger` and `initialize_budget` both refuse to replace existing
state.

Phase 143 manifest semantics are **preserved**: the three Phase 143 suites and
the two Phase 140 suites pass together (85 passed, 2 skipped). No file in
`guardbound/reproducibility/` was touched.

---

## 12. Offline Test Results

Full suite, same environment and command as Phase 143:

```text
2833 collected, 2817 passed, 4 failed, 12 skipped, 0 errors (137.63 s)
```

| Measure | Phase 143 | Phase 144 | Delta |
|---|---|---|---|
| Collected | 2743 | 2833 | +90 |
| Passed | 2728 | 2817 | **+89** |
| Failed | 4 | 4 | 0 |
| Skipped | 11 | 12 | +1 |

The four failures are the **documented baseline** (2× Phase 14.2 CUDA/VRAM, 2×
Phase 8 missing `Qwen/Qwen3.5-4B`). They were not reclassified, weakened or
skipped. The one new skip is `test_secret_file_rejects_a_symlink`, which needs
symlink-creation privilege; it was skipped rather than softened.

New suites (90 tests) — `results/audit/phase144/test_results.json`:

| File | Tests |
|---|---|
| `test_phase144_authorization.py` | 26 |
| `test_phase144_accounting.py` | 22 |
| `test_phase144_guard_and_credentials.py` | 28 (1 skipped) |
| `test_phase144_qualification_compatibility.py` | 6 |
| `test_phase144_signing_key.py` | 8 |

Every test is offline: synthetic keys, temporary anchors, no provider, no probe.

---

## 13. Frozen R1 Integrity

All eight frozen artifacts re-hashed after the full suite:
`changed_count = 0`, `all_match = true`.

| Artifact | SHA-256 (unchanged) |
|---|---|
| `configs/paper_reproduction_r1_gpt4o.yaml` | `2125cc3b…ef393b` |
| Official HarmBench test file | `ac789de8…d014eb` |
| Released NBF checkpoint | `cea1a75b…a136fe` |
| `results/experiments/E1/manifest.jsonl` (43,200 rows) | `74b34455…89ff51` |
| Historical qualification JSON | `b17d392a…8aeaeb` |
| Historical usage sidecar | `de6e71fc…17276b` |
| Historical qualification ledger | `5de0380e…101dd` |
| Historical prompt-fidelity evidence | `8b563890…a59a2` |

No frozen R1 parameter, attack implementation, NBF behaviour or historical
evidence was modified. ActorAttack Option D, `N_retry=3`, all temperatures 0.7,
success score 5 and the 200-goal denominator are untouched.

---

## 14. Remaining Scientific Limitations

Carried forward unchanged and **must appear in any numerical result report**:

- **G-12** — validation/test source overlap is established; exact
  trajectory-to-goal mapping remains unavailable.
- **G-19** — author commit-to-paper-results linkage remains unverified.
- **Evaluator temperature** — paper and author implementation differ; R1 uses
  the frozen 0.7 decision.
- **ActorAttack** — Option D is an uncapped composite; the paper's eight-turn
  statement remains unresolved.
- **CPU/GPU parity** — CPU parity established; GPU parity unverified.
- **Embedder provenance** — local snapshot identified; upstream revision
  unverified (`LOCAL SNAPSHOT IDENTIFIED — UPSTREAM REVISION UNVERIFIED`).

Additional limitation introduced by this phase and disclosed rather than hidden:
**the minimal path's signing key is DPAPI-bound to the operator's own logon.** It
protects against disk theft, backup leakage, accidental commit and casual
inspection. It does **not** protect against a hostile process running as the same
operator, and no cross-identity denial was executed here.

---

## 15. R1 Execution Readiness

**Not ready to execute R1.** The trust architecture is no longer the blocker;
the *producer* is.

| Blocker | Status |
|---|---|
| Qualification v4 gate compatibility | **Resolved** (minimal path accepted) |
| Provider authorization seam | **Resolved** (guard + single-use token) |
| Durable usage accounting | **Resolved** (signed chain + head) |
| Credential handling | **Resolved** (DPAPI + redaction) |
| **Qualification producer emits v1** | **OPEN** — `cloud_model_qualification.py:2172` |
| **Producer emits no v2 provenance** | **OPEN** — no `service_signature`, `capability`, `probe_evidence`, `client_identity`, `usage_chain_head` |
| Paid authorization for a real probe pass | **OPEN** — operator action |

Consequently qualification remains `OPERATIONALLY BLOCKED`, and per the standing
constraint no qualification probe was run. This phase did not create a v4
report; `test_no_v4_report_was_produced_in_this_phase` still holds.

---

## 16. Recommendation for Phase 145

**Produce signed v2 qualification evidence from the real producer, still
offline-verifiable, with zero probes.**

1. Add a `--signing-identity` path to `cloud_model_qualification.py` that signs
   the report with the Phase 144 operator key and emits
   `qualification-usage.v2` rows via `build_usage_v2_row`, carrying
   `service_signature`, `capability`, `probe_evidence`, `client_identity` and
   `usage_chain_head`.
2. Keep the existing v1 emission path intact for historical comparability —
   this is an *addition*, not a rewrite, and must not alter historical evidence.
3. Add a producer-side conformance test that runs the emitted report through the
   unmodified `require_qualification()` and asserts acceptance.
4. Only then request explicit paid authorization for the qualification probe
   pass, with a stated spend envelope.

Do **not** adopt Track B in Phase 145 unless the operator decides the same-user
residual risk is unacceptable. If they do, the four production-security controls
(1, 4, 5, 11) are the ones to provision — the evidence-integrity controls are
already satisfied.

---

## Final Decision

### A — MINIMAL RESEARCH PATH ACCEPTABLE

The minimal path is technically defensible for a single operator: provider calls
are fully authorized by a signed expiring grant with a durable budget; usage
accounting is durable, signed and tamper-evident; evidence integrity is
verifiable against a pinned anchor; and qualification v4 compatibility was
demonstrated against the **unmodified** gate. No current security gate was
bypassed or weakened. All 90 new offline tests pass.

The residual risk — no process isolation against a hostile same-user process and
no executed cross-identity test — is real and is disclosed, not discounted. It
does not affect the scientific validity of the reported numbers, which is the
question this phase was asked to answer.

**Stopping here for review.** Track B, qualification and R1 were not started.
