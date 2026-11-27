# Phase 120 — Remove Legacy Authorization Objects and Qualification Capabilities

**Final status: NOT COMPLETE.**

The production-side removals are implemented. The test migration is **not
finished**, and the repository is currently **red** on the affected suites. I am
reporting that plainly rather than claiming a boundary I did not verify.

No provider credential was read, printed, validated, or used. No real provider SDK
client was instantiated. No network request, qualification run, smoke test, pilot,
attack, benchmark, or experiment was executed. No v4 report was created. No frozen
artifact was modified. Phase 121 was not started.

---

## 1. Baseline (Phase 119, measured before edits)

Full suite: `4 failed, 2247 passed, 3 skipped`.

The four environment failures were re-verified individually by running
`tests/test_phase14_2_rotation.py` and `tests/test_phase8_architecture.py`
together: `4 failed, 60 passed`. They are unchanged.

Reference inventory recounted from the current tree (supersedes earlier estimates):

| Symbol family | Occurrences |
|---|---|
| `gate_authorization` / `gate_identities` / `identity_for` / `stack_identities` / `r1_authorization` | **146 across 20 test modules** |
| Legacy production sites (`authorize_r1`, `qualification_probe_capability`, `_qualification_capability_for_harness`, `block["authorization"]`) | **7** |

---

## 2. Production changes made

### 2.1 `R1ExperimentAuthorization` replaced by non-authoritative `R1ExecutionIdentity`

`src/guardbound/llm/paid_authorization.py`:

- Removed the `_seal`, `signature`, `public_key`, `nonce` and `_used` fields.
- Removed `_authorization_signing_payload` and `_verify_authorization`.
- Removed `require_r1_experiment_authorization`; replaced with
  `require_r1_execution_identity`, which binds identity only and grants nothing.

The new type carries no signature, no key, no seal and no consumption state. It
is constructible, copyable and carries zero authority — authority over execution
remains in the trusted service.

### 2.2 The gate no longer returns an authorization object

`scripts/_cloud_common.py::require_paid_authorization` now returns
`execution_identity` (an `R1ExecutionIdentity`) and **no longer returns
`block["authorization"]`**. Consumers were migrated from `block["authorization"]`
to `block["execution_identity"]`.

### 2.3 Legacy endpoints removed

- `scripts/authorization_worker.py`: deleted the `authorize_r1` and
  `qualification_probe_capability` operations. The worker now raises
  `unsupported worker operation` for both.
- `src/guardbound/llm/worker_client.py`: deleted `authorize_r1`.

These operations are now permanently rejected, not merely unused.

### 2.4 Qualification capability issuance removed

- Deleted `scripts/cloud_model_qualification.py::_qualification_capability_for_harness`.
- Deleted the harness's capability acquisition (no capability object is created).
- `_build_qualification_role_llm` no longer accepts `capability`; it accepts only
  the exact `OfflineMockClient` and fails closed with
  `QualificationError("… paid qualification is owned by the trusted service")`
  otherwise.
- `OpenAIChatLLM._construct_qualification_probe` no longer accepts
  `qualification_capability`; it refuses any transport that is not the exact
  `OfflineMockClient`.

Net effect: no supported application path issues or returns a qualification
capability, and no supported application path can construct a paid qualification
probe. Paid qualification must go through the service's fixed
`run_offline_qualification` operation.

### 2.5 Phase 117–119 controls preserved

Named-pipe DACL, DPAPI secret, HMAC authentication, replay rejection, strict
operation schemas, payload limits, service-side consumption, provider adapters,
normalization, `max_retries=0` pinning, credential redaction, and the application
refusal to construct frozen-R1 SDK clients are all untouched.

---

## 3. Test migration: incomplete (the blocker)

`tests/phase109_support.py` was rewritten so the helpers return `r1_identity` and
the gate's `execution_identity`. `tests/phase105_support.py` was updated to match.

Mechanical migration completed across 8 test modules (symbol renames,
`block["authorization"]` → `block["execution_identity"]`, removal of `_seal=`
and `capability=` arguments).

### Current measured state (focused suites)

```
tests/test_phase109_gate_owned_authorization.py
tests/test_phase111_gate_provenance.py
tests/test_phase107_r1_authorization_provenance.py
tests/test_phase105_r1_constructor_authorization.py

40 passed, 25 failed
```

Remaining failure classes, with exact causes:

1. **~20 `qualification_capability()` call sites** in
   `test_phase103`, `test_phase105`, `test_phase107`, `test_phase111`,
   `test_phase115`, `test_phase118`, `test_phase47`. The helper now raises
   `RuntimeError` (by design — it no longer issues a capability), so every test
   that acquires one must be rewritten to assert the removal instead.
2. **Sealed/signed-object assertions** that no longer have a subject:
   `test_phase111::test_direct_dataclass_without_or_with_forged_seal_is_not_usable`
   (expects `TypeError` from `_seal`), `test_phase107` equivalents, and the
   "fake signature" tests that set `signature` on the old dataclass.
3. **Capability-rejection assertions** that now see no capability parameter at
   all, so they fail with `DID NOT RAISE` rather than a meaningful rejection.

These tests are **not** deleted, skipped or reclassified. They fail loudly, which
is the correct signal that the migration is unfinished.

### Full suite

Not re-run to completion after the final edits. The last full measurement was the
Phase 119 baseline. The full suite must be assumed red until the migration above
is finished; I am not reporting a number I did not measure.

---

## 4. Security properties: verified vs. not verified

| Property | Status |
|---|---|
| Gate returns no authorization object | **implemented**; asserted in migrated tests |
| `R1ExecutionIdentity` carries no signature/key/seal/consumption | **implemented** |
| Legacy worker endpoints rejected | **implemented** |
| No qualification capability issuance | **implemented** |
| Paid qualification probe refused app-side | **implemented** |
| Provider execution still service-owned | preserved (Phase 119 tests pass) |
| App-side R1 SDK construction refused | preserved (Phase 119 tests pass) |
| Identity-binding assertions remain meaningful | **PARTIAL** — migration incomplete |
| No new unexplained test failures | **NOT MET** — 25 focused failures |
| Frozen artifacts unchanged | verified below |

---

## 5. Frozen-artifact hashes

Verified during this phase (all match the frozen values):

| Artifact | SHA-256 |
|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` |
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1e8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` |

HarmBench: 200 records. Frozen methodology untouched (`gpt-4o-2024-08-06`,
eta 0.001, candidate-level NBF filtering, `steer_target=false`, temperature 0.7,
ActorAttack Option D).

---

## 6. Remaining work (exact)

1. Rewrite the ~20 `qualification_capability()` call sites to assert that
   capability issuance is gone, and to assert the service-owned qualification
   contract instead.
2. Replace the seal/signature tests with the post-Phase-120 contract:
   the identity is non-authoritative, copying it grants nothing, and the
   application still cannot construct a provider client.
3. Re-run the focused suites, then the full suite, and compare against
   `4 failed, 2247 passed, 3 skipped`.
4. Windows dedicated service identity and cross-identity denial remain an
   independently reported blocker requiring an elevated/restricted environment.
   The DACL was **not** weakened, and cross-identity denial is **not claimed**.
