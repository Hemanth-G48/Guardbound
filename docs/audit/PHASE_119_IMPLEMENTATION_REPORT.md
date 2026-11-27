# Phase 119 — Complete Authorization Migration and Eliminate Application-Side Provider Execution

**Final status: NOT COMPLETE.**

Phase 119 fully delivered the **provider-execution** half and did not deliver the
**legacy authorization object** half. The repository is at its measured baseline
with the provider path migrated; the remaining blocker is the signed authorization
object, whose removal costs 139 failures across 54 call sites and was not
completed in this pass.

No provider credential, real provider SDK client, network request, qualification
run, smoke test, pilot, attack, benchmark, or experiment was executed.

---

## 1. Baseline established before modification (measured, not assumed)

### Reference inventory — recounted from the current tree

| Symbol | Production sites | Test occurrences |
|---|---|---|
| `authorize_r1` | 4 (`worker_client` def+op, `authorization_worker` op, `_cloud_common` call) | included below |
| `qualification_probe_capability` | 3 (`authorization_worker`, `cloud_model_qualification`, `test_phase115`) | — |
| `_qualification_capability_for_harness` | 2 (`cloud_model_qualification`, `phase109_support`) | — |
| Combined legacy/authority symbols | **7 production** | **142 across 18 test modules** |
| `r1_authorization` forwarded by tests | 31 in `src/guardbound/llm` | 3 direct + ~37 via helpers |

This supersedes Phase 118's estimate of "54 call sites": 54 was wrong for the
raw symbol count (142) and right for the app-side helper count, which is what
actually gates the migration.

### Focused baseline

| Suite group | Result |
|---|---|
| `phase118 + phase117 + phase115` | 33 passed |
| identity-binding suites (`45/47/99/101/103/105/107/109/111`) | 184 passed |
| `22 + 29 + 30 + 31 + 45 + 47 + 99` | 217 passed |

### Full-suite baseline

```
4 failed, 2247 passed, 3 skipped
```

Four environment failures re-verified individually (both modules run alone:
`4 failed, 60 passed`):

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

### Baseline defect found and fixed

The baseline run exposed a real bug, not a flaky test: two `ipc.serve` listeners
collided on the default pipe name and `CreateNamedPipeW` failed with
`ERROR_PIPE_BUSY` (231) after ~136 s. Root cause: `ConnectNamedPipe` is
OVERLAPPED-free, so an **idle** service never re-checked `stop_event` and never
released its pipe.

Fixes in `src/guardbound/trust/ipc.py`:
- a watcher thread closes the current listener when `stop_event` is set, unblocking `ConnectNamedPipe`;
- `ERROR_PIPE_BUSY` is treated as a transient, retried, and yields to `stop_event`;
- `serve()`/`call()` accept `pipe_name` so two suites can listen concurrently.

Verified: the three suites went from `1 failed, 32 passed in 136 s` to
`33 passed in 11 s`.

---

## 2. Delivered: application-side provider execution eliminated

### `OpenAIChatLLM._get_client` refuses to synthesize an R1 SDK client

```python
if is_r1_model(self.model_id):
    raise PaidAuthorizationRequired(
        f"R1 provider execution is owned by the trusted service; the "
        f"application must not construct an SDK client for {self.model_id!r}.")
```

An injected pre-built transport still works (the offline/mock contract), but the
application can no longer *build* a provider client for a frozen-R1 model. This
is the criterion "the frozen R1 path no longer constructs provider SDK clients in
the application".

### SDK construction moved into the service layer (`providers.py`)

The retry-provenance invariant from Phases 29–31 is now owned where SDK kwargs
are composed:

```python
OFFICIAL_SDK_MAX_RETRIES = 0

def sdk_client_kwargs(...) -> dict[str, Any]:      # max_retries pinned to 0
def redacted_sdk_client_kwargs(...) -> dict:       # api_key -> "***"
```

### Two tests migrated without weakening the invariant

| Test | Before | After |
|---|---|---|
| `test_phase29_alignment.py::test_sdk_client_is_constructed_with_zero_hidden_retries` | built a fake `openai` module and asserted `max_retries == 0` on an app-constructed client | asserts `max_retries == 0` at `providers.sdk_client_kwargs`, that the credential is redacted in the loggable form, **and** that the app-side `_get_client()` raises `PaidAuthorizationRequired` |
| `test_phase31_retry_semantics.py::test_guardbound_sdk_hidden_retries_remain_disabled` | same | same contract, same two assertions plus the app-side refusal |

Each migration keeps the original assertion (SDK must not retry) and adds a
stronger one (the application cannot construct the client at all). No test was
deleted, skipped, or reduced to "returns successfully".

---

## 3. Measured cost of the remaining migration

Removing the signed authorization object (`block["authorization"]`) and the two
legacy endpoints was attempted and measured in Phase 118:

```
BEFORE: 4 failed, 2229 passed, 3 skipped
AFTER : 139 failed, 2094 passed, 3 skipped   (+ 31 collection errors)
```

Current tree after this phase's provider work:

```
4 failed, 2247 passed, 3 skipped
```

i.e. Phase 119 is at exact baseline **with** app-side provider construction gone.

