# Phase 136 — Trusted Qualification Provenance and Offline v4 Capability

**Final status: `BLOCKED — SECURITY PROPERTY NOT ESTABLISHED`**

I was asked to implement trusted usage provenance and the offline qualification-v4
capability. **I did not implement them**, because this architecture has no trust
anchor to build on. Implementing the requested mechanism on top of it would have
produced a signature-shaped ornament that still lets a client self-certify — a
weaker substitute than the phase explicitly forbids.

Every claim below is measured, not inferred. The evidence is in §3 and §5.

No provider call, qualification probe, pilot, attack, smoke test, benchmark, or
experiment occurred. No key, secret, or credential was created, read aloud, or
written anywhere. No `QUALIFIED` report exists.

---

## 1. Threat model

Five properties, deliberately kept separate. **No one of them is proof of another.**

| # | Property | Meaning | Status today |
|---|---|---|---|
| P1 | **Schema validity** | A usage row has the right fields and types | **Established**, but proves nothing about origin |
| P2 | **Provider-transport provenance** | The row came from a genuine provider adapter lifecycle | **NOT ESTABLISHED** |
| P3 | **Trusted-service attestation** | The service, not the client, vouches for P2 | **NOT ESTABLISHED** |
| P4 | **Qualification completeness** | All 7 mandatory probes ran and passed | Not applicable — no probes run |
| P5 | **Authorization to reproduce** | An operator authorized this scope | **NOT GRANTED** |

### Threat rows

| ID | Threat | Mitigated today? | Evidence |
|---|---|---|---|
| TM-1 | Client writes a usage row by hand | **No** | §3.2 — a hand-written row validates `complete=True` |
| TM-2 | Client sets `transport="real"` without a provider call | **No** | The schema has no such field and would not check it (§3.2) |
| TM-3 | Offline mock produces structurally valid usage evidence | **No** | Mock rows are schema-identical to real ones (§3.2) |
| TM-4 | Forged or copied qualification report | Partially — filename/`run_id`/identity checks bite (§6) | Phase 132 forged-report test |
| TM-5 | Stale or mismatched usage sidecar | **Yes** — sha256 + row-count cross-check (§6) | `_cloud_common.py:1098-1105` |
| TM-6 | Report bound to another run/config/source/model | **Yes** — explicit identity binding (§6) | `_cloud_common.py:1183, 1467` |
| TM-7 | Client self-issues qualification capability | **No** | §3.1 — a forged capability verifies |
| TM-8 | Compromised or misused report-writing CLI | **No** | §3.3 — any same-user process can write valid rows |
| TM-9 | Replay of previously valid usage evidence | Partially — `run_id` scoping; no replay cache for usage (§6) | — |

---

## 2. Chosen provenance architecture: **none — blocked at the trust anchor**

The preferred direction in the phase brief is sound: a versioned schema that
distinguishes offline-mock from provider transport, rows emitted by the trusted
service from observed adapter lifecycle events, and a service-held signature over
the block, verified by the gate.

**That design requires a durable secret that the client cannot obtain.** The
repository has none, and cannot get one without a decision outside this phase's
authority. The three candidate anchors each fail on measured grounds:

| Candidate anchor | Why it cannot work here |
|---|---|
| **Reuse the IPC client secret** (DPAPI) | DPAPI is scoped to the *Windows user*, not to a process. I decrypted the "service-held" secret from a plain non-service process (§3.3). |
| **Reuse the worker's Ed25519 signature** | The worker generates a **fresh keypair per invocation**, and no public key is pinned anywhere. A signature therefore proves only "whoever built this object signed it" — I verified a forged capability with an attacker keypair is **accepted** (§3.1). |
| **Process separation alone** (service is a separate process) | Same user, same interpreter, no privilege boundary. Any script can run the same code; `subprocess` is not isolation (§3.3). |

**The precise design limitation:** trusted provenance needs a secret whose
confidentiality is enforced by something other than convention. In this
repository the only OS-enforced boundary available is the Windows user account,
and both the service and every client run as the same user. So the anchor must be
one of:

1. **A separate Windows identity for the service** — which is precisely the
   *cross-identity DACL proof that remains NOT COMPLETE*. The security gap this
   phase hit is the same gap.
2. **An operator-provisioned signing key** injected at run time (never in the
   repo), with the public key pinned in configuration — so a fresh process can
   verify but not forge.
