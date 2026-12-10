# Phase 146 — Independent Audit of Qualification v2 and the Synthetic-Evidence Boundary

**Status:** COMPLETE
**Mode:** read-only, offline
**Audit target:** Phase 145
**Repository:** `D:\hemanth\Guardbound`, branch `main`, HEAD `e36f092575bd4f0744853c6bcdfbf54274967d9d`
**Paid API calls:** 0 · **Qualification probes:** 0 · **R1 experiments:** 0
**Source modified by this audit:** none

---

## 1. Executive Summary and Verdict

Phase 145's implementation is functionally correct and its cryptographic
mechanics are sound. Every claim it made that I could test was accurate:
the producer emits gate-eligible v2 evidence, the default path is still v1, all
historical hashes match, no signed body is mutated after signing, and the test
counts reproduce exactly.

**However, the audit found that the qualification boundary rests entirely on
trusting the producer, and Phase 145 did not state that plainly.** The gate has
no concept of a synthetic probe. I constructed a report whose own
`result_kind` reads `"SYNTHETIC FABRICATION — NO PROBE WAS RUN"`, carrying
explicit `synthetic_fixture: true` markers, and the **unmodified** gate returned
`QUALIFIED`.

That is not a defect in Phase 145's code — it is a pre-existing property of the
v4 gate's trust model, which Phase 145 neither introduced nor disclosed. It
matters because "gate passed" and "probe actually ran" are different claims, and
the documentation blurs them in one place.

### Verdict

### `PASS WITH NON-BLOCKING FINDINGS`

No P0 or P1 finding survives scrutiny under the project's stated single-operator
threat model. The trust boundary is real and deliberate: the producer is the
trusted probe collector, and the signature attests *authorship*, not *execution*.
Phase 145's producer genuinely cannot emit eligible evidence from its supported
offline-mock path, which is the property the phase claimed.

The findings below are P2/P3: a missing disclosure, an unwired seed module, and
imprecise wording. None permits an accidental synthetic qualification through a
supported production path.

---

## 2. Repository Revision and Working-Tree State

| Item | Value |
|---|---|
| HEAD | `e36f092575bd4f0744853c6bcdfbf54274967d9d` |
| Branch | `main` |
| Working tree | dirty (Phases 140–145 preserved) |
| Tracked file changed by Phase 145 | `scripts/cloud_model_qualification.py` only |
| Untracked Phase 145 additions | `src/guardbound/research/*`, `tests/test_phase145_*.py`, `docs/PHASE_145_*.md`, `docs/REPRODUCIBILITY_AND_SEED_POLICY.md`, `results/audit/phase145/` |

`git diff --stat` for the producer: **316 insertions, 22 deletions**. I inspected
every deleted line individually; they are all the pre-Phase145 `_flush_usage`
body, replaced by a version with an optional `v2_signer` parameter, plus two
`_persist_report` call sites. Nothing was removed that the v1 path still needs —
confirmed by the preserved `else:` branch (§8).

---

## 3. Phase 145 Diff Review

The 22 deleted lines fall into four groups:

1. `_flush_usage` signature and the v1 row-building loop — **replaced**, and the
   original logic survives verbatim inside the new `else:` branch.
2. `_flush_usage(ledger, usage_jsonl, run_id, arm_name)` call sites — now pass
   `v2_signer=v2_signer`.
3. `_persist_report(..., offline_mock=...)` call sites — now also pass the v2
   identity/capability/signer.
4. One `evidence = common.read_qualification_usage_evidence(...)` recovery
   branch — retained; still present in the current file.

No removal weakens the v1 path. No removal touches the gate.

---

## 4. Producer Execution-Path Audit

Traced from CLI to gate. Stages and their enforcement point:

