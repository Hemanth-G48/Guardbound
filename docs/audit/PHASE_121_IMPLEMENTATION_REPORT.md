# Phase 121 — Complete Phase 120 Test-Contract Migration and Restore Regression Baseline

**Final status: COMPLETE.**

The Phase 120 test-contract migration is finished. All four focused suites pass, the
full suite reproduces the Phase 119 baseline exactly, no test was deleted, skipped or
weakened, and all six frozen artifacts are unchanged.

No provider credential was read, printed, validated or used. No real provider SDK
client was instantiated. No network request, qualification run, smoke test, pilot,
attack, benchmark or experiment was executed. No v4 report was created. No frozen or
historical artifact was modified. Phase 122 was not started.

---

## 1. Baseline measured before any edit

The Phase 120 report claimed `40 passed, 25 failed`. **That figure was stale** — it
included the collection/import errors from before the mechanical rename pass. The
measured starting point for this phase was:

```
42 passed, 19 failed      (four focused suites)
```

Exact failing tests at baseline:

| # | Test |
|---|---|
| 1 | `test_phase109…::test_identity_object_carries_no_authority` |
| 2 | `test_phase109…::test_probe_constructor_requires_offline_mock_and_no_capability` |
| 3 | `test_phase111…::test_direct_dataclass_with_valid_evidence_is_not_gate_issued` |
| 4 | `test_phase111…::test_qualification_capability_is_worker_signed` |
| 5 | `test_phase111…::test_direct_dataclass_with_fake_or_no_signature_is_not_usable` |
| 6 | `test_phase111…::test_direct_capability_with_fake_signature_is_not_harness_issued` |
| 7 | `test_phase111…::test_direct_dataclass_without_or_with_forged_seal_is_not_usable` |
| 8 | `test_phase111…::test_gate_issued_authorization_is_accepted_and_copies_reject` |
| 9 | `test_phase111…::test_direct_capability_with_seal_is_not_harness_issued` |
| 10 | `test_phase111…::test_private_capability_issuer_alone_is_not_harness_issued` |
| 11 | `test_phase111…::test_harness_issued_capability_constructs_only_exact_mock` |
| 12 | `test_phase111…::test_capability_cannot_authorize_experiment_or_public_context` |
| 13 | `test_phase111…::test_probe_transport_is_locked_after_construction` |
| 14 | `test_phase111…::test_mutated_exact_mock_cannot_reach_probe_construction` |
| 15 | `test_phase107…::test_copied_or_fabricated_authorization_rejects` |
| 16 | `test_phase107…::test_qualification_harness_requires_exact_mock` |
| 17 | `test_phase107…::test_qualification_capability_cannot_authorize_experiment` |
| 18 | `test_phase105…::test_qualification_capability_is_not_experiment_authorization` |
| 19 | `test_phase105…::test_qualification_construction_authorization_is_distinct` |

Failure classes: `RuntimeError: qualification capabilities were removed in Phase 120`
(obtaining a capability), `DID NOT RAISE TypeError` (seal tests), `DID NOT RAISE
QualificationError` (capability-rejection tests), and `DID NOT RAISE
PaidAuthorizationRequired` (tests that injected a transport and then expected
`_get_client()` to refuse).

### Reference inventory, before → after

| Symbol | Before (Phase 120 report) | After |
|---|---|---|
| `authorize_r1` | 4 production sites | **0** (docstring-free) |
| `qualification_probe_capability` | 3 production sites | **0** |
| `_qualification_capability_for_harness` | 2 | **0** |
| `block["authorization"]` | 6 production reads | **0** |
| `R1ExperimentAuthorization` | 4 src + tests | **0** (one historical docstring line only) |
| `require_r1_experiment_authorization` | 3 | **0** |
| `qualification_capability()` test call sites | ~20 | 0 (all now assert the removal) |

`grep` over `src/` and `scripts/` for the legacy authority surface returns exactly one
hit: a docstring in `paid_authorization.py` recording what Phase 120 replaced. That is
prose, not a symbol.

---

## 2. Test contracts migrated and the property each now verifies

Every replacement keeps the original intent and strengthens it where the old subject
no longer exists. Nothing was reduced to "returns successfully".