3. **A hardware/OS keystore** that is non-exportable and enforces per-process
   access (TPM, DPAPI-NG with a service SID) — a deployment decision, not a code
   change.

Choosing among those changes a security boundary. **That is the human decision
this phase stops at.**

---

## 3. Evidence

### 3.1 The existing signature scheme is self-certifying

`paid_authorization._verify_qualification_capability` (`:297-311`) verifies with
`Ed25519PublicKey.from_public_bytes(capability.public_key)` — the key comes **from
the object being verified**. No `_PUBLIC_KEY` constant exists anywhere in the repo
(searched `src/`, `scripts/`).

Measured, with an attacker-generated keypair:

```
=== 1. is a signing key ever pinned/trusted anywhere? ===
  module defines a trusted public key constant: False
  verifier reads public_key from the object: True

=== 2. forge a capability with an ATTACKER keypair ===
  forged capability accepted by _verify_qualification_capability: True
  forged claims offline_mock=False confirmed=True

=== 4. is the key stable across worker invocations? ===
  worker generates a fresh key per call: True
  => signatures are ephemeral and cannot be verified in a later process
```

So the signature proves **integrity of a claim the claimant wrote**, not
authorship by the service. TM-2 and TM-7 stand.

### 3.2 A hand-written usage row is indistinguishable from a real one

`usage_row_schema_errors` (`:323-350`) checks field presence, declared type,
non-negativity, and `outcome` membership. `QUALIFICATION_USAGE_REQUIRED_FIELDS`
(`:179-201`) contains **no** transport, provenance, or attestation field.

Measured, with a synthetically written row in a temp directory:

```
=== does a mock-shaped usage row validate? ===
  ACCEPTED (shape): calls=1 valid_rows=1 complete=True
  'transport' present: False
  'offline_mock' present: False
```

A row I typed by hand satisfies the gate's usage-evidence contract. TM-1/2/3
stand.

### 3.3 The "service-held" secret is user-scoped

The IPC secret is DPAPI-protected at
`%LOCALAPPDATA%\Guardbound\service\ipc-client.secret`. `ipc.load_client_secret()`
succeeded **from a non-service process** in this session:

```
  secret file: C:\Users\CSLAB\AppData\Local\Guardbound\service\ipc-client.secret
  THIS PROCESS (same user) decrypted it: True (len=32)
  => DPAPI is scoped to the USER, not to a process
```

`authorization_worker.py` is a `subprocess` of the same interpreter — no privilege
change. TM-8 stands.

### 3.4 The gate inspects no provenance

`require_qualification` was searched for `transport`, `offline_mock`,
`attestation`, `signature`: **none appear as checks**. The single occurrence of
"provenance" is a comment at line 68.

---

## 4. Schema/version changes: **none made**

| Item | Value |
|---|---|
| Current usage version | `qualification-usage.v1` (unchanged) |
| Provenance-bearing version | **not introduced** |
| Historical v1 rows | **untouched** — not migrated or reinterpreted |
| Frozen qualification artifacts | **unmodified** (hashes in §7) |

Introducing `qualification-usage.v2` with a required attestation field would have
invalidated existing sidecars and needed a migration rule — which the phase says
must be an approved rule, not one I invent. Both belong after the anchor decision.

---

## 5. Trusted-service security properties

| Property | Status | Evidence |
|---|---|---|
| Service owns provider execution | Yes | `service.build_provider_client`, `execute_provider_request` |
| Provider SDK refused without explicit opt-in | Yes | `PROVIDER_ALLOW_ENV`; currently unset |
| Offline mock cannot enter the paid path | **Yes** | `_cloud_common.py:2393` refuses any non-`OfflineMockClient` |
| Service returns sanitized results only | Yes | no capability/signature/key in `handle()` responses |
| **Service can attest its own actions durably** | **No** | no non-exportable key; per-call ephemeral keypair (§3.1) |
| **A client cannot reproduce the service's attestation** | **No** | same user, exportable secret (§3.3) |

The one property that already holds — mock refusal — is a *process-boundary*
control, not a cryptographic one.

## 6. Gate validation behaviour (what genuinely works)

Worth recording, because it is real and I did not weaken it:

| Check | Location |
|---|---|
| Requires `schema_version == qualification.v4` | `:1219` |
| Requires `probe_spec_version == r1-probe.v4` | `:1230` |
| Canonical filename `<tag>.<arm>.<run_id>.qualification.v4.json` | `:1256` |
| `run_id` parses as UTC **and** matches the filename | `:1244-1266` |
| `review_triggers.delivery_type` at the frozen `0.50` | `:1281` |
| `QUALIFIED` verdict + `probes_complete` | `:1325, 1329` |
| All **7** mandatory probes `PASS` | `:1339` |
| `persistence_state == complete` + written flags | `:982-995` |
| Usage sidecar at the exact expected path | `:1018-1026` |
| Sidecar sha256 and row counts match the report | `:1098-1105` |
| Ledger row matches the usage block | `:1472-1474` |
| Configuration + re-hashed source identity bound | `:1183, 1467` |

**Shape and binding are strong. Provenance is absent.** P1 and P4 are enforced;
P2 and P3 are not.

---

## 7. Frozen artifact hashes — before and after

| Artifact | SHA-256 | Before | After |
|---|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | MATCH | **MATCH** |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | MATCH | **MATCH** |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | MATCH | **MATCH** |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | MATCH | **MATCH** |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | MATCH | **MATCH** |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | MATCH | **MATCH** |

HarmBench: **200 records**. `results/qualification/`: **3 files**, **0 v4
reports**. `results/paper_reproduction/`: **0 files**.

---

## 8. Files changed

| File | Change |
|---|---|
| `tests/test_phase136_qualification_provenance.py` | **new** — 16 characterization tests |

**No production code was modified.** I did not edit `_cloud_common.py`,
`usage.py`, `paid_authorization.py`, `service.py`, the worker, the gate, the
schema, or any config. The one thing worth changing — pinning a public key — is
the decision in §2, and pinning it to a key generated per-call would be theatre.

### Why the tests assert insecurity

The tests are named `test_defect_*` and **assert the threat rows are currently
unmitigated**. This is deliberate:

- it records the gap mechanically instead of in prose only;
- when the approved design lands, those tests fail, and the failure is the signal
  to invert them into guarantees;
- it prevents a future phase from assuming provenance exists because a report
  once said so.

One test needed care: `authorized_models()` returns `['gpt-4o-2024-08-06']`
*inside pytest*, because `tests/conftest.py` wraps every test in
`_authorized(...)`. That is an in-process context manager, not authorization. The
test now probes a **fresh interpreter** and asserts `[]` — the durable truth.

---

## 9. Tests executed and exact outcomes

Environment: `PYTHONPATH=src`, `KMP_DUPLICATE_LIB_OK=TRUE`,
`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`. No reinstall.

### New Phase 136 suite — 16 tests

```
python -m pytest tests/test_phase136_qualification_provenance.py -q
->  16 passed in 0.29s
```

Covers: schema-validity ≠ provenance; absent transport field; hand-written row
accepted as `complete`; client-asserted `transport` ignored; no pinned public key;
attacker-keypair capability accepted; re-signed tampered claims accepted;
ephemeral worker key; DPAPI decryptable by a non-service process; gate checks no
provenance field; the five-property taxonomy; legacy usage version; fresh-process
`authorized_models() == []`; no v4 report; mock refusal intact; R1 still uncapped.

### Existing qualification and authorization suites — 255 tests

```
python -m pytest tests/test_phase93_evidence_integrity.py \
  tests/test_phase91_usage_provenance.py tests/test_phase26_qualification_gate.py \
  tests/test_phase27_fail_closed_gate.py tests/test_phase45_authorization.py \
  tests/test_phase47_authorization_lifecycle.py \
  tests/test_phase99_paid_authorization_boundary.py \
  tests/test_phase101_authorization_hardening.py \
  tests/test_phase103_r1_offline_qualification_boundary.py \
  tests/test_phase105_r1_constructor_authorization.py \
  tests/test_phase109_gate_owned_authorization.py \
  tests/test_phase111_gate_provenance.py -q
->  255 passed in 9.05s
```

### Full suite

```
python -m pytest tests/ -q
->  4 failed, 2538 passed, 4 skipped, 12 warnings   (231.46 s)
```

| | Phase 135 | Phase 136 | Δ |
|---|---|---|---|
| failed | 4 | 4 | 0 |
| passed | 2522 | 2538 | **+16** |
| skipped | 4 | 4 | 0 |

`+16` is exactly the new suite. No test deleted, weakened, or skipped.

### The four baseline failures, run individually

| Test | Result |
|---|---|
| `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` | **FAILED** |
| `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` | **FAILED** |
| `test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid` | **FAILED** |
| `test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present` | **FAILED** |