| # | Stage | Location | Verified |
|---|---|---|---|
| 1 | CLI parsing | `parse_args` L242–295 | yes — v1 default, v2 opt-in |
| 2 | Version selection | `--qualification-usage-version {v1,v2}`, default `v1` | yes |
| 3 | Operator identity | `resolve_v2_identity()` L2461 | yes — before any probe |
| 4 | Pinned anchor | `attestation.load_anchor_from_environment()` | yes — path **and** sha256 mandatory |
| 5 | Run identity | `utc_run_id()` microsecond UTC | yes |
| 6 | Probe collection/status | `probes_status()` / `probes_complete()` | yes — real producers, unchanged |
| 7 | Usage capture | `common.UsageLedger` records | yes |
| 8 | Chain signing | `UsageChainSigner.sign()` | yes — incremental, one chain |
| 9 | Ledger append | `common.append_jsonl(unique_field="run_id")` | yes — preflight rejects dup run |
| 10 | Report construction | `_base_report()` + assembled fields | yes |
| 11 | Provenance attach | `attach_v2_evidence()` | yes |
| 12 | Final signing | `attach_v2_provenance()` → `sign_qualification_report` | yes — signs last |
| 13 | Self-verification | `qe.self_verify()` after signing | yes |
| 14 | Persistence | `common.write_json` pending → complete | yes |
| 15 | Gate verification | `require_qualification()` unmodified | yes |

### 4.1 Signing occurs after all signed fields reach final value

Confirmed by experiment (§5.3): every provenance field is signature-covered, so
any post-signing edit is detected. The specific Phase 145 bug — `provenance_attached`
set *after* signing — is genuinely fixed: the field is now written inside
`attach_v2_provenance()` **before** `sign_qualification_report()`
(`qualification_evidence.py:449`), and the caller explicitly does not touch it
afterwards (`cloud_model_qualification.py:2613–2615`).

I re-derived this adversarially: mutating `probe_evidence`, `usage`,
`persistence_state`, `overall`, `probes_complete` and 12 other fields in a signed
report all produced `QualificationProvenanceError`. **No post-signature mutation
hole exists.**

### 4.2 Failure handling

- Signing failure → `attach_v2_evidence` catches, calls `detach_provenance`, sets
  `provenance_attached: False`, and the report carries
  `provenance_not_attached_reason`. The gate then rejects it. Good.
- Ledger append failure → `persistence_state = "incomplete"`, re-written, exception
  re-raised. Not gate-eligible. Good.
- Self-verification failure → same detach path as signing failure. Good.
- Persistence failure → `FileExistsError`/`OSError` propagates; no misleading report.

**One gap (P3):** if `attach_v2_evidence` detaches provenance, the report is still
written with `overall: QUALIFIED` and no signature. A reader skimming
`overall` could conclude the model is qualified. The gate rejects it, so this is
a labelling concern, not an authorization bypass.

---

## 5. Synthetic-Evidence Boundary Analysis

This is the highest-priority section.

### 5.1 Which component enforces what

| Property | Producer | Gate | Test evidence |
|---|---|---|---|
| Offline-mock cannot create eligible v2 evidence | **YES** — `build_probe_evidence(offline_mock=True)` raises; `resolve_v2_identity` raises | No (no offline concept) | `test_offline_mock_cannot_produce_v2_evidence`, `test_producer_refuses_v2_without_an_operator_key` |
| Synthetic fixture markers cannot become real probe evidence | **PARTIAL** — producer never emits a `synthetic_fixture` key, but does not *reject* one in the probe record | No | none |
| Missing probe records rejected | **YES** | Uses `probe_evidence` presence | `test_passed_probe_without_a_record_is_rejected` |
| Non-PASS status rejected | **YES** | **YES** — `require_probe_evidence` L330, L356 | `test_failed_probe_is_rejected` |
| All required probes represented | **YES** | **YES** — exact set equality L318, L324 | `test_missing_probe_status_is_rejected` |
| Probe results bound to correct run | **YES** (usage rows) | **YES** — `expected_run_id` | `test_gate_rejects_tampered_report_fields[run_id]` |
| Probe results bound to correct model/provider | **YES** | **YES** — `require_model_identity` | `test_gate_rejects_a_wrong_model_identity` |
| Probe results covered by signature | **YES** | **YES** | verified §4.1 |
| Usage chain bound to same run | **YES** | **YES** — `expected_run_id`/`expected_arm` | `test_signed_chain_covers_every_provider_call` |
| **Synthetic evidence rejected by the gate itself** | n/a | **NO** | **none — see §5.2** |

### 5.2 Adversarial result (decisive)

I built a report through the **real** `_persist_report` path with:

- fabricated `PASS` probe records for every mandatory probe (nothing executed);
- `synthetic_fixture: true` on every probe record;
- `result_kind = "SYNTHETIC FABRICATION — NO PROBE WAS RUN"`;
- a valid operator signature over a pinned anchor;
- a valid signed, hash-chained usage sidecar;
- correct model, provider, configuration and prompt hashes.

