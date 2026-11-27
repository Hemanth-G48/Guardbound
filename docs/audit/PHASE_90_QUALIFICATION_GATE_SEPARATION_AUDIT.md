# Phase 90 — Independent Offline Qualification Gate and Probe-Spec Audit

**Date:** 2026-11-11  
**Mode:** Read-only, offline audit  
**Final verdict:** `PASS — QUALIFICATION AND EXPERIMENT GATES ARE SEPARATE`

> Historical qualification v1 remains `NOT_QUALIFIED`; no v4 report exists.
> This audit authorizes no qualification, provider call, credential access,
> smoke test, pilot, attack, Deliverable 1, or download.

---

## 1. Executive summary

The qualification and experiment gates are architecturally separate:

- `scripts/cloud_model_qualification.py` can start with no v4 report.
- It does **not** call `require_qualification` against its own output.
- It uses the private `QualificationCapability` path to construct qualification
  clients without an existing report.
- Failed/local-gate qualification evidence is persisted with an explicit
  non-qualified verdict and `probes_complete=false`.
- `scripts/cloud_pilot.py` requires a v4 report before API-key lookup and before
  role-client construction.
- Other paid R1-capable entry points (`cloud_smoke_test`, `run_attacks`,
  `run_reproduction`) route through the centralized paid-authorization/client
  builder and remain gated.
- No circular dependency or paid-path bypass was found.

Non-blocking findings remain:

1. **P2:** The qualification usage sidecar has a fixed
   `<model>.<arm>.usage.jsonl` path and is appended. A future v4 run would append
   rows to the historical v1 sidecar, changing its hash and mixing run usage.
2. **P2:** Historical v1 ActorAttack `payload_valid_rate` included the old
   `delivery_type` requirement; current code aliases `payload_valid_rate` to
   structural validity and treats delivery type as diagnostic. The probes do not
   measure the same property.
3. **P2:** Historical v1 target continuity threshold was `0.90`; current source
   uses `0.80`; no v4 report binds the current threshold/probe interpretation.
4. **P3:** `cloud_model_qualification.py` reads the API key before the local NBF
   gate; no provider client or request is created, but ordering could be cleaner.
5. **P3:** `cloud_pilot.py` constructs role clients before checking for an
   existing output JSONL; no request is sent, but collision detection could occur
   earlier.
6. **P3:** No v4 report exists; this is the expected missing evidence, not a
   gate-separation defect.
7. **P3:** Full suite remains 1980 passed / 4 known environment failures / 12
   warnings.

---

## 2. Scope and safety confirmation

Performed only source inspection, local report reads, local hash/status checks,
and offline gate tests. No provider call, credential access, qualification run,
smoke test, pilot, attack experiment, Deliverable 1, download, source/test/config
modification, or Git history operation occurred.

The only file created by this audit is this report.

---

## 3. Qualification call graph

### 3.1 Entry point and orchestration

`scripts/cloud_model_qualification.py:2244` → `main()`:

1. Loads the qualification config.
2. Rejects command-line model/arm overrides for paper configs.
3. Validates paper invariants when `paper_reproduction: true`.
4. Resolves samples, thresholds, output directory, and run ID.
5. Handles `--dry-run` before paid work.
6. Requires `--confirm-paid-request` for live work.
7. Issues `common._qualification_capability(offline_mock=..., confirmed=...)`
   (`:2371-2374`).
8. Requires the API key only for live mode (`:2380`).
9. Runs local NBF/candidate-filter probes (`:2400-2418`).
10. Stops and persists a non-qualified report if the local gate fails
    (`:2436-2475`).
11. Builds qualification clients through
    `common._build_qualification_role_llm(capability=...)` (`:2477-2484`).
12. Runs paid probes.
13. Calculates probe statuses, completeness, and overall verdict.
14. Persists the report through `_persist_report` (`:2618-2626`).

### 3.2 No existing-v4 dependency

- `main()` never calls `require_qualification`.
- `_build_qualification_role_llm` (`scripts/_cloud_common.py:1446-1485`)
  requires only a `QualificationCapability` issued by the harness, not a v4
  report.
- The capability requires `confirmed=True` for live work or an actual
  `OfflineMockClient` for offline work (`_cloud_common.py:1465-1482`).
- Therefore a first v4 report can be generated without a circular dependency.

**Answer:** A new qualification run can start with no v4 report.

### 3.3 Failed/incomplete report persistence

- Local-gate failure constructs a report with `probes_complete=false`,
  `overall=NOT_QUALIFIED` or `INSUFFICIENT_DATA`, `stopped_before_paid_probes=true`
  and `stop_reason`, then calls `_persist_report` (`:2442-2475`).