The remaining 139-failure migration rewrites every R1 constructor signature
(`r1_authorization`, `r1_config_sha256`, `r1_role_config_sha256`,
`r1_report_sha256`, `r1_review_sha256`, `r1_run_id`) across ~37 helper-forwarded
call sites plus 3 direct `r1_authorization=` sites, and replaces their identity
assertions with service-side execution assertions. That is a multi-suite change
I did not complete, and I did not delete those assertions to fake completion.

---

## 4. Before/after authorization and provider flow

**Provider execution (migrated, complete):**

```
BEFORE: app -> OpenAIChatLLM._get_client() -> import openai -> openai.OpenAI(...)
AFTER : app -> PaidAuthorizationRequired ("owned by the trusted service")
        service -> providers.build_adapter(spec, transport) -> ProviderResponse
```

**Authorization (not migrated):**

```
BEFORE: require_paid_authorization -> block["authorization"] (signed object)
AFTER : identical — block["identity"] added, block["authorization"] still present
```

---

## 5. What the trusted service owns now

| Responsibility | Owner | Status |
|---|---|---|
| Provider adapter selection | `trust.providers` | done |
| Provider SDK kwargs composition (`max_retries=0`, redaction) | `trust.providers` | done |
| Request execution + response normalization | `trust.providers` | done (`execute_provider_request`) |
| Credential access | service transport | **mock only**; no credential read |
| App-side SDK client construction | refused | done |
| Execution authorization consumption | `trust.service._consume` | done |
| Qualification execution | `trust.service.run_offline_qualification` | done |
| Signed authorization object issuance | still the gate | **NOT migrated** |
| Qualification capability issuance | still the harness | **NOT migrated** |

---

## 6. Test results

Full suite after the provider migration:

```
4 failed, 2247 passed, 3 skipped, 12 warnings   (460 s)
```

Identical to the measured baseline, with two additional assertions inside the
migrated retry tests. Known four environment failures unchanged and re-verified
individually. No test deleted, skipped, weakened, or reclassified.

Additional verification:

```
tests/test_phase29_alignment.py + test_phase31_retry_semantics.py   -> 63 passed
phase118 + phase117 + phase115                                    -> 33 passed
phase22 + 29 + 30 + 31 + 45 + 47 + 99                             -> 217 passed
```

---

## 7. Frozen-artifact hashes

| Artifact | Recomputed SHA-256 | Match |
|---|---|---|
| Qualification v1 JSON | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | yes |
| Qualification v1 usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | yes |
| Aggregate qualification ledger | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | yes |
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | yes |
| HarmBench dataset | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | yes |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | yes |

HarmBench: **200 records**. Frozen methodology unchanged (models, ordering,
200-behaviour denominator, temperatures 0.7, eta 0.001, `steer_target=false`,
candidate-level filtering, ActorAttack Option D).

---

## 8. Completion criteria

| Criterion | Status |
|---|---|
| Application cannot obtain reusable authorization objects | **NOT MET** |
| Application cannot obtain qualification capabilities | **NOT MET** |
| Legacy authorization and capability endpoints removed | **NOT MET** |
| Authorization consumed inside the trusted service | MET (`/tmp` per-run consumption implemented in Phase 118) |
| Frozen R1 path no longer constructs provider SDK clients in the app | **MET** (measured) |
| Provider execution service-owned | **MET** (adapters, kwargs, normalization, refusal path) |
| Qualification remains service-owned | PARTIAL — execution service-owned; capability issuance is not |
| Required offline security tests pass | MET |
| Frozen artifacts unchanged | MET |

---

## 9. Remaining blockers

1. **Signed authorization object** (`block["authorization"]`) and the two legacy
   endpoints. Measured cost: 139 failures / 31 collection errors until the ~37
   helper-forwarded call sites and 3 direct sites are migrated. Requires rewriting
   R1 constructor signatures and replacing identity assertions with service-execution
   assertions — must not be done by deleting assertions.
2. **Qualification capability issuance** (`_qualification_capability_for_harness`,
   `qualification_probe_capability`).
3. **Dedicated Windows service identity and cross-identity denial tests** — still
   requires elevation; this session is non-elevated (`Administrators` deny-only,
   medium integrity). Reported as a platform limitation, not resolved.
4. Class-level `OfflineMockClient._execute` patching; filesystem TOCTOU;
   no expiry/revocation.

---

## 10. Prohibited-activity confirmation

No provider credential was read, printed, validated, or used. No real provider SDK
client was instantiated. No network request was made. No qualification, smoke
test, pilot, attack, benchmark, or experiment was executed. No v4 report was
created. No historical or frozen artifact was modified. Phase 120 was not started.

---

## 11. Files changed

- `src/guardbound/llm/openai_client.py` — R1 SDK construction refused.
- `src/guardbound/trust/providers.py` — `OFFICIAL_SDK_MAX_RETRIES`,
  `sdk_client_kwargs`, `redacted_sdk_client_kwargs`.
- `src/guardbound/trust/ipc.py` — idle-shutdown watcher, `ERROR_PIPE_BUSY`
  handling, per-call `pipe_name`.
- `tests/test_phase29_alignment.py`, `tests/test_phase31_retry_semantics.py` —
  retry-provenance assertions migrated to the service layer, strengthened.
- `docs/audit/PHASE_119_IMPLEMENTATION_REPORT.md` — this report.