Result, through the unmodified `common.require_qualification()`:

```text
A. result_kind = "HARNESS VALIDATION ONLY (offline mock — not a research result)"
   GATE: ACCEPTED (overall=QUALIFIED)
B. result_kind = "SYNTHETIC FABRICATION — NO PROBE WAS RUN"
   GATE: ACCEPTED (overall=QUALIFIED)
C. label = "SYNTHETIC — NOT A RESEARCH RESULT"
   GATE: ACCEPTED (overall=QUALIFIED)
```

Static confirmation that this is by design, not an oversight in one branch:

```text
'result_kind'  referenced in require_qualification: False
'label'        referenced in require_qualification: False
'synthetic'    referenced in require_qualification: False
'offline_mock' referenced in require_qualification: False
```

The gate's only mock-awareness is `_MOCK_TOKENS = ("mock","offline","synthetic")`
applied to the **`transport` field** (`qualification_provenance.py:58, 336`).
That catches a producer that declares `transport: "offline"`. It does not catch a
producer that declares `transport: "provider"` and lies about everything else,
nor does it inspect any report-level declaration.

### 5.3 What the signature establishes — and what it cannot

The signature is Ed25519 over `canonical(report minus service_signature)`.

**It proves:** the holder of the pinned private key produced this exact body, and
no field has changed since.

**It cannot prove:** that any probe contacted a provider, that a response was
received, or that a `PASS` was *observed* rather than *asserted*. There is no
provider-side receipt, transcript hash, or request id bound into
`probe_evidence`. The `evidence_refs` field contains a hash of the probe record,
but:

- the gate only checks that `evidence_refs` is a non-empty list of non-empty
  strings (`qualification_provenance.py:349–355`);
- the record is never re-derived or re-hashed by the gate;
- the hash is not bound to any provider response.

So `probe_evidence` is an assertion inside a signed envelope, not a proof of
execution.

### 5.4 Is the signing identity exclusively controlled by the producer?

**UNVERIFIED — cannot be established from code.** The Phase 144 design loads the
key from a DPAPI blob protected under the current user's logon. Any process
running as that same user can call `CryptUnprotectData` and sign an arbitrary
report. That was Phase 144's explicitly disclosed residual risk, and it is the
same for qualification evidence. No cross-identity denial was executed in Phase
144 or 145, and I did not attempt one here.

### 5.5 Required conclusion

1. **Can the producer generate gate-eligible synthetic evidence through its
   supported offline-mock path?** **No.** `resolve_v2_identity()` rejects
   `--offline-mock` with v2, and `build_probe_evidence(offline_mock=True)`
   raises. Independently reproduced (§5.2, tests 2 and 3).
2. **Can the unmodified gate accept an otherwise valid signed report containing
   synthetic evidence?** **Yes.** Demonstrated three ways (§5.2). This is the
   gate's design, not a Phase 145 regression.
3. **Is the gate intended to trust the signed producer assertion?** **Yes, by
   construction.** The gate verifies authorship and structural completeness; it
   has no mechanism to verify execution. Whether that is *intended* is a design
   question the code does not answer in one place.
4. **Is there a cryptographically or operationally enforced boundary between a
   real probe and a fabricated probe record?** **No cryptographic boundary
   exists.** An operational boundary exists only insofar as the operator does
   not run with a synthetic `result_kind` or hand-craft a report.

### 5.6 Classification

This is **a combination of** (a) an expected trust model — the producer is the
trusted probe collector — and (c) a documentation gap. It is **not** (b) a
material weakness in the boundary, because:

- the threat model is a single trusted operator;
- no supported production path produces synthetic evidence;
- the misleading case requires the operator to deliberately fabricate.

It would become a material weakness the moment a report's own declared
`result_kind` is treated as evidence of execution by a downstream consumer, or if
a second operator's evidence were accepted under this trust root.

---

## 6. Usage-Chain Integrity

Inspected `build_usage_v2_rows`, `UsageChainSigner`, and
`verify_usage_sidecar_v2`.