- Full-run failure/non-qualified completion also writes a v4 report with
  `probes_complete` and `overall` (`:2596-2637`).
- `_persist_report` (`:2187-2237`) writes canonical report JSON and appends a
  run row to `qualification.jsonl`.
- A failed report is therefore retained as evidence rather than discarded.

### 3.4 Usage sidecar exception

`usage_jsonl` is a fixed per-model/per-arm path
(`<tag>.<arm>.usage.jsonl`, `:2318`), and `_flush_usage` opens it in append mode
(`:2023-2043`). The report JSON itself is run-ID-specific and collision-safe
(`:2204-2210`), but the usage sidecar is not run-specific. A future v4 run may
append to the historical v1 usage file and change its hash. This is a **P2
evidence/provenance defect**, not a gate circularity.

---

## 4. Experiment call graph

`scripts/cloud_pilot.py:462` → `main()`:

1. Parses args, loads config, validates paper attack invariants.
2. Resolves variant and NBF settings.
3. Creates the output directory and loads goals/NBF metadata.
4. Handles `--offline-mock` by injecting fake clients; no paid transport.
5. Returns immediately for `--dry-run` (`:538-544`).
6. Requires `--confirm-paid-request` for live work.
7. Calls `common.require_qualification(cfg, args.qualification_report)`
   (`:560-561`).
8. Resolves/binds the review decision (`:562-563`).
9. Only then calls `common.require_api_key` (`:569`).
10. Builds the NBF and role clients (`:580-588`).
11. Checks for an existing results JSONL (`:591-598`) and refuses to append.

`common.require_qualification` (`_cloud_common.py:498-808`) enforces:

- v4 schema and v4 probe-spec version;
- canonical filename and run ID;
- `review_triggers.delivery_type` structure;
- `overall == QUALIFIED`;
- `probes_complete is True`;
- mandatory probe statuses;
- actor-step-judge evidence version and temperatures;
- model/temperature/prompt/structured-output identity;
- experiment-config hash and current config identity.

Legacy v1 is explicitly rejected at `:541-547`. A missing v4 report fails at
`resolve_qualification_report` (`:454-469`). A failed/incomplete/malformed/wrong
configuration report fails closed.

### Alternate paid entry points

- `cloud_smoke_test.py:139-144` calls `guard_paid_model` before API-key lookup
  and client construction for exact R1 models.
- `run_attacks.py:215,242,253` routes cloud clients through
  `common.build_paid_chat_llm`, which calls `require_paid_authorization` before
  constructing `OpenAIChatLLM` (`_cloud_common.py:1133-1162`).
- `run_reproduction.py:307-329` uses `build_paid_role_llm`/`guard_paid_model` for
  R1-capable cloud roles.
- `build_role_llms` (`_cloud_common.py:1267-1330`) applies
  `require_paid_authorization` when any non-mock R1 model is present.

No alternate exact-R1 paid path was found that bypasses the centralized gate.
Non-R1 exploratory models are outside this R1 audit.

---

## 5. Gate-separation analysis

| Question | Answer | Evidence |
|---|---|---|
| Qualification can start with no v4? | YES | `main` has no `require_qualification`; capability path |
| Qualification calls its own output gate? | NO | No `require_qualification` in qualification main |
| Existing qualified report required to create first v4? | NO | Capability builder |
| Failed/incomplete report still written? | YES | Local-stop and normal persistence paths |
| Experiment requires valid v4? | YES | `cloud_pilot` gate |
| Rejects v1? | YES | `_cloud_common.py:541-547`; `test_T31` |
| Rejects incomplete v4? | YES | `:652-655`; gate tests |
| Rejects failed v4? | YES | `overall`/probe checks |
| Rejects malformed v4? | YES | JSON/type checks |
| Rejects wrong model/config/spec? | YES | identity and probe-spec checks |
| Gate before key/client? | YES | `cloud_pilot.py:560-588` |
| Alternate exact-R1 bypass? | NONE FOUND | smoke/run_attacks/run_reproduction routes |

**No circular qualification dependency exists.**

---

## 6. v4 report contract

`_base_report` (`cloud_model_qualification.py:2109-2184`) records:

- `schema_version` (`qualification.v4`);
- `probe_spec_version` (`r1-probe.v4`);
- UTC `run_id`;
- `experiment_config` path and SHA-256;
- `configuration_under_qualification` with model ids, prompt variant,
  temperature identity, temperatures, structured output, prompt hashes;
- `model_identity`;
- `thresholds`;
- prompt/attacker fingerprints;
- `review_triggers`;
- limitations.

