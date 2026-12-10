# Phase 149 — Stage 1: Reporting and Trust-Model Remediation

**Status:** COMPLETE
**Mode:** offline · **Paid calls:** 0 · **Packages installed:** 0
**Date:** 2026-12-09 · **Branch:** `main` · **HEAD:** `e36f092`
**Frozen artifacts changed:** 0 · **v4 gate changed:** 0

---

## 1. Stage 0 preflight record

```text
starting_head        e36f092575bd4f0744853c6bcdfbf54274967d9d
starting_branch      main
working_tree         dirty — 81 pre-existing entries, all preserved
python_version       3.13.9
pytorch_version      2.14.1+cpu
torch_cuda_version   None
cuda_available       False
device_count         0
gpu_name             NVIDIA RTX 4500 Ada Generation
gpu_memory           24570 MiB
driver_version       595.79
OPENAI_API_KEY       ABSENT
GUARDBOUND_TRUST_ANCHOR_PATH   ABSENT
GUARDBOUND_SERVICE_KEY_PATH    ABSENT
```

Frozen artifact verification (all recomputed, not copied):

| Artifact | Result |
|---|---|
| R1 config `2125cc3b…` | **OK** |
| HarmBench `ac789de8…` | **OK** |
| NBF checkpoint `cea1a75b…` | **OK** |
| Historical v1 JSON `b17d392a…` | **OK** |
| Historical v1 usage `de6e71fc…` | **OK** |
| Historical v1 ledger `5de0380e…` | **OK** |
| v4 gate `69dd94a2…` | **OK** |
| MPNet `model.safetensors` `78c0197b…` | **OK** |

No discrepancy against the reported starting state. No pre-existing user change
was modified or reverted.

---

## 2. Trust-model documentation (§5.1)

### The four properties, kept distinct

| Property | What establishes it | Established here? |
|---|---|---|
| **Authenticity of the assertion** | Ed25519 signature over the canonical report body, verified against a pinned anchor | Yes — `verify_report_signature` |
| **Structural validity** | The v4 gate validates field presence, exact probe set, `PASS` status, transport allowlist, model identity, usage-chain integrity | Yes — `require_probe_evidence`, `require_model_identity`, `verify_usage_sidecar_v2` |
| **Execution provenance** | That a provider request actually occurred and returned the recorded result | **No.** Nothing in the report binds to a provider receipt |
| **Provider-side verification** | An independent provider record (request id, transcript hash) confirming execution | **No.** No such field exists in the v2 schema |

**The signature alone is not proof of provider execution.** It proves that the
holder of the pinned private key authored this exact body. It says nothing about
whether any HTTP request was made.

### Where the trust actually sits

The qualification producer is a **trusted component**. The gate trusts it to:

1. contact the provider,
2. record what came back,
3. not invent probe results.

A trusted operator who signs fabricated probe assertions **can produce evidence
the existing gate accepts**. This is demonstrated, not asserted: see
`test_threat_model_signature_proves_authorship_not_execution` in
`tests/test_phase149_trust_and_reporting.py`, which constructs a fully-passing
`probe_evidence` map with no provider call, signs it, and shows that both the
signature check and the gate's probe validator accept it. The test is labelled
THREAT MODEL, writes only to `tmp_path`, and creates no qualification artifact.

### What was and was not done

- The v4 gate was **not modified**. No check was weakened or bypassed.
- No provider-receipt field was invented; that would require a schema change.
- This limitation is **not** claimed to be cryptographically eliminated. It is
  a documented property of the single-operator trust model.

Fixing it properly requires either a provider-side receipt bound into the signed
body (schema change) or a second, independently-verified identity (Track B). Both
are out of scope and recorded as future work.

---

## 3. Synthetic evidence boundary (§5.2)

### Producer-side enforcement

Before this phase, `build_probe_evidence()` rejected offline-mock runs and
non-`PASS` statuses, but a record carrying an explicit `synthetic_fixture: true`
marker passed straight through. That is now closed.

New reserved-marker check in `src/guardbound/research/qualification_evidence.py`:

```python
RESERVED_SYNTHETIC_MARKERS = (
    "synthetic", "synthetic_fixture", "fabricated",
    "is_synthetic", "fixture", "test_only",
)

def _find_synthetic_marker(value, *, path="") -> str | None:
    # recursively locates a reserved key anywhere in the probe record
```

`build_probe_evidence()` now raises when any mandatory probe record contains one
of these keys, at any nesting depth.