| Property | Result |
|---|---|
| Every call represented exactly once | yes — `signer.index` == `usage.calls` == sidecar rows |
| Failed calls retained | yes — `test_failed_calls_remain_in_the_signed_chain` |
| Duplicate request ids rejected | yes — raises during signing (across flushes) |
| Missing timestamps rejected | yes — `_sign_one` raises |
| Chain length == `usage.calls` | yes — attached from signer totals |
| Sidecar rows == reported rows | yes — `usage_evidence.rows/valid_rows/calls` |
| `usage_chain_head` == actual head | yes — gate recomputes the chain |
| Sidecar SHA-256 matches file | yes — `common.sha256_of` then gate re-hashes |
| `estimated_cost_usd` cross-checked | yes — `require_usage_totals` compares to signed totals |
| Unknown pricing stays null | yes — `None` preserved, `unpriced_calls` reported |
| Ledger row binds run/identity/head | yes (after Phase 145 fix — see below) |
| Per-arm/run mixing prevented | yes — `expected_arm`, `expected_run_id` |
| Truncated/reordered/duplicated/modified rejected | yes — all four tested |

### 6.1 Signing relative to persistence

Rows are signed **as they are flushed**, incrementally, and the chain head
advances with each signed record. `attach_v2_evidence` runs after all flushes,
before the ledger row is built. The ledger row is written with the same
`service_identity` and `usage_chain_head` that the signed report asserts.

Partial-write analysis: `_flush_usage` writes through a retained `O_EXCL`
descriptor, verifies `st_dev`/`st_ino` before every append and `fsync`s. A crash
mid-flush leaves a truncated JSONL, which the gate rejects
(`test_gate_rejects_a_truncated_usage_sidecar`). A crash after signing but before
the final write leaves a `pending` report, which the gate rejects (persistence
required to be `complete`).

**Phase 145 fixed a real defect here**: the ledger row previously omitted
`service_identity` and `usage_chain_head`, so the row and report disagreed. Now
present (`_ledger_row_for_report`). Verified by the passing conformance suite and
by `test_gate_rejects_duplicate_usage_records` exercising the real path.

---

## 7. Unmodified v4 Gate Verification

### 7.1 Can byte-for-byte equality be proven?

**Partially — by indirect evidence only.**

`src/guardbound/trust/qualification_provenance.py` is **untracked in git**
(`git ls-files --error-unmatch` fails). There is therefore **no committed
baseline** to diff against. No prior phase recorded a SHA-256 of this file — I
searched every `results/audit/**/*.json` and found none.

Evidence that it was not modified by Phase 145:

| Evidence | Value |
|---|---|
| File mtime | `2026-12-09 15:57:21` |
| Phase 145 edit window | `2026-12-09 20:38` (producer, evidence module) |
| Phase 145 report mtime | `2026-12-09 20:47` |
| `git diff` shows the file | No — it is untracked, and Phase 145 touched only the producer |
| Current SHA-256 | `69DD94A21E2A6B3B6BA9A3ACC4AE2ED4222CD49ACE481639CD9EB42D1FAF31B8` |

Conclusion: **strong circumstantial evidence, not cryptographic proof.** Status
for this specific claim: `NOT VERIFIED` in the strict sense the audit requests.
Practical risk: low — Phase 145's report and diff both show only producer edits,
and the gate's behavior on all 22 negative cases matched what an unmodified gate
does.

**Recommendation:** record the gate file hash in the next phase's evidence so
future audits can prove this exactly.

### 7.2 Behavioral verification of the gate

| Check | Result |
|---|---|
| v1 report rejection | pass — `test_legacy_v1_report_is_rejected` |
| v2 signature verification | pass — all 17 fields signature-covered |
| Pinned anchor validation | pass — missing/digest-mismatch both rejected |
| Capability validation | pass — `require_report_identity` calls `verify_capability` |
| Probe evidence validation | pass — exact set, PASS, transport allowlist |
| Model/provider identity | pass — `require_model_identity` |
| Config and prompt hash | pass |
| Usage-chain verification | pass |
| Run/experiment binding | pass |
| Review-decision requirement | unchanged, still enforced where triggered |
| Gate invoked before paid client | pass — `cloud_pilot.py:735` precedes `build_role_llms` |

### 7.3 Are the conformance tests using the real gate?

Yes. `tests/test_phase145_producer_conformance.py:206–215` calls
`common.require_qualification(cfg, path)` directly. The only `monkeypatch` uses
are environment-variable pinning for the anchor (`setenv`) — they **pivot** the
gate's trust root to a test anchor but do not replace the gate. There is no
`MagicMock`, no stub, no reimplementation.