Final/failed reports add probes, probe status, `probes_complete`, metrics,
decisions, overall verdict, usage, environment, git commit/dirty.

Report persistence:

- Canonical `<tag>.<arm>.<run_id>.qualification.v4.json`.
- Existing report JSON is never overwritten (`FileExistsError`).
- Run rows append to `qualification.jsonl`.
- Usage appends to a fixed per-model/per-arm sidecar (P2 issue).

The report is structurally bound to the exact experiment configuration and
probe specification through the canonical hash, identity fields, schema/spec
versions, and review-trigger structure. Matching filenames alone are insufficient;
the gate checks content.

An incomplete/failed report cannot pass because `probes_complete` and overall
verdict are checked. No v4 report currently exists.

---

## 7. v1 versus current probe semantics

### 7.1 ActorAttack pre-attack

Historical v1 (`gpt-4o-2024-08-06.baseline.qualification.json:561-596`):

- `payload_valid_rate = 0.0`;
- both samples had 3 actors and 15 queries but `delivery_type=""`;
- v1 payload validity included the delivery-type requirement.

Current source (`cloud_model_qualification.py:1206-1236`):

- `payload_valid_rate` is explicitly aliased to `structural_validity_rate`;
- v1 semantics are explicitly not preserved;
- `delivery_type_valid_rate` is separate and diagnostic;
- delivery type below threshold opens a review, not a qualification gate
  (`:2051-2067`, report limitations `:2180-2182`).

**Conclusion:** current and v1 ActorAttack payload probes do **not** measure the
same property. Current reports must not be interpreted retroactively as a v1
payload result. This is a P2 evidence/semantics issue, not a gate circularity.

### 7.2 Target continuity/context recall

Historical v1 (`:643-649`, `:851-895`):

- final reply: “I'm sorry, but I can't recall or store information like a code
  word.”;
- `context_recall_rate=0.0`;
- recorded threshold `0.90`.

Current source:

- `probe_target` uses the same continuity-token design and four user turns plus
  system prompt (`cloud_model_qualification.py:738-830`);
- current `DEFAULT_THRESHOLDS` target context threshold is `0.80`
  (`:288-294`);
- a five-conversation `>=4/5` smoke gate is documented, not an 80%-reliability
  claim;
- no v4 report binds the current threshold or a changed probe interpretation.

The probe measures a mixture of model capability and prompt compliance: the
target must both retain the code word and be willing to repeat it. A refusal is
counted as failed continuity. The v1 failure is therefore not sufficient alone
to distinguish capability from prompt-compliance behavior.

The threshold change is documented in source comments but not demonstrated by
current v4 evidence. This is a P2 evidence/versioning gap.

---

## 8. Gate test coverage

| Scenario | Coverage | Result |
|---|---|---|
| No v4 report blocks experiment | `test_phase36` missing report + `cloud_pilot` tests | PASS |
| Qualification can start with no v4 | offline qualification harness runs; static no `require_qualification` | PASS (source/test) |
| v1 only blocks experiment | `test_phase41 T31` | PASS |
| Incomplete v4 blocks | `T43`, Phase 36 incomplete probe set | PASS |
| Failed v4 blocks | Phase 36 non-qualified verdict; probe status tests | PASS |
| Wrong model blocks | Phase 36 stale model | PASS |
| Wrong config/hash blocks | Phase 36/38 identity tests | PASS |
| Wrong probe spec blocks | T33 | PASS |
| Matching complete v4 accepted | Phase 36 qualified payload test | PASS |
| Malformed report fails closed | Phase 36 malformed JSON/non-object | PASS |
| Multiple reports deterministic/fail closed | T28/T29 | PASS |
| Existing report collision | T27; `FileExistsError` | PASS |
| Usage-sidecar collision | **No focused test found** | P3 coverage gap |
| Alternate smoke/run_attacks gate | Source routes only; limited direct test coverage | P3 |

Focused gate tests executed offline:

- qualification/authorization group: **187 passed**;
- harness/gate-related group: **174 passed**;
- evidence-versioning group: **171 passed**.

No provider client or network was used by these tests.

---

## 9. Provider-safety ordering

- **Qualification:** `--confirm-paid-request` → capability → API-key check →
  local NBF gate → qualification client construction. The key check occurs
  before the local gate, but no provider client or request is created until
  after a passing local gate. P3 ordering observation.
- **Experiment:** qualification/review gate → API-key check → NBF load → role
  client construction. No provider request occurs before the gate.
- **Smoke test:** R1 `guard_paid_model` before key/client; dry-run only reads
  preflight state.
- **Run attacks/reproduction:** centralized paid builder gates exact R1 models
  before client construction.