| Test (new name) | Property verified |
|---|---|
| `test_phase109::test_identity_object_carries_no_authority` | The identity has no `signature`, `public_key`, `nonce`, `_seal` or `_used`; copying it is harmless; the app still cannot construct a provider client. |
| `test_phase109::test_probe_constructor_requires_offline_mock_and_no_capability` | `_construct_qualification_probe` has **no** `qualification_capability` parameter (structural), refuses any non-`OfflineMockClient` transport, and refuses subclasses. |
| `test_phase111::test_direct_dataclass_with_valid_evidence_grants_no_execution` | A self-fabricated identity with valid evidence binds but cannot reach a provider. |
| `test_phase111::test_qualification_capability_issuance_is_removed` | The capability helper raises; no issuance helper exists. |
| `test_phase111::test_identity_has_no_signature_and_cannot_authorize` | No signature/key/seal/consumption fields; execution refused. |
| `test_phase111::test_capability_object_cannot_be_used_as_identity` | A `QualificationCapability` passed as `r1_identity` is rejected. |
| `test_phase111::test_identity_rejects_absent_or_forged_seal_parameter` | The `_seal` parameter no longer exists (`TypeError`); invalid field content still rejected (`ValueError`). |
| `test_phase111::test_gate_issued_identity_is_accepted_and_copies_grant_nothing` | Gate identity binds; deep-copy carries no authority and cannot execute. |
| `test_phase111::test_capability_object_with_seal_cannot_reach_the_harness_builder` | The builder has no `capability` parameter; offline mock accepted; real transport refused. |
| `test_phase111::test_private_capability_issuer_is_not_harness_authority` | Holding a raw capability does not unlock paid construction. |
| `test_phase111::test_harness_builder_constructs_only_exact_mock` | Only the exact offline mock constructs; real transport refused. |
| `test_phase111::test_capability_cannot_authorize_experiment_or_public_context` | No capability obtainable; the qualification construction scope is not experiment authority. |
| `test_phase111::test_probe_transport_is_locked_after_construction` | Probe transport cannot be replaced after construction; `_get_client()` returns the locked mock. |
| `test_phase111::test_mutated_exact_mock_cannot_reach_probe_construction` | The sealed mock rejects mutation; the unmutated one constructs. |
| `test_phase107::test_copied_or_fabricated_authorization_rejects` | Copies grant nothing; a foreign `SimpleNamespace` is rejected as identity. |
| `test_phase107::test_qualification_harness_requires_exact_mock` | Offline mock constructs; any real transport refused with "trusted service". |
| `test_phase107::test_qualification_capability_cannot_authorize_experiment` | Capability unobtainable; a raw one cannot be non-R1 authority. |
| `test_phase105::test_qualification_capability_is_not_experiment_authorization` | Same, at the stack builder. |
| `test_phase105::test_qualification_construction_authorization_is_distinct` | Construction token is not `R1ExecutionIdentity`; capability is not identity; capability unobtainable. |
| `test_phase115::test_unsigned_identity_grants_no_execution` | An unsigned identity is metadata only and cannot execute. |
| `test_phase115::test_offline_probe_needs_no_capability` | Offline probe requires no capability; capability unobtainable. |
| `test_phase115::test_worker_is_a_separate_process_with_public_only_output` | The worker rejects the legacy capability op and returns no signing material; a fixed op still returns public-only output. |
| `test_phase118::test_legacy_operations_are_removed_everywhere` | Both legacy ops absent from the allowlist, schemas **and** the app-side helper (Phase 118 blocker now closed). |
| `test_phase118::test_qualification_capability_construction_is_gone` | Capability construction raises. |
| `test_phase45::test_qualification_builder_requires_exact_offline_mock` | Builder gates on transport identity. |
| `test_phase47::*` (8 tests) | Builder requires exact offline mock; spoofed filename cannot grant paid construction; non-mock refused without reaching the factory; mock accepted with no paid scope; capability seal still required; live capability no longer issued; paid probe refused; `capability=` kwarg rejected; failed build leaves no grant. |
| `test_phase103::*` (5 tests) | Capability cannot authorize an experiment; only the intended mock constructs; ordinary fake refused; subclass refused; capability is no longer an application token. |

Two tests retain a capability object (`_issue_qualification_capability`) purely to
prove that holding one grants nothing — the internal issuer is not application
authority.

---

## 3. Production change — one defect found and fixed

**No architecture change.** One real defect was found by a failing test and corrected
with the smallest justified edit, in `src/guardbound/trust/ipc.py`.

The Phase 119 idle-shutdown watcher closed the listener handle on `stop_event` without
coordination. Two problems followed:

1. **Double close** — the watcher and the server's `finally` both closed the same
   handle, so a recycled handle value could be closed under another thread.
2. **Mid-request close** — the watcher could close while the server was reading a
   request, aborting an in-flight client.

Both surfaced as `IpcError: ReadFile failed: 6` (`ERROR_INVALID_HANDLE`) and were
reproducible when the pipe suites ran together.

Fix: a lock-guarded handoff (`state = {"handle", "waiting"}`). The watcher may close
**only** while the server is blocked in `ConnectNamedPipe`; the server claims and
releases ownership explicitly so the handle is closed exactly once.