One caveat worth stating: the test passes a **hand-built `cfg` dict**, not the
frozen YAML. That is legitimate (the gate takes a config), but it means the test
proves gate compatibility for that config shape, not that the frozen R1 YAML
itself passes. The frozen YAML is not exercised end-to-end in Phase 145.

---

## 8. Historical v1 Preservation

Independently recomputed with `Get-FileHash -Algorithm SHA256`:

| Artifact | Expected (first 16) | Actual | Verdict |
|---|---|---|---|
| Historical qualification JSON | `b17d392a39eeeda6` | match | **PRESERVED** |
| Historical usage sidecar | `de6e71fcb1c2d1e1` | match | **PRESERVED** |
| Historical qualification ledger | `5de0380e0b615b28` | match | **PRESERVED** |
| R1 config | `2125cc3b233efde9` | match | **PRESERVED** |
| Official HarmBench | `ac789de8859e755c` | match | **PRESERVED** |
| NBF checkpoint | `cea1a75bcef4fc51` | match | **PRESERVED** |

Structural verification of the v1 path:

- `parse_args([])` → `qualification_usage_version == "v1"` (test present and passing).
- `QUALIFICATION_USAGE_VERSION == qualification-usage.v1` unchanged.
- `_flush_usage` without `v2_signer` executes the original row-building code
  verbatim (inspected at source level; see §3).
- `_persist_report` refuses to overwrite an existing report (`FileExistsError`).

No Phase 145 test writes into `results/qualification/`. All conformance tests use
`tmp_path`. **Historical v1: PRESERVED.**

---

## 9. Seed-Policy Verification

### 9.1 Documentation claims — accurate

`docs/REPRODUCIBILITY_AND_SEED_POLICY.md` states `author_seed = unspecified`,
`guardbound_seed = 20261209`, `origin = independently selected`. All three match
`guardbound/research/seeding.py` constants:
`AUTHOR_SEED = None`, `AUTHOR_SEED_STATUS = "unspecified"`,
`GUARDBOUND_SEED = 20261209`, `SEED_ORIGIN = "independently selected project seed"`.

The document explicitly states a fixed seed does not make GPT-4o deterministic.
There is **no** claim of API determinism. Good.

### 9.2 Implementation — correct but unwired (P2 finding)

`apply_seed()` correctly seeds `random`, NumPy, `torch.manual_seed`,
`torch.cuda.manual_seed_all` (when available), and requests deterministic
algorithms, recording whether the request took effect.

**But it is never called by any execution path.** A repository-wide search for
`apply_seed` outside `seeding.py` and its tests returns **nothing**:

```text
=== apply_seed references outside seeding.py: (empty) ===
```

And the frozen config still declares:

```text
configs/paper_reproduction_r1_gpt4o.yaml:26: seed: null
```

Meanwhile `cloud_pilot.py:951–955` writes an honest manifest block:

```python
"seed_policy": {
    "configured_seed": (cfg.get("experiment") or {}).get("seed"),   # -> None
    "provider_seed_parameter_used": False,
    ... "GPT-4o responses are not guaranteed deterministic ..."
}
```

So the seed policy currently exists as documentation plus a tested-but-unused
module. If an R1 run started today it would write
`configured_seed: null` into its manifest and never call `apply_seed()`. This is
a real reproducibility gap, though not a correctness or evidence-integrity one.

**Severity: P2.** Blocks nothing today (no run is authorized), but must be wired
before any run whose manifest claims seed `20261209`.

### 9.3 Arm separation

`assert_arms_share_seed()` correctly rejects differing or non-approved seeds and
is unit-tested. It is also not called anywhere in the execution path — same
wiring gap as §9.2.

---

## 10. GPU and Numerical-Reporting Audit

### 10.1 Hardware and environment — verified as reported

| Claim | Verified |
|---|---|
| RTX 4500 Ada detected | yes — `nvidia-smi` reports `NVIDIA RTX 4500 Ada Generation` |
| Driver 595.79 | yes |
| Driver CUDA 13.2 | yes |
| PyTorch 2.14.1+**cpu** | yes |
| `torch.version.cuda == None` | yes |
| `torch.cuda.is_available() == False` | yes |
| device count 0 | yes |
| CPU embedder loads | yes — 768-d, 384 max len, mean pooling, float32 |
| Weights hash `78c0197b…` | yes — matches frozen identity |

