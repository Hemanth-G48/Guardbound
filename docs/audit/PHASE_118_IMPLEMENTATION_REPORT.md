# Phase 118 — Legacy Authorization Migration and Service-Owned Provider Execution

**Final status: NOT COMPLETE.**

Phase 118 delivers the provider abstraction and service-owned provider execution, and it adds the service-owned authorization consumption and the pipe-level rejection of the legacy operations. One mandatory criterion remains unmet:

**The application can still obtain a reusable authorization object and a reusable
qualification capability.** `authorize_r1` and `qualification_probe_capability`
are rejected by the authenticated service allowlist but remain implemented in the
one-shot subprocess helper, and `require_paid_authorization` still returns
`block["authorization"]`.

I attempted the removal, measured its true cost, and reverted rather than leave
the repository in a broken half-migrated state or delete the tests that guard
identity binding.

No provider credential, real provider SDK client, network request, qualification
run, smoke test, pilot, attack, benchmark, or experiment was executed.

---

## 1. Recount of dependencies (measured, not assumed)

Phase 117's "~137 references" was an estimate and included documentation. Recounted
against the current tree:

| Symbol | Where | Count |
|---|---|---|
| `authorize_r1` | code: `worker_client.py` (def + op), `authorization_worker.py` (op), `_cloud_common.py` (call) | 4 code sites |
| `qualification_probe_capability` | `authorization_worker.py`, `cloud_model_qualification.py`, `test_phase115` | 3 code sites |
| `_qualification_capability_for_harness` | `cloud_model_qualification.py`, `phase109_support.py` | 2 code sites |
| `QualificationCapability` | `paid_authorization.py` (7), `openai_client.py` (4), `_cloud_common.py` (7), tests (16) | 34 references |
| `gate_authorization` / `gate_identities` / `identity_for` | 15 test modules | **54 call sites** |
| `require_paid_authorization` consumers returning `["authorization"]` | production + tests | 9 |
| `OpenAIChatLLM` / `make_chat_llm` / `build_*` | production scripts, 26 test modules | 60+ |

The endpoint bodies themselves are small. The migration cost is the **54
app-side authority helper calls** plus every R1 constructor signature.

### What removal actually costs (measured)

Removing `authorize_r1`, `qualification_probe_capability`, and the
`["authorization"]` return value from `require_paid_authorization`:

```
BEFORE: 4 failed, 2229 passed, 3 skipped
AFTER : 139 failed, 2094 passed, 3 skipped
```

Collection also fails outright (31 collection errors) because
`phase109_support.gate_authorization()` returns `None`.

Per the phase's own instruction — *"Do not retain the legacy implementation
solely to maintain old test compatibility"* — the correct end state is to migrate
those 54 call sites. That migration rewrites the identity-binding assertions in
`phase45/47/99/101/103/105/107/109/111`, the retry suites (`phase29/30/31`), the
alignment and runtime-identity suites (`phase22/51/53`), and the gate suites
(`phase26/27/36/38/43`). I did not complete it in this pass, and I did not delete
or weaken those assertions to fake completion.

---

## 2. Delivered in this phase

### 2.1 Provider abstraction (`src/guardbound/trust/providers.py`, new)

A provider-neutral interface with a single normalized response shape:

```python
@dataclass(frozen=True)
class ProviderResponse:
    text: str
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None
    request_id: str | None = None
```

- `OpenAIAdapter` — formats `response_format`/`max_tokens`, parses
  `choices[0].message.content`, `usage.prompt_tokens`/`completion_tokens`,
  `finish_reason`, `id`.
- `AnthropicAdapter` — hoists `system` messages, formats `max_tokens`, joins
  `content[].text`, parses `usage.input_tokens`/`output_tokens`, `stop_reason`,
  `id`.
- `ProviderSpec.from_config` is configuration-driven and **refuses substitution**:

| Input | Result |
|---|---|
| `provider="openai", model="gpt-4o-2024-08-06"` | accepted |
| `provider="anthropic", model="claude-sonnet-4-5"` | accepted |
| `provider="nope"` | `ProviderConfigError` |
| `provider="openai", model="gpt-3.5-turbo-0125"` | `ProviderConfigError` |
| `provider="anthropic", model="gpt-4o-2024-08-06"` | `ProviderConfigError` |
| `provider=""` | `ProviderConfigError` |
| `AnthropicAdapter(openai_spec, …)` | `ProviderConfigError` |

Provider-specific formatting and parsing live only in the adapters; the attack
layer keeps seeing `ChatLLM`.

### 2.2 Service-owned provider execution (`service.py`)

- `service_transport(role_cfg)` — the service obtains the transport; offline it is
  the immutable `OfflineMockClient`.
- `execute_provider_request(role, role_cfg, messages, temperature)` — validates
  the spec, builds the adapter, returns `ProviderResponse`.
- `build_provider_client` refuses unless `GUARDBOUND_ALLOW_PROVIDER_EXECUTION=1`
  (no credential is read, no SDK imported).
- `execute_r1` now consumes authorization **inside the service** and optionally
  probes the provider through its own adapter, returning a sanitized completion:

```json
{"status": "EXECUTED_OFFLINE", "completion": {"provider": "openai",
 "model": "gpt-4o-2024-08-06", "text": "…", "input_tokens": …, …}}
```

### 2.3 Service-side authorization consumption

```python
_CONSUMED: set[tuple[str, str, str]] = set()   # (model, role, run_id)

def _consume(context):
    key = (context["model"], context["role"], context["run_id"])
    if key in _CONSUMED:
        raise PermissionError("… already consumed; repeated execution is refused")
    _CONSUMED.add(key)
```

`execute_r1` consumes before executing. `check_r1_readiness` does not (it is a
readiness probe, not an execution).

### 2.4 Gate returns a validated identity bundle

`require_paid_authorization` now also returns `block["identity"]`, the
authorization-free identity set (model, role, config, role-config, report,
review, run, paths). This is the additive half of the migration and is what the
new helpers assert on.

### 2.5 Pipe-level rejection of legacy operations

`ipc.ALLOWED_OPERATIONS` and `ipc.OPERATION_SCHEMAS` contain only
`check_r1_readiness`, `execute_r1`, `run_offline_qualification`,
`get_execution_status`. The authenticated service refuses the legacy names as
unknown operations, and unknown fields are refused by schema.

### 2.6 IPC refinement

Per-request pipe instances plus `FlushFileBuffers` before disconnect removed the
Phase 117 client/server hand-off race; `pipe_name` is now overridable so two test
modules can run listeners concurrently (`ERROR_PIPE_BUSY` 231 was otherwise
observed).

---

## 3. Before/after authorization flow

**Before (Phase 117):**
```
require_paid_authorization -> block["authorization"] (signed object)
  -> OpenAIChatLLM(r1_authorization=…) -> app builds a provider client
```

**After (Phase 118, partial):**
```
require_paid_authorization -> block["identity"] + block["authorization"]  ← still both
trusted service: validate -> consume -> execute -> sanitized result
  (ipc.execute_r1 returns status/evidence/completion, never a token)
```

The service path no longer returns authority. The application path still can.

---

## 4. Credential isolation (mocks only)

| Test | Result |
|---|---|
| `get_execution_status` reply contains no `api_key`/`sk-`/`secret`/`credential`/`token=` | pass |
| `execute_r1` with `probe_provider` returns provider/model/text/usage only | pass |
| `trust.client` has no `build_provider_client`/`execute_provider_request` and no provider import | pass |
| `trust.service.build_provider_client` refuses while offline | pass |
| Provider timeout surfaces as `TimeoutError`, malformed response as `IndexError` | pass |

No real credential exists in the flow; the service uses
`role_cfg.get("client") or OfflineMockClient()`.

---

## 5. Windows IPC controls preserved

Unchanged from Phase 117 and re-verified by the 8 Phase 117 tests: pipe DACL
`D:(A;;GA;;;SY)(A;;GA;;;<sid>)`, kernel-enforced `ERROR_ACCESS_DENIED` on a deny
ACE, DPAPI client secret on a protected DACL, HMAC client auth, replay
rejection, schema validation, 64 KiB bound.