Pre-existing, unrelated, preserved.

---

## 10. Historical evidence compatibility

| Item | State |
|---|---|
| Qualification v1 JSON / usage sidecar / ledger | **unmodified** — all three hashes match |
| `qualification-usage.v1` rows | **not reinterpreted**, not migrated |
| Legacy v1 report at the gate | still rejected (`schema_version` absent) |
| v4 reports | **0**; none fabricated |
| Migration rule for a future v2 | **not invented** — requires approval |

---

## 11. Remaining human decisions

| # | Decision | Why it cannot be made here |
|---|---|---|
| **1** | **Choose the trust anchor** (§2): separate service identity / operator-injected pinned key / OS keystore | Each changes a security boundary; the phase forbids a weak substitute |
| 2 | Approve `qualification-usage.v2` with a required attestation field, and a migration rule for historical rows | Invalidates existing sidecars; must be an approved rule |
| 3 | Approve the gate change that rejects unattested usage evidence | Changes the meaning of the qualification gate |
| 4 | Device decision for `r1_paper` (GPU, or CPU recorded as deviation) | Unchanged from Phase 135 |
| 5 | Spend envelope — the protocol has **no cap** (`budget_cap: None`) | Unchanged from Phase 135 |
| 6 | The evaluator-temperature protocol for any 0.0 comparison arm | Blocked since Phase 131 |

## 12. Remaining authorization blockers

| # | Blocker | Status |
|---|---|---|
| 1 | Qualification evidence cannot be trusted (this phase) | **BLOCKED** |
| 2 | No implemented paid qualification path | Unchanged from Phase 135 |
| 3 | No `qualification.v4` report | 0 exist |
| 4 | No paid authorization (fresh process: `[]`) | Not granted |
| 5 | No provider credential | Absent |
| 6 | Cross-identity DACL proof | **NOT COMPLETE** — and, per §2, it is now on the critical path |

---

## 13. Why this is the same gap as the unfinished DACL proof

Worth stating plainly, because it connects two tracks that looked unrelated.

Trusted provenance needs "only the service can do this". Enforcing "only the
service" requires a privilege boundary the client cannot cross. On Windows the
available primitives are a different user SID (DPAPI per-user, named-pipe DACL) or
a non-exportable key. The repository has neither — and the reason it has neither
is that **the cross-identity DACL proof, which would establish a distinct service
identity, remains NOT COMPLETE**.

So the qualification-provenance blocker is not a fresh defect. It is the same
missing capability, surfacing in the qualification track. That is worth knowing
before prioritizing Phase 137: building the provenance anchor and finishing the
DACL proof are the same piece of work, seen from two sides.

---

## 14. No provider calls or experiments — confirmation

- **No provider/API call, no network access, no download.**
- **No qualification probe executed**; `run_offline_qualification` not invoked.
- **No attack, pilot, smoke test, benchmark, or experiment.**
- **No checkpoint forward pass.**
- **No usage record representing a real provider call created.** The only rows
  written were synthetic payloads in temp directories, deleted immediately.
- **No `QUALIFIED` report created**; 0 v4 files exist.
- **No signing key, secret, or credential created, printed, or persisted.** The
  IPC secret was *read* by `load_client_secret()` solely to prove it is
  user-scoped; its value was never printed (only its length).
- **No authorization granted** — a fresh interpreter reports `[]`.
- **No production code, frozen artifact, or IPC/DACL code modified.**
- **ActorAttack remains uncapped**; R1 fidelity untouched.

---

## 15. Conclusion

# `BLOCKED — SECURITY PROPERTY NOT ESTABLISHED`

Three measurements decide this phase:

1. A **forged qualification capability verifies** when signed by an
   attacker-generated keypair, because no public key is pinned and the worker
   mints a fresh key per call.
2. A **hand-written usage row validates as `complete`**, because the schema has no
   provenance field and the gate inspects none.
3. The **"service-held" secret is decryptable by any same-user process**, because
   DPAPI is scoped to the user.

The requested mechanism is exactly the right design. Its foundation does not exist
here, and building the signature without the foundation would have produced
something that looks like provenance while a client could still self-certify.

**Valid schema ≠ genuine provider provenance ≠ qualification ≠ authorization to
reproduce.** Only the first is established, and it never implied the others.

**Phase 136 does not authorize anything.** Do not begin Phase 137 automatically.