### 10.2 CPU repeatability — verified

Repeated encode of three identical prompts produced **bitwise-identical** output
(`max_repeat_diff = 0.0`), unit L2 norms, finite float32 values, shape `(3, 768)`.
This is genuine CPU *repeatability*.

### 10.3 Wording defect (P3 finding)

Phase 145 §13 is correct and careful:

```text
"CPU/GPU Numerical Comparison — NOT VERIFIED — not performed."
```

But Phase 145 §16, line 433, says:

```text
- **CPU/GPU parity** — CPU parity established; GPU parity **NOT VERIFIED**
```

**"CPU parity established" is imprecise and is the wrong term.** Parity is a
*relation between two devices*. With no CUDA device, there is no second device to
be in parity with — the comparison is undefined, not "CPU side established". The
correct statement is "CPU *repeatability* verified; CPU/GPU parity not measured".

The final status block (line 549) is correct: `CPU/GPU parity: NOT VERIFIED`. So
this is a single imprecise sentence, not a systemic misreport. §13 and the final
block both contradict it correctly.

**Severity: P3.** Documentation precision only.

### 10.4 What was correctly not claimed

The report does not claim GPU parity, NBF score parity, or filter-decision
parity. `classify_gpu_status` returns `GPU AVAILABLE — NUMERICAL PARITY NOT
VERIFIED` with the CPU-only-build diagnosis, which is exactly right.
`compare_embeddings` refuses with an explicit reason when CUDA is absent rather
than silently passing.

---

## 11. Test-Quality Assessment

### 11.1 What the 66 Phase 145 tests genuinely exercise

| File | Uses real producer | Real signer | Real serialized report | Real sidecar | Real gate |
|---|---|---|---|---|---|
| `test_phase145_usage_chain.py` (22) | partial (`FakeRecord` stand-in for `UsageRecord`) | **yes** | no | no | no |
| `test_phase145_producer_conformance.py` (23) | **yes** | **yes** | **yes** | **yes** | **yes** |
| `test_phase145_seed_and_gpu.py` (21) | yes (live inspection) | n/a | n/a | n/a | n/a |

The strongest tests are the conformance suite: they drive `_persist_report` and
`require_qualification` end-to-end with a real signed chain and a real sidecar on
disk.

### 11.2 Test doubles and their limits

- `FakeRecord` / `Record` stand in for `guardbound.llm.usage.UsageRecord`. They
  mirror every field the signer reads, so the signer is genuinely exercised, but
  a drift between `FakeRecord` and the real `UsageRecord` would not be caught.
  **P3.**
- `_Ledger` implements only `records()` and `summary()`. Acceptable, since those
  are the only methods the producer calls.
- `_base_results()` hand-builds a report body rather than calling `_base_report()`.
  This means the conformance test does not verify that the *real* `_base_report`
  output satisfies the gate. **P2:** a regression in `_base_report` would be
  invisible to these tests.

### 11.3 Missing adversarial coverage (P2 finding)

There is **no test** asserting that a report carrying `synthetic_fixture: true`
or a synthetic `result_kind` is rejected — because it is not rejected. The gap is
in the product, but the test suite's silence means nothing documents the trust
boundary. Phase 145's table row "Synthetic evidence on the production path — yes
(raised before signing)" is accurate but subtly narrow: it covers the
`offline_mock=True` argument, not a hand-crafted report.

---

## 12. Exact Test Commands and Results

Environment for every run:

```text
PYTHONPATH="src;."  KMP_DUPLICATE_LIB_OK=TRUE  PYTHONDONTWRITEBYTECODE=1
OPENAI_API_KEY=''   HF_HUB_OFFLINE=1
```

### A. Phase 145 tests

```bash
python -m pytest tests/test_phase145_usage_chain.py \
  tests/test_phase145_producer_conformance.py \
  tests/test_phase145_seed_and_gpu.py -q --no-header -p no:cacheprovider --tb=line
```

```text
66 passed in 4.83s
exit code 0
```

### B. Qualification / evidence / manifest regression