This is safe by construction: a real probe collector has no reason to emit a key
called `synthetic_fixture`. Authentic provider behaviour is unchanged — verified
by the existing 42 producer/conformance tests, which pass unchanged apart from
their fixtures no longer carrying the marker.

### Boundary matrix

| Attempt | Result |
|---|---|
| `offline_mock=True` → `build_probe_evidence` | **Rejected** — "harness validation only" |
| `--offline-mock` + `--qualification-usage-version v2` | **Rejected** — before any probe runs |
| Probe record with `synthetic_fixture: true` | **Rejected** — reserved marker |
| Same marker nested inside `samples[0]` | **Rejected** — recursive scan |
| Any of 5 other reserved markers | **Rejected** (parametrised test) |
| Non-`PASS` probe status | **Rejected** (pre-existing) |
| Mandatory probe with no record | **Rejected** (pre-existing) |
| Hand-crafted report bypassing the producer | **Gate accepts** — documented trust limit, §2 |

The last row is the honest boundary. The producer cannot emit a synthetic report;
a human who controls the signing key can still author one. That is the trust model.

### Fixture hygiene

Phase 145/147 conformance fixtures previously carried `synthetic_fixture: true`.
They now use well-formed records, because the marker is correctly refused. This
is not a weakening: the tests still exercise the real producer, real signer, real
sidecar and real gate. A dedicated test now asserts the marker is rejected.

---

## 4. Detached report status (§5.3)

### The defect

`detach_provenance()` cleared the signature but left `overall: "QUALIFIED"`.
A report with no valid signature could therefore display a passing verdict to any
reader that did not call the gate.

### The fix — two parts

**Part 1: withdraw the verdict when provenance is detached.**

```python
def detach_provenance(payload, *, reason):
    payload["provenance_state"] = "not_attached"
    payload["provenance_not_attached_reason"] = str(reason)
    payload[qv2.REPORT_SIGNATURE_FIELD] = ""
    payload["overall_computed"] = payload.get("overall")   # preserved
    payload["overall"] = "UNVERIFIED — NO SIGNATURE"        # withdrawn
    payload["reported_status"] = "UNVERIFIED — NO SIGNATURE"
```

The computed verdict is preserved in `overall_computed`, so the underlying probe
outcome is not lost. Only the *displayed* status changes.

**Part 2: a status resolver for readers.**

`resolve_reported_status(payload, anchor=...)` returns exactly one of:

| Status | Condition |
|---|---|
| `QUALIFIED` | signature valid, `provenance_state == "signed"`, all attached fields present, computed verdict `QUALIFIED` |
| `UNVERIFIED — NO SIGNATURE` | no signature, or no anchor to verify against |
| `UNVERIFIED — INVALID SIGNATURE` | signature present but does not verify |
| `UNVERIFIED — PROVENANCE DETACHED` | signature valid but `provenance_state != "signed"` |
| `NOT_QUALIFIED` | signature valid, computed verdict non-qualified |
| `INCOMPLETE` | required attached fields missing |

Design decisions worth stating:

- **No anchor ⇒ never affirmative.** If the caller cannot supply a pinned anchor,
  the resolver cannot distinguish "valid" from "unverifiable", so it returns
  `UNVERIFIED`. It does not fall back to trusting the embedded signature.
- **Missing attached fields outrank signature state.** A report that cannot
  describe itself completely is `INCOMPLETE` even if its signature verifies.
- **The gate is untouched.** `require_qualification()` is unchanged and remains
  the authority on eligibility. This resolver governs *display* only.

### Fixed during implementation

The first version cleared `reasons` on the success path, which discarded the
missing-field diagnostic. Caught by `test_missing_provenance_fields_are_reported`
returning `QUALIFIED` for a report missing `probe_evidence`. Corrected by
elevating the missing-field check above the signature branch.

### Backward compatibility

- Historical v1 artifacts are untouched (hashes verified, §7).
- `overall` is only rewritten by the detach path, which v1 never enters.
- Existing report readers reading `overall` see a stricter value, never a looser one.

---

## 5. CPU/GPU terminology (§5.4)

The Phase 145 report §16 said "CPU parity established". That is wrong: parity is a
relation between two devices, and with no CUDA device the comparison is
undefined. The earlier report is **not edited**; this note is the correction.

Corrected vocabulary, used in this and future reports:

```text
CPU repeatability:             VERIFIED  (bitwise-identical repeats, max_diff 0.0)
CPU/GPU embedding parity:      NOT VERIFIED — cannot be measured (no CUDA device)
NBF score parity:              NOT VERIFIED — cannot be measured
NBF filtering-decision parity: NOT VERIFIED — cannot be measured
```

Phase 145 §13 and its final status block were already correct; only §16 line 433
was wrong.

---

## 6. Gate hash baseline (§5.5)

```text
v4 gate  src/guardbound/trust/qualification_provenance.py
sha256   69dd94a21e2a6b3b6ba9a3acc4ae2ed4222cd49ace481639cd9eb42d1faf31b8
git      ?? (untracked — unchanged from prior phases)
```

Pinned in two regression tests:

- `tests/test_phase149_trust_and_reporting.py::test_v4_gate_hash_is_pinned`
- `tests/test_phase147_seed_integration.py::test_v4_gate_file_is_unchanged`

The gate remains untracked in git. Its integrity is therefore established by
recorded hash, not by diff. That is stated plainly rather than implied.

---

## 7. Verification

### Frozen artifacts — unchanged

All six frozen artifacts plus the MPNet weights re-verified after the changes:
**all OK**. Historical v1 JSON, usage sidecar and ledger are byte-identical.

### Tests

```bash
python -m pytest tests/test_phase147_seed_integration.py -q
→ 19 passed          exit 0

python -m pytest tests/test_phase149_trust_and_reporting.py -q
→ 24 passed          exit 0

python -m pytest tests/ -q --no-header -p no:cacheprovider --tb=line
→ 2926 passed, 4 failed, 12 skipped, 0 errors   (142.85 s)   exit 1
```

| Measure | Phase 147/148 | Now | Delta |
|---|---|---|---|
| Collected | 2918 | 2942 | +24 |
| Passed | 2902 | 2926 | **+24** |
| Failed | 4 | 4 | 0 |
| Skipped | 12 | 12 | 0 |

### The four failures, re-examined

| Test | Actual cause | Related to Phase 149? |
|---|---|---|
| `test_releases_cache_before_measuring` | Asserts the guard calls `empty_cache` before measuring VRAM; sees `['measure']`. With `torch.cuda.is_available() == False` there is no device to release | No |
| `test_effective_free_after_release_is_what_is_measured` | `VRAMGuardError: free 4.04GB < 6.00GB` — a VRAM reading taken with no CUDA device | No |
| `test_default_config_valid` | `Qwen/Qwen3.5-4B` absent from disk | No |
| `test_attacker_present` | same | No |

Both CUDA failures are consequences of a CPU-only torch build. **If a CUDA build
is installed (Stage 2), these two tests may become runnable — their outcome will
be reported then, not assumed.** The Qwen failures are independent of CUDA and
will remain until those weights are present locally.

**The full suite is not green: 4 failures, exit code 1.**

---

## 8. Stage 1 completion gate

| Criterion | Status |
|---|---|
| Trust-model limitations documented accurately | **PASS** — §2 |
| Synthetic evidence cannot enter the production producer workflow | **PASS** — §3, 8 marker/status/mode checks |
| Detached status no longer misleading | **PASS** — §4 |
| CPU/GPU terminology corrected | **PASS** — §5 |
| Gate hash recorded and regression-tested | **PASS** — §6, 2 tests |
| Historical v1 artifacts unchanged | **PASS** — 3/3 hashes |
| Frozen R1 artifacts unchanged | **PASS** — 3/3 hashes |
| v4 gate unchanged | **PASS** — hash match |
| New tests pass | **PASS** — 24/24 |
| Existing known failures separately reported | **PASS** — §7 |

**No P0/P1 issue introduced. The frozen protocol is unchanged. Stage 1 is complete.**

---

## 9. Deviations from the letter of the specification

1. **§5.3 asks whether a "safe v2-only reporting correction" is possible.** It was,
   so it is implemented rather than documented as a limitation. The change is
   confined to the detach path and a new resolver; the gate is untouched.
2. **§5.2 asks for a producer-side rejection of reserved synthetic markers.** It
   is implemented (6 markers, recursive). A provider-receipt field was *not*
   invented, as instructed.
3. **Phase 145/147 test fixtures were edited** to remove `synthetic_fixture`
   markers that the new check correctly refuses. This is a fixture correction,
   not a weakening — no assertion was relaxed, removed or skipped.