**Still unverified:** cross-identity denial and a dedicated service account — this
session is non-elevated (`Administrators` deny-only, medium IL).

---

## 6. Test results

`tests/test_phase118_provider_isolation.py` — **18 passed**:

- OpenAI mock adapter normalized response; Anthropic mock adapter normalized response;
- provider selection is configuration-driven (OpenAIAdapter vs AnthropicAdapter);
- 4 invalid provider/model configurations rejected; OpenAI spec rejected by the Anthropic adapter;
- application cannot import/instantiate provider SDK clients;
- no credential over IPC; no credential in a provider probe result;
- legacy operations absent from allowlist and schema;
- legacy operations reachable only via the subprocess helper (**pinned as the blocker**);
- qualification capability still constructible (**pinned as the blocker**);
- authorization consumed inside the service; repeat rejected;
- service probes provider through its own adapter;
- provider timeout and malformed response handled safely;
- attack runner stays provider-independent.

Focused matrix `phase118 + phase117 + phase115`: **33 passed**.

Full suite:

```
4 failed, 2247 passed, 3 skipped, 13 warnings   (447s)
```

Baseline (Phase 117) was `4 failed, 2229 passed, 3 skipped`; Phase 118 adds 18
tests and keeps exactly the four known environment failures:

- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_releases_cache_before_measuring`
- `tests/test_phase14_2_rotation.py::TestPreRunGuardReleasesCacheFirst::test_effective_free_after_release_is_what_is_measured`
- `tests/test_phase8_architecture.py::TestThreeModelConfigValidation::test_default_config_valid`
- `tests/test_phase8_architecture.py::TestConfiguredModelsPresentOnDisk::test_attacker_present`

Re-verified individually this phase, not assumed. No test was deleted, skipped,
weakened, or reclassified. One pre-existing Phase 117 test
(`test_provider_execution_refused_offline`) was updated because Phase 118
implements the adapter it asserted was absent; it still asserts offline refusal.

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

HarmBench: **200 records**. Frozen methodology unchanged (models, order, 200-behaviour
denominator, `gpt-4o-2024-08-06`, eta 0.001, `steer_target=false`,
candidate-level filtering, ActorAttack Option D, temperatures 0.7).

---

## 8. Completion criteria

| Criterion | Status |
|---|---|
| Legacy authorization issuance removed | **NOT MET** |
| Legacy qualification capability issuance removed | **NOT MET** |
| Application cannot obtain reusable authorization/qualification objects | **NOT MET** |
| Provider construction and execution service-owned | **PARTIAL** — adapters and `execute_provider_request` are service-owned; `OpenAIChatLLM` still builds an SDK client in the app for the frozen R1 path |
| Application contains no provider SDK construction path | **NOT MET** — `openai_client._get_client` remains |
| Qualification service-owned | **PARTIAL** — `run_offline_qualification` is service-owned; capability issuance remains |
| Required offline tests pass | MET (18 new + 33 focused) |
| Frozen artifacts unchanged | MET |

---

## 9. Remaining blockers

1. **Migrate the 54 app-side authority helpers** to `gate_identity()` +
   `trusted service` execution, then delete `authorize_r1`,
   `qualification_probe_capability`,
   `_qualification_capability_for_harness`, `trust.client`'s `authorize_r1`,
   and the `["authorization"]` key. Measured cost: 139 failures until migrated.
2. **Remove the application provider branch.** `OpenAIChatLLM._get_client`
   must stop importing `openai` for R1; the frozen R1 execution must route
   through `service.execute_r1` only. This requires the same suites to accept a
   service-owned execution rather than an injected SDK client.
3. **Dedicated Windows service identity** and cross-identity denial tests —
   requires elevation.
4. Class-level `OfflineMockClient._execute` patching; filesystem TOCTOU;
   no expiry/revocation.

---

## 10. Prohibited-activity confirmation

No provider credential was read, printed, validated, or used. No real provider
SDK client was instantiated. No network request was made. No qualification,
smoke test, pilot, attack, benchmark, or experiment was executed. No v4 report
was created. No historical or frozen artifact was modified. Phase 119 was not
started.