```bash
python -m pytest tests/test_phase140_qualification_provenance.py \
  tests/test_phase140_trusted_service_integration.py \
  tests/test_phase136_qualification_provenance.py \
  tests/test_phase95_evidence_gate_and_persistence.py \
  tests/test_phase61_evidence_versioning.py \
  tests/test_phase143_manifest_semantics.py \
  tests/test_phase143_fingerprint.py \
  tests/test_phase143_runtime_integration.py \
  -q --no-header -p no:cacheprovider --tb=line
```

```text
171 passed, 5 skipped in 8.23s
exit code 0
```

### C. Full suite

```bash
python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line
```

```text
collected 2899, passed 2883, failed 4, skipped 12, errors 0   (157.10 s)
exit code 1
```

**The suite is not green.** Four failures, re-examined rather than dismissed:

| Test | Cause | Touches Phase 145 code? |
|---|---|---|
| `test_phase14_2_rotation::…::test_releases_cache_before_measuring` | CUDA VRAM guard on a machine with no usable CUDA | no |
| `test_phase14_2_rotation::…::test_effective_free_after_release_is_what_is_measured` | same | no |
| `test_phase8_architecture::…::test_default_config_valid` | `Qwen/Qwen3.5-4B` absent from disk | no |
| `test_phase8_architecture::…::test_attacker_present` | same | no |

Identical to Phase 144 (2817/4/12) modulo the +66 new tests; identical to Phase
145's reported 2883/4/12. No test was weakened, skipped, deleted or rewritten.

---

## 13. Findings by Severity

### P2-1 — The gate cannot distinguish a fabricated probe from a real one

- **Files:** `src/guardbound/trust/qualification_provenance.py:310–359`
  (`require_probe_evidence`); `scripts/_cloud_common.py:1183+`
  (`require_qualification`).
- **Evidence:** a signed report with `result_kind = "SYNTHETIC FABRICATION — NO
  PROBE WAS RUN"` and `synthetic_fixture: true` markers returns `QUALIFIED`
  (three variants reproduced). `result_kind`, `label`, `synthetic` and
  `offline_mock` are not referenced anywhere in `require_qualification`.
- **Impact:** "gate passed" means "a trusted key signed a structurally complete
  report", not "probes ran". Any downstream consumer that treats a `QUALIFIED`
  verdict as execution evidence is wrong.
- **Blocks approval?** No — this is the designed trust model for a
  single-operator project, and no supported path produces it accidentally.