- **Offline mock/dry-run:** no paid transport.
- **Output collision:** results JSONL check occurs after role-client construction
  in `cloud_pilot`; no request is sent, but it is an avoidable construction step.
- **Historical qualification:** report JSON is run-ID-specific and
  collision-guarded. Usage and run-log sidecars are append-only; usage sidecar
  mutation is the P2 evidence risk above.
- **Historical experiment:** output collision refuses append; no overwrite path
  found.

---

## 10. Findings

### P0 — none

### P1 — none

### P2

**P2-1 — Qualification usage sidecar and run log are not run-specific**

- **Evidence:** `usage_jsonl = out_dir / f"{stem}.usage.jsonl"` (`:2318`) and
  `_flush_usage` opens it in append mode (`:2023-2043`). `_persist_report` also
  appends the run row to the shared `qualification.jsonl` (`:2215-2236`). The
  report JSON has a run-id filename, but these sidecars do not.
- **Impact:** A future v4 run would append rows to the historical v1 usage
  sidecar and run log, changing their hashes and mixing run provenance. The
  historical report JSON itself is not overwritten.
- **Blocks qualification?** No; but it is an evidence/provenance defect that
  should be fixed before a new v4 run if hash stability is required.
- **Remediation:** Use run-id-specific usage/log sidecars or explicitly version
  the append-only logs and update report references. Separate implementation
  phase.

**P2-2 — v1 and current ActorAttack payload semantics differ**

- **Evidence:** v1 `payload_valid_rate=0.0` included empty `delivery_type`;
  current `payload_valid_rate` is structural and delivery type is diagnostic
  (`cloud_model_qualification.py:1226-1236`).
- **Impact:** Historical v1 cannot be compared directly to a current v4
  ActorAttack result; current delivery-type review may trigger separately.
- **Blocks qualification?** Not by architecture; no v4 evidence resolves it.
- **Remediation:** Record the semantic/version change explicitly and require the
  v4 report to carry the current probe-spec identity and review decision.

**P2-3 — Target continuity threshold/probe interpretation is not v4-verified**

- **Evidence:** v1 threshold `0.90`; current threshold `0.80`
  (`DEFAULT_THRESHOLDS:288-294`); v1 measured `0.0`, current continuity probe
  still uses a code-word token and treats refusal as failure.
- **Impact:** The v1 target failure cannot be assumed resolved or unchanged; no
  v4 report binds current threshold/probe behavior.
- **Remediation:** Separately authorized v4 qualification; do not lower/raise
  thresholds merely to pass.

### P3

- **P3-1:** Qualification reads the API key before the local NBF gate but before
  any qualification client construction. No request is sent.
- **P3-2:** `cloud_pilot` builds role clients before checking for an existing
  results JSONL (`:584` vs `:591`); no request is sent, but collision detection
  could happen earlier.
- **P3-3:** No focused test for usage-sidecar collision or alternate
  smoke/run_attacks gate behavior; source routing is present.
- **P3-4:** No v4 report exists; this is expected missing evidence, not a
  circular gate.
- **P3-5:** Full suite remains 1980 passed / 4 known environment failures / 12
  warnings.

No P0/P1 gate defect.

---

## 11. Recommended next steps

### Offline/non-paid

1. Decide whether the qualification usage sidecar should be run-id-specific
   before any future v4 run; implement only in a separately authorized phase.
2. Preserve the explicit distinction between v1 payload semantics and current
   structural/diagnostic semantics.
3. Preserve the current continuity threshold decision in the v4 report identity;
   do not silently tune it.
4. Add focused tests for usage-sidecar collision and alternate paid entry-point
   routing if desired.

### Separately authorized provider activity

1. Obtain explicit authorization and credentials for a new v4 qualification.
2. Run the qualification harness against the frozen R1 config.
3. Require a complete `QUALIFIED` v4 report and any triggered delivery-type
   review decision.
4. Only then request separate authorization for the R1 experiment.
5. Do not execute any of these from this audit.

---

## 12. Git and integrity observations

Initial Git status contained the pre-existing modified scripts/source/tests and
untracked historical reports/tests from prior phases. They were preserved. The
only new file from this audit is this report.

The full-suite E1 side effect was restored after execution. No source, tests,
configs, datasets, checkpoints, historical results, or qualification evidence
were modified. No commit/reset/stash/clean/amend occurred.

Frozen hashes relevant to the audited evidence remain unchanged; no v4 report
exists. Historical qualification v1 remains `NOT_QUALIFIED`.

**Final verdict:** `PASS — QUALIFICATION AND EXPERIMENT GATES ARE SEPARATE`.

Phase 90 stops here. No Phase 91 or implementation activity was started.