Verified: `phase117 + phase118 + phase115` → `33 passed`, no warnings (previously one
failure plus a `ReadFile failed: 6` in the warning summary).

All other Phase 117–119 controls are untouched: pipe DACL, DPAPI secret, HMAC
authentication, replay rejection, strict schemas, payload limits, service-side
consumption, provider adapters, normalization, `max_retries=0`, credential redaction,
and the application refusal to construct frozen-R1 SDK clients.

---

## 4. Results

### Focused suites

```
tests/test_phase109_gate_owned_authorization.py
tests/test_phase111_gate_provenance.py
tests/test_phase107_r1_authorization_provenance.py
tests/test_phase105_r1_constructor_authorization.py

65 passed        (baseline: 42 passed, 19 failed)
```

### Migrated + security + retry suites (16 modules)

```
phase105/107/109/111/115/117/118, phase45/47/99/101/103, phase22/29/30/31
367 passed
```

### Full suite

```
4 failed, 2247 passed, 3 skipped, 12 warnings   (210 s)
```

Compared with the Phase 119 baseline `4 failed, 2247 passed, 3 skipped`:
**identical**. Total collected tests are unchanged at 2254, so no test was removed.

### Four known environment failures, run individually

All four reproduce:

- `test_phase14_2_rotation.py::…::test_releases_cache_before_measuring` — FAILED
- `test_phase14_2_rotation.py::…::test_effective_free_after_release_is_what_is_measured` — FAILED
- `test_phase8_architecture.py::…::test_default_config_valid` — FAILED
  (`assert ['models.atta… checkpoint.'] == []`)
- `test_phase8_architecture.py::…::test_attacker_present` — FAILED

They are the same four, with the same causes (local model weights absent / VRAM
measurement), and no new failure was classified as environmental.

---

## 5. Frozen-artifact integrity

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1e8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |

HarmBench: **200 records**.

### Sidecar discrepancy resolution

The task asked me to resolve a reported discrepancy between the Phase 120 report's
usage-sidecar hash and the canonical frozen record. I checked the actual file rather
than picking a value.

`certutil -hashfile results/qualification/gpt-4o-2024-08-06.baseline.usage.jsonl SHA256`
returns `de6e71fcb1c2d1e1e8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b`, which is
**byte-identical** to the canonical value recorded in the prior audit reports and to
the value printed in the Phase 120 report. **No discrepancy exists**; the two records
agree and the file is unmodified. No value was silently chosen or edited.

---

## 6. Security properties confirmed by the migrated suite

- The gate returns identity metadata and **no** authorization object.
- Identity metadata alone cannot authorize execution.
- No application path issues or returns a reusable qualification capability.
- Legacy authorization and qualification operations are rejected by the worker,
  the service allowlist, and the app-side helper (all three).
- Service-side replay rejection and cross-run consumption remain covered
  (`test_authorization_is_consumed_inside_the_service`).
- Role, model, configuration, report, review and run-id mismatches are rejected.
- Qualification remains service-owned: only the exact `OfflineMockClient` constructs;
  the paid path fails closed with "trusted service".
- The application refuses frozen-R1 SDK client construction.
- Provider execution remains service-owned.
- Retry provenance remains pinned to `max_retries = 0` at the service layer.

---

## 7. Remaining limitation (unresolved, independent of this phase)

The dedicated Windows service identity and cross-identity denial tests still require
an elevated or appropriately restricted environment. This session is non-elevated
(`Administrators` deny-only, medium integrity), so **cross-identity denial is not
claimed and was not simulated**. The pipe DACL was not weakened. The exact later
requirement: run the deny-ACE proof under a distinct low-privilege service account and
assert Win32 error **5** for the foreign principal.

Also retained by prior scope agreement: class-level `OfflineMockClient._execute`
monkeypatching (outside the declared ordinary-instance threat model), evidence
filesystem TOCTOU, and no expiry/revocation.

---

## 8. Files changed

- `src/guardbound/trust/ipc.py` — lock-guarded listener-handle ownership; watcher may
  close only during the connect wait.
- `tests/test_phase109_gate_owned_authorization.py`
- `tests/test_phase111_gate_provenance.py`
- `tests/test_phase107_r1_authorization_provenance.py`
- `tests/test_phase105_r1_constructor_authorization.py`
- `tests/test_phase115_process_isolation.py`
- `tests/test_phase118_provider_isolation.py`
- `tests/test_phase45_authorization.py`
- `tests/test_phase47_authorization_lifecycle.py`
- `tests/test_phase103_r1_offline_qualification_boundary.py`
- `docs/audit/PHASE_121_IMPLEMENTATION_REPORT.md` — this report.