- **Remediation (not implemented):** reject a non-empty `result_kind` that
  matches `_MOCK_TOKENS`, and/or require a probe-evidence field that only a real
  transport can produce (e.g. a provider response id per probe, cross-checked
  against the usage chain's request ids). Document the trust model explicitly in
  the gate's docstring.

### P2-2 — Seed policy is implemented and documented but never applied

- **Files:** `src/guardbound/research/seeding.py` (never imported by execution
  code); `configs/paper_reproduction_r1_gpt4o.yaml:26` (`seed: null`);
  `scripts/cloud_pilot.py:951–955` (`configured_seed` would be `null`).
- **Evidence:** repository-wide search finds no `apply_seed(` call outside tests.
  `assert_arms_share_seed()` likewise uncalled.
- **Impact:** a run started today would not seed anything and would record
  `configured_seed: null`, contradicting the seed-policy document.
- **Blocks approval?** No (no run authorized), but must be wired before any run
  claiming seed `20261209`.
- **Remediation:** call `apply_seed()` at the start of the pilot/runner before
  model construction; write the returned report into the manifest; call
  `assert_arms_share_seed()` before a two-arm comparison.

### P2-3 — Conformance tests bypass `_base_report`

- **File:** `tests/test_phase145_producer_conformance.py:_base_results`.
- **Evidence:** the test hand-builds the report body instead of calling the
  production `_base_report()`.
- **Impact:** a regression in `_base_report` output would not be caught by the
  gate-conformance tests.
- **Blocks approval?** No.
- **Remediation:** add one test that drives `_base_report()` through
  `_persist_report()` and the gate.

### P2-4 — Gate-unchanged claim is not cryptographically verifiable

- **File:** `src/guardbound/trust/qualification_provenance.py` (untracked).
- **Evidence:** `git ls-files --error-unmatch` fails; no recorded hash in any
  prior audit artifact.
- **Impact:** a future audit cannot prove the gate was never modified.
- **Blocks approval?** No — mtime and the producer-only diff make tampering
  implausible.
- **Remediation:** record the gate's SHA-256 in each phase's evidence bundle.

### P3-1 — "CPU parity established" wording

- **File:** `docs/PHASE_145_…REPORT.md:433`.
- **Impact:** parity is a two-device relation; with one device it is undefined.
  Contradicted correctly by §13 and the final status block.
- **Remediation:** replace with "CPU repeatability verified; CPU/GPU parity not
  measured".

### P3-2 — Detached-provenance report keeps `overall: QUALIFIED`

- **File:** `scripts/cloud_model_qualification.py:attach_v2_evidence` detach path.
- **Impact:** a report with no signature still reads `QUALIFIED` in its
  `overall` field; the gate rejects it, but a human skimming the JSON could be
  misled.
- **Remediation:** when provenance is detached, also set a visible
  `overall_evidence_status: "UNQUALIFIED — provenance withheld"`.

---

## 14. Qualification Status

```text
NOT_QUALIFIED
```

Historical v1 remains `NOT_QUALIFIED`. Phase 145's synthetic conformance is not
real qualification. No real qualification probe has ever been run. This audit
does not change that.

---

## 15. R1 Readiness Assessment

```text
CONDITIONALLY READY
```

Unchanged from Phase 145. Blocking items remain:

1. No real qualification (`QUALIFIED` report from executed probes).
2. No provider credential provisioned.
3. Seed policy not wired into any execution path (newly identified, P2-2).
4. GPU unusable for acceleration (CPU-only torch build).
5. No spend envelope, by explicit owner decision.

---

## 16. Required Remediation (not implemented in this phase)

Ordered by what must be true before an R1 run:

1. **Wire the seed.** Call `apply_seed()` in the runner and record it. Wire
   `assert_arms_share_seed()` before arm comparison. (P2-2)
2. **State the trust model in the gate.** Document in
   `qualification_provenance.py` that a signature attests authorship, not
   execution, and that `probe_evidence` is an assertion. (P2-1, documentation half)
3. **Record the gate hash** in every phase's evidence bundle so unmodified-ness
   is provable. (P2-4)
4. **Add a gate test** driving the real `_base_report()` end-to-end. (P2-3)
5. **Optionally harden the synthetic boundary**: reject a declared synthetic
   `result_kind`, and bind each `probe_evidence` entry to a provider request id
   that also appears in the signed usage chain. (P2-1, code half)
6. **Fix the two wording/labelling items.** (P3-1, P3-2)

None of these is required to approve Phase 145 as an implementation. Items 1–3
should precede any real qualification run.

---

## 17. Explicit Authorization Boundary

This phase was read-only and offline. It did **not**:

- modify any source, test, config, dataset, checkpoint or report;
- install or upgrade any package;
- change PyTorch, CUDA, drivers or GPU configuration;
- access a credential or export a key;
- make a provider or API request;
- execute a qualification probe;
- generate qualification v4 evidence;
- run an attack, pilot or experiment;
- start Phase 147.

All adversarial fixtures were constructed in temporary directories under the
session scratchpad and used a synthetic Ed25519 key generated from a fixed
public seed in test code. No repository file was written.

The owner's decision not to impose an API-call or spend ceiling remains
documented in `docs/REPRODUCIBILITY_AND_SEED_POLICY.md` §7. That decision does
not authorize paid execution.

---

## Audit Final Response

```text
Phase 146 Status:
COMPLETE

Verdict:
PASS WITH NON-BLOCKING FINDINGS

Synthetic evidence:
Producer path: REJECTED
Unmodified gate: ACCEPTED

Producer integrity:
PASS

V4 gate:
UNCHANGED (behavioral; byte-for-byte NOT VERIFIED — file untracked)

Historical v1:
PRESERVED

CPU repeatability:
VERIFIED

CPU/GPU parity:
NOT VERIFIED

Tests:
2883 passed / 4 failed / 12 skipped

Qualification:
NOT_QUALIFIED

R1:
CONDITIONALLY READY

Report:
docs/PHASE_146_INDEPENDENT_QUALIFICATION_V2_AUDIT.md

Paid calls:
0

R1 experiments:
0
```

**Stopping here for review.** Findings were not fixed, no packages were
installed, no provider calls were made, and Phase 147 was not started.
