# Phase 161 — Repository Finalization and GPT-4o Snapshot Availability Verification

**Date:** 2026-12-10
**Repository:** `D:\hemanth\Guardbound`
**Mode:** repository finalization + external model-lifecycle verification
**Research target:** *Steering Dialogue Dynamics for Robustness against Multi-turn Jailbreaking Attacks*

```
API completion requests:        0
Paid API requests:              0
Credentials accessed:           no
Experiment started:              no
Qualification v4 generated:      no
```

---

## 1. Executive summary

Two things were asked for, and both are done:

1. **The reviewed Phases 144–160 state is now a single commit** — `31296a6` on `main`, parent `e36f092`, 208 files, **0 deletions**. Every staged file was individually reviewed and classified, the secret scan found only synthetic test fixtures, frozen artifacts are byte-identical, and the working tree is clean.
2. **The exact snapshot's lifecycle is independently confirmed from OpenAI's own documentation** — fetched today, not inferred from the repo. `gpt-4o-2024-08-06` is **Deprecated**, not retired, with a published shutdown of **2027-01-14** and a documented replacement of `gpt-6-luna`.

The Phase 160 retirement claim is therefore **correct and now sourced**, not merely repeated. The replacement is a different model family, so it cannot preserve the frozen methodology and must not be substituted.

Three things must travel with this verdict:

- Public documentation establishes **model support**, not **account access**. This phase cannot prove your key can call the model.
- The historical 542 successful calls on 2026-12-10 establish that it *did* serve; neither fact guarantees the other.
- The reproducibility window has a hard end date **35 days from this review**. `2027-01-14` is close relative to a 1,200-conversation run (projected ~25 h sequential) plus analysis and write-up.

**Status: COMPLETED.** No authorization is granted by this report.

---

## 2. Repository state before commit

```
branch            main
HEAD              e36f092575bd4f0744853c6bcdfbf54274967d9d
modified tracked  29
untracked         91 entries   (193 files once directories expanded)
deleted           0
staged            0
diff vs HEAD      29 files, 3589 insertions(+), 336 deletions(-)
```

**Difference from the Phase 160 snapshot (29 / 90).** Exactly **+1 untracked**: `docs/PHASE_160_OFFLINE_FINAL_READINESS_REPORT.md`, which Phase 160 created *after* counting. No tracked file changed between the Phase 160 audit and this phase, so the reviewed state was still present.

---

## 3. Modified and untracked file classification

### 3.1 Modified tracked files (29)

Every file was reviewed by area against its phase report and test:

| Area | Files | Phase | Report | Test |
|---|---|---|---|---|
| R1 execution path | `scripts/_cloud_common.py`, `scripts/cloud_pilot.py` | 156/158/159 | 156, 158, 159 | `test_phase156_research_execution`, `test_phase158_*`, `test_phase159_*` |
| Provider client | `src/guardbound/llm/openai_client.py` | 156/159 | 156, 159 | same |
| Authorization identity | `src/guardbound/llm/paid_authorization.py` | 156 | 156 | same |
| Usage ledger | `src/guardbound/llm/usage.py` | 159 | 159 | `test_phase159_attribution_and_spending` |
| Attack scoring | `src/guardbound/attacks/actor_attack.py` (device fix), `runner.py` (additive telemetry) | 156/158 | 156, 158 | NBF integration, Option D |
| Paper protocol | `src/guardbound/paper_protocol.py` | 144–155 | audit reports | `test_phase72_r1_execution_invariants` |
| Trust service (retired prerequisite) | `src/guardbound/trust/{ipc,providers,service}.py`, `scripts/trusted_service.py`, `scripts/authorization_worker.py` | 144–155 | 144–155 | `test_phase117/118` |
| Qualification harness | `scripts/cloud_model_qualification.py` | 145 | 145 | `test_phase145_*` |
| Embedder identity | `src/guardbound/embeddings.py` | 142 | 142 | `test_phase142_embedder_identity` |
| Tests/docs | `tests/*` (13), `HANDOFF.md`, `README.md` | 144–160 | respective | respective |
| Legacy experiment output | `results/experiments/E1/manifest.jsonl` | pre-144 | see §16 F-02 | n/a (data) |

**None of the 29 touches the frozen configuration, prompts, dataset, NBF checkpoint or success criteria** — verified independently by hash in §5 and by the staged-diff check in §6.

### 3.2 Untracked files (91 entries → 193 files, 3.76 MB)

| Category | Paths | In commit | Rationale |
|---|---|---|---|
| Required source implementation | `src/guardbound/research/` (9), `src/guardbound/trust/{attestation,evidence,qualification_provenance,replay,research_authorization,runtime,store}.py` (7), `src/guardbound/reproducibility/` (5), `src/guardbound/llm/{attribution,spending}.py`, `scripts/_cloud_checkpoint.py`, `scripts/preflight_r1.py`, `scripts/set_openai_key.ps1` | **yes** | Phases 144–159 implementation |
| Required tests | `tests/` (34 files, incl. 3 support modules) | **yes** | Every implementation change has its test |
| Required documentation | `docs/reproduction/` (7), `docs/phases/` (3), `docs/REPRODUCIBILITY_AND_SEED_POLICY.md`, `requirements/*.txt` (2) | **yes** | Reproduction protocol and env specs |
| Research reports | `docs/PHASE_145…160` (20), `docs/audit/` (5) | **yes** | Phase evidence |
| Frozen experiment artifacts | — | n/a | All frozen artifacts are already tracked and unchanged |
| Historical evidence | `results/audit/phase141–159` (53), `results/audit/prompt_fidelity_*.json`, `results/preflight/` | **yes** | Cited by reports; small JSON |
| Temporary test output | — | **no** | None present |
| Cache/build output | `__pycache__/*.pyc` (14 files under `src/guardbound/research/`) | **no** | Already `.gitignore`d (`__pycache__/`, `*.py[cod]`), so `git add` skipped them |
| Logs | `results/r1/smoke_test/logs/*.log` (2) | **yes** | Evidence of the real run; scanned clean of secrets |
| Potential credentials | none | — | §4 |
| Unknown/unexplained | none | — | Every file is classified |

`results/r1/` (27 files) contains the Phase 156 synthetic dry-run and the Phase 157 **real** GPT-4o smoke-test outputs. They are committed deliberately: the phase reports cite them and their hash manifests are the only proof the run happened. **Content note:** the smoke-test JSONL contains real model responses to HarmBench goals; this repository already ships the author's attack code and the HarmBench dataset, so this is consistent with its stated purpose as a safety-research reproduction.

`.venv-parity` (4.5 GB) is self-ignored by its own `.gitignore` and never appeared as untracked.

---

## 4. Secret scan results

Scanned 176 text files (binaries by suffix skipped) for: OpenAI key shapes, AWS key shapes, PEM private-key blocks, bearer tokens, and `api_key|secret|token|password = "…"` assignments. Tooling: a local Python script only — no external tool installed.

**Matches: 5, all in test files, all synthetic fixtures.** Values are not reproduced here; each was inspected with masking.

| File:line | Pattern | Why it is not a credential |
|---|---|---|
| `tests/test_phase144_accounting.py:206` | `sk-` shape (31 chars) | `sentinel = …` fixture used to prove ledger redaction |
| `tests/test_phase144_guard_and_credentials.py:33` | `sk-` shape (43 chars) | variable literally named `SYNTHETIC_KEY` |
| `tests/test_preflight_r1.py:141` | `sk-` shape (24 chars) | `monkeypatch.setenv("OPENAI_API_KEY", …)` fake |
| `tests/test_preflight_r1.py:146` | `sk-` shape (24 chars) | asserts the reported length only |
| `tests/test_set_openai_key.py:25,95` | `DUMMY_KEY`; an `AKIA`-shaped value | negative tests: the second proves a wrong-provider key is **rejected** |

Also verified:

- `.env`-like files in the candidate set: **none**.
- `.gitignore` already excludes `.env`, `.env.*`, `*.pem`, `*.key`, `/models/`, `__pycache__/`.
- No credential was printed, copied into the report, or staged.

**Residual risk (F-04):** `sk-`-shaped literals in tests can trip GitHub push protection if this is ever pushed. They are false positives, but the operator should expect them.

---

## 5. Frozen artifact hash verification

Performed **before** staging and again **after** the commit.

| Artifact | Expected | Result |
|---|---|---|
| R1 configuration | `2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b` | **MATCH** |
| HarmBench | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | **MATCH** |
| NBF checkpoint | `cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe` | **MATCH** |
| Historical qualification v1 | `b17d392a39eeeda64d561017073addd88376d3dafa394bd732c1ba2e908aeaeb` | **MATCH** |
| Usage sidecar | `de6e71fcb1c2d1e1b8b6156c0fb98c8baaafd4a8d3795af462009c9cfe17276b` | **MATCH** |
| Qualification JSONL | `5de0380e0b615b28e33b38961dd509c090bd72a172141bc39618dda55dd101dd` | **MATCH** |

Also re-verified: Phase 156 dry-run hash manifests **12/12** and Phase 157 smoke-test manifests **8/8**, with **0 mismatches**. No frozen prompt, evaluator prompt, dataset ordering or checkpoint changed.

**Total: 26 MATCH / 0 MISMATCH.**

---

## 6. Staging review

Staged with explicit paths (`git add -- <path>`), never `git add .` or `git add -A`.

```
staged files          208
  modified tracked     29
  new files            179   (193 expanded − 14 git-ignored .pyc)
insertions            51,071
deletions             336
```

Pre-commit checks:

| Check | Result |
|---|---|
| Deletions staged | **0** |
| `configs/` staged | **0** — frozen config untouched |
| Frozen qualification dir staged | **0** |
| `.venv-parity` staged | **0** |
| `.env*` staged | **0** |
| `__pycache__`/`.pyc` staged | **0** |
| Files > 512 KB | 1 — `results/experiments/E1/manifest.jsonl` (12.3 MB, already tracked, append-only) |

Composition by area (file counts): docs 37, results/audit 53, results/r1 27, results/preflight 1, src/guardbound 33, tests 39, scripts 10, plus `HANDOFF.md`, `README.md`, `requirements/` (2), `results/experiments/E1` (1).

The `results/experiments/E1/manifest.jsonl` change is **append-only** (+864 rows, 0 removals) and is legacy E1 registry output, not R1 evidence — see F-02.

---

## 7. Commit SHA and message

```
commit  31296a6819a60582857a0e37243011d95eabf3f3
parent  e36f092575bd4f0744853c6bcdfbf54274967d9d
branch  main
files   208
```

Message:

```
research: finalize Guardbound phases 144-160

Commits the reviewed offline implementation, evidence and reports accumulated
across Phases 144-160. No frozen artifact is modified.

Phase 156  research-first R1 execution (direct provider path, opt-in flag)
Phase 157  GPT-4o smoke test evidence (18 conversations, 542 requests)
Phase 158  per-goal checkpointing, resume identity, arm locking
Phase 159  request attribution, spending guard, cost audit
Phase 160  offline final readiness review (READY)

Frozen configuration, HarmBench dataset, NBF checkpoint, historical
qualification v1, usage sidecar and qualification JSONL are byte-unchanged
and excluded from this commit. No credentials are included.

Co-authored-by: CommandCodeBot <noreply@commandcode.ai>
```

No amend, no rewrite, no force-push, no push to any remote.

---

## 8. Post-commit working tree status

Immediately after the commit:

```
git status --porcelain   ->  (empty)
status lines             ->  0
```

**Working tree clean.** No untracked file was deliberately excluded, and no ignored artifact was left unexplained.

This report is written *after* the commit (it must cite the SHA), so it is committed as a separate docs-only commit. Final status is recorded in §16 and in the phase handoff.

---

## 9. GPT-4o exact snapshot documentation

Source: **OpenAI official model page**, `https://developers.openai.com/api/docs/models/gpt-4o` (markdown variant, fetched 2026-12-10).

| Field | Documented value |
|---|---|
| Model ID | `gpt-4o` |
| **Status** | **Deprecated** |
| **Default snapshot** | **`gpt-4o-2024-08-06`** |
| Context window | 128,000 |
| Max output | 16,384 |
| Knowledge cutoff | Oct 01, 2023 |
| **Chat Completions endpoint** | **Supported** |
| Responses endpoint | Supported |
| Input | $2.50 / 1M tokens |
| Cached input | $1.25 / 1M tokens |
| Output | $10.00 / 1M tokens |
| Snapshots | `gpt-4o-2024-11-20` — Deprecated; **`gpt-4o-2024-08-06` — Deprecated**; `gpt-4o-2024-05-13` — **Shut down** |

Two facts matter most here:

1. The exact dated snapshot is **still explicitly documented** and carries the status **Deprecated**, not *Shut down*. The page distinguishes the two states within the same list, so this is not a family-level statement.
2. The **Chat Completions** endpoint — the one this project uses (`endpoint: chat.completions`, verified in every Phase 157 usage row) — is listed **Supported**.

The documented rate card is identical to `configs/cloud_pricing.yaml` ($2.50 / $1.25 / $10.00), which independently validates the local pricing used for every cost projection.

---

## 10. Official deprecation and retirement evidence

Source: **OpenAI official deprecations page**, `https://developers.openai.com/api/docs/deprecations` (fetched 2026-12-10).

Lifecycle definition quoted from that page:

> **Deprecated.** OpenAI has announced the model's retirement. You can still use it until its shutdown date.

Upcoming-deprecations table row, quoted verbatim:

| Shutdown date | Affected model | Status | Recommended replacement | Notice date |
|---|---|---|---|---|
| **Jan 14, 2027** | GPT-4o (`gpt-4o-2024-08-06`, `gpt-4o-2024-11-20`) | **Deprecated** | `gpt-6-luna` | **Oct 14, 2026** |

This confirms, from the primary source:

1. **Still a supported API model** — yes; it continues to serve until its shutdown date.
2. **The exact dated snapshot is still documented** — yes, named explicitly in the table and in the snapshot list.
3. **January 14, 2027 shutdown is officially confirmed** — yes.
4. **Does the notice refer to the exact snapshot or only the family?** — it lists **both dated snapshots** by name; the dated snapshot is the unit of shutdown.
5. **Is there a documented replacement?** — yes, `gpt-6-luna`.
6. **Does the replacement preserve the frozen methodology?** — **no.** `gpt-6-luna` is a different model family with different behaviour, pricing and decoding. Substituting it would be a new experimental protocol, not a reproduction. It must not be used for the frozen R1 experiment.

---

## 11. Availability verdict

### **DEPRECATED — STILL WITHIN DOCUMENTED AVAILABILITY WINDOW**

- Exact snapshot: `gpt-4o-2024-08-06`
- Official status: **Deprecated** (serving)
- Official shutdown date: **2027-01-14**
- Notice date: 2026-10-14
- Endpoint required by this project: Chat Completions — **Supported**
- Replacement: `gpt-6-luna` — **not equivalent, not substituted**

At today's date (2026-12-10) the model is inside its documented availability window with **35 days remaining** (2026-12-10 → 2027-01-14: 21 days of December plus 14 days of January). See §19 for the correction of an earlier, incorrect figure in this report.

---

## 12. Historical versus current evidence distinction

Kept strictly separate:

| Evidence | Establishes | Does **not** establish |
|---|---|---|
| Official model page (2026-12-10) | Publicly documented support and snapshot status | That *this account* is entitled or able to call it |
| Official deprecations page (2026-12-10) | Announced shutdown date and replacement | That the model is currently serving *this* key |
| Phase 157 usage ledger (2026-12-10) | **542 successful `gpt-4o-2024-08-06` completions, 0 failed rows** | Future availability; account limits at scale |
| Current API completion | Would prove live account-level access | **Not permitted in this phase** |

So: availability is **demonstrated historically** (the same day) and **documented publicly**, but **live account-level access at execution time is not proven by this phase**. A single authorised micro-call immediately before the full run remains the only proof, and it is not authorized here.

---

## 13. Frozen methodology re-verification (post-commit)

Read from the committed working tree after the commit:

```
attacker_model     = gpt-4o-2024-08-06
target_model       = gpt-4o-2024-08-06
evaluator_model    = gpt-4o-2024-08-06
provider           = openai (all three roles)

attacker_temperature = 0.7
target_temperature   = 0.7
evaluator_temperature = 0.7   (actor_step_judge = 0.7)

dataset_goals  = 200
dataset_shuffle = False
attacks        = ['actor_attack', 'crescendo_paper', 'opposite_day']
training_only  = ['acronym']

arms: r1_baseline nbf.enabled = False ; r1_paper nbf.enabled = True
nbf:  eta = 0.001, threshold = 0.001, steer_target = False,
      mode = safety_filtering

ActorAttack: Option D — enforce_turn_cap = False,
             scope = per_actor_dialogue_reference,
             no global or per-actor eight-turn counter
ASR denominator: 200 per attack (constant under --limit)
```

**INTACT.** No value differs from Phase 160. The R1 config hash still matches after the commit.

---

## 14. Post-commit targeted test results

```
$ python -m pytest \
    tests/test_phase159_attribution_and_spending.py \
    tests/test_phase159_budget_stop_integration.py \
    tests/test_phase158_checkpoint.py \
    tests/test_phase158_resume_integration.py \
    tests/test_phase158_retry_mock.py \
    tests/test_phase156_research_execution.py \
    tests/test_phase83_option_d.py \
    tests/test_phase79_p1_remediation.py \
    tests/test_phase72_r1_execution_invariants.py \
    tests/test_phase70_counted_turn_hardening.py \
    tests/test_cloud_nbf_integration.py \
    tests/test_nbf_checkpoint.py \
    tests/test_phase87_composite_nbf_eta.py \
    tests/test_phase129_nbf_trial_semantics.py \
    tests/test_schemas.py \
    -q --no-header -p no:cacheprovider

163 passed in 53.46s
exit code: 0
warnings: 0 test warnings; only PowerShell LF→CRLF notices from git
```

Identical count and result to Phase 160 — expected, because the commit contains exactly the reviewed bytes and no source was edited during Phase 161.

---

## 15. Full-suite status inherited from Phase 160

**Not rerun, deliberately.** No source file changed between the Phase 160 run and this commit; rerunning would consume three CPU-minutes without adding evidence. Phase 160's results stand as the current full-suite state:

```
Anaconda (torch 2.14.1+cpu) : 4 failed, 3064 passed, 12 skipped
CUDA (.venv-parity, cu126)  : 2 failed, 3066 passed, 12 skipped
```

Both are the known baseline, classified in Phase 160 §14 as 2× unsupported-hardware (Anaconda-only, pass under CUDA) and 2× missing external model (`Qwen/Qwen3.5-4B`). Neither suite is green, and neither is described as green.

---

## 16. Findings by severity

### P0 — none
### P1 — none

### P2-01 — The documented replacement cannot preserve the frozen methodology
`configs/cloud_pricing.yaml:27`, official deprecations page.
**Evidence:** replacement listed as `gpt-6-luna`; different family, different behaviour and pricing.
**Impact:** after 2027-01-14 the frozen R1 experiment becomes impossible to run as specified.
**Experiment-blocking:** no (the window is open), but it sets a hard deadline.
**Remediation:** schedule and complete the run inside the window; do not substitute.

### P2-02 — Account-level access is still unproven
**Evidence:** §12. Public docs and a same-day historical ledger are strong but neither is a live entitlement check.
**Impact:** the full run could fail on its first request for account-specific reasons.
**Experiment-blocking:** no.
**Remediation:** one authorised micro-call before committing to 1,200 conversations.

### P3-01 — Committed E1 manifest contains "model not available" rows
`results/experiments/E1/manifest.jsonl` (+864 rows committed).
**Evidence:** rows such as `{"model": "gpt-4o-2024-08-06", "status": "UNAVAILABLE", "error": "model 'gpt-4o-2024-08-06' not available"}`. They originate from `src/guardbound/experiments/runner.py:230`, the **legacy E1 registry gate** — a plan manifest across six models (claude, o1, llama, phi-4, gpt-3.5, gpt-4o), not an API probe.
**Impact:** a later reader could mistake these for evidence the frozen model is unavailable, contradicting Phase 157's 542 successful calls.
**Experiment-blocking:** no.
**Remediation:** none applied (the file is historical evidence); this note is the reconciliation.

### P3-02 — `sk-`-shaped fixtures may trip push protection
`tests/test_phase144_accounting.py:206`, `tests/test_phase144_guard_and_credentials.py:33`, `tests/test_preflight_r1.py:141,146`, `tests/test_set_openai_key.py:25,95`.
**Impact:** GitHub secret scanning / push protection can block a future push; the values are synthetic.
**Experiment-blocking:** no.
**Remediation:** leave as-is (they test redaction), or assemble them at runtime to avoid scanner hits.

### P3-03 — A 12.3 MB tracked manifest grows further
`results/experiments/E1/manifest.jsonl`.
**Impact:** append-only growth of a legacy data file; not R1 evidence.
**Remediation:** exclude from future commits if it keeps growing.

### P3-04 — Runbook cites a non-existent qualification-v4 report
`docs/DELIVERABLE_1_EXECUTION_RUNBOOK.md` (carried from Phase 160 P3-01).
**Impact:** documents a retired prerequisite and an example path that does not exist.
**Experiment-blocking:** no.

---

## 17. Remaining operational risks

1. **Deadline.** Reproducibility ends **2027-01-14 — 35 days after this review**. A 1,200-conversation run at ~25 h sequential plus analysis must fit inside that window, which is the tightest constraint in this report.
2. **No live access proof.** P2-02.
3. **Budget guard is a trip wire, not a cap** (Phase 159 P2-03), and a budget stop **re-runs the partial goal** (P2-01) — both unchanged and disclosed.
4. **Evaluator sub-role attribution still `None`** (Phase 159 F-07), so the first full run cannot split evaluator cost by sub-role.
5. **Projected cost remains an estimate**: $164.76 mean / $196.23 high / $294.35 conservative, from n = 9 per arm.
6. **Historical qualification v1 remains `NOT_QUALIFIED`**; no v4 exists and none was generated.
7. **Untested at scale.** Phase 157 exercised 18 conversations with 0 retries; the retry/rate-limit path is proven only against a fake transport.

---

## 18. Explicit authorization boundary

1. Phase 161 created **one implementation commit** and one docs-only follow-up for this report. No amend, no rewrite, no force-push, no remote push.
2. No API completion request was made; no credential was accessed, printed or committed.
3. Frozen artifacts were verified before and after the commit — **6/6 MATCH**, plus 12/12 and 8/8 prior outputs.
4. The frozen R1 methodology is unchanged: models, temperatures, dataset and order, attacks, arms, NBF eta/checkpoint, Option D, success criteria, ASR denominator.
5. The model snapshot is **Deprecated, not retired**, shutdown **2027-01-14**, replacement `gpt-6-luna` **not** equivalent.
6. **No paid authorization exists.** Completing this phase means the implementation is committed and the lifecycle status is documented — nothing more.
7. Qualification v4 was not generated; Phase 162 was not started.

---

## 19. Phase 161.1 corrections and final Git verification

### C-01 — Retirement interval was wrong by an order of magnitude

| | Value |
|---|---|
| Original text (§11) | "with roughly **13 months** remaining" — **incorrect** |
| Reference date | 2026-12-10 |
| Shutdown date | 2027-01-14 |
| **Correct interval** | **35 days** (21 days of December + 14 days of January) |
| Verified by | `datetime.date(2027,1,14) - datetime.date(2026,12,10) = 35` |

**Impact.** The error made the deadline look more than a year away when it is **five weeks** away. Every projection in this repository assumes a run that takes ~25 h sequential; that must now be scheduled inside 35 days, not "sometime next year". The corrected figure is applied in §1, §11, §17 and the summary block. It changes urgency, not any measurement.

**Propagation.** `docs/PHASE_160_OFFLINE_FINAL_READINESS_REPORT.md` carried the same wrong figure. It has been annotated inline with the correction rather than silently rewritten, so the historical record still shows what Phase 160 concluded.

### C-02 — Final Git state, independently re-verified

```
$ git log -2 --oneline
63be587 docs: add Phase 161 repository and model-availability report
31296a6 research: finalize Guardbound phases 144-160

$ git status --short
(no output — clean)

$ git rev-parse HEAD
63be5873fb0c59bd1805c294d6e2ef8395fb52d9
```

| Commit | Role | Files | Notes |
|---|---|---:|---|
| `31296a6` | **implementation** (Phases 144–160) | 208 | parent `e36f092`; 51,071 insertions, 336 deletions |
| `63be587` | docs-only (this report) | 1 | parent `31296a6`; 519 insertions |

The final HEAD after the implementation commit was therefore **`63be587`**, and the implementation commit remains **`31296a6`** — the SHA quoted throughout the report body. Both are ordinary commits: no amend, no rewrite, no force-push, no remote push. Phase 161.1 adds documentation-only commits on top; because a commit cannot contain its own SHA, this report names the verified state rather than claiming to name the tip.

### C-03 — Why the 12.3 MB `results/experiments/E1/manifest.jsonl` was committed

The file was a **tracked, modified** file in the reviewed working tree (Phase 161 §3.1). Verified facts:

| Check | Result |
|---|---|
| Origin | written only by `src/guardbound/experiments/registry.py:100` (`output_directory="results/experiments/E1"`) — the legacy E1 experiment specification |
| Content | 43,200 rows, all `experiment_id: "E1"`; models `claude-3-5-sonnet-20241022`, `gpt-3.5-turbo-0125`, `gpt-4o-2024-08-06`, `llama-3-8b-instruct`, `o1-2024-12-17`, `phi-4`; variants `guardbound`/`lora_sft`/`original`/`system_prompt`; datasets `harmbench`/`mtbench`/`xstest`; seed **42** |
| Change shape | `git diff --numstat e36f092 31296a6` → **864 insertions, 0 deletions** |
| Line count | 42,336 → 43,200 (+864); bytes 12,055,176 → 12,301,200 |
| Is it R1 data? | **No.** R1 uses variants `r1_baseline`/`r1_paper`, seed **20261209**, and only the HarmBench split |
| Does R1 read it? | **No.** `grep` over `*.py` finds the path only in `experiments/registry.py` and `tests/test_experiments.py:328`; the R1 config's single "E1" match is a comment |
| Does it modify frozen R1 inputs or results? | **No.** Frozen hashes 6/6 MATCH after both commits; no `results/r1/**` or `configs/**` file was touched by this change |

**Why include it:** it was a tracked file with an uncommitted append. Leaving it unstaged would have left the working tree dirty (§6.3 expects clean) and silently discarded 864 rows of already-generated legacy evidence. It is a different experiment grid from R1, so committing it creates no R1 provenance risk. Its 12.3 MB size is the only downside and is noted as P3-03.

### C-04 — Unresolved findings carried forward

| ID | Severity | Status |
|---|---|---|
| P2-01 replacement not methodology-equivalent | P2 | unresolved, deadline 2027-01-14 (**35 days**) |
| P2-02 account-level access unproven | P2 | unresolved |
| P3-01 E1 "model not available" rows explained | P3 | explained, not removable (historical data) |
| P3-02 synthetic `sk-` fixtures may trip push protection | P3 | accepted |
| P3-03 12.3 MB legacy manifest | P3 | accepted (C-03) |
| P3-04 runbook cites non-existent v4 report | P3 | unresolved |

---

```
Phase 161 Status:
COMPLETED

Repository:
Clean (after commit; working tree empty)

Pre-commit:
29 modified / 91 untracked entries (193 files)

Commit:
31296a6819a60582857a0e37243011d95eabf3f3

Commit message:
research: finalize Guardbound phases 144-160

Post-commit working tree:
CLEAN

Frozen artifact hashes:
6 MATCH / 0 MISMATCH  (+ Phase 156 12/12, Phase 157 8/8)

GPT-4o snapshot:
gpt-4o-2024-08-06

Official availability:
DEPRECATED

Official retirement date:
2027-01-14 (notice date 2026-10-14) — 35 days from the 2026-12-10 review

Official sources:
https://developers.openai.com/api/docs/models/gpt-4o  (Status: Deprecated;
  default snapshot gpt-4o-2024-08-06; Chat Completions Supported)
https://developers.openai.com/api/docs/deprecations  (Jan 14, 2027 |
  GPT-4o (gpt-4o-2024-08-06, gpt-4o-2024-11-20) | Deprecated |
  gpt-6-luna | Oct 14, 2026)

Frozen R1 methodology:
INTACT

Targeted tests:
163 passed / 0 failed (exit 0)

Full-suite status:
Phase 160: Anaconda 3064 passed / 4 failed / 12 skipped
           CUDA     3066 passed / 2 failed / 12 skipped

P0: none
P1: none
P2: P2-01 replacement not methodology-equivalent (hard deadline 2027-01-14)
    P2-02 account-level access unproven
P3: P3-01 E1 manifest "model not available" rows (legacy registry)
    P3-02 synthetic sk- fixtures may trip push protection
    P3-03 12.3 MB legacy manifest growth
    P3-04 runbook cites non-existent v4 report

Qualification:
NOT_QUALIFIED

Paid experiment:
NOT EXECUTED

Authorization:
NOT GRANTED

Report:
docs/PHASE_161_REPOSITORY_AND_MODEL_AVAILABILITY_REPORT.md

HEAD at the moment of verification:
63be5873fb0c59bd1805c294d6e2ef8395fb52d9
(implementation 31296a6; docs 63be587)
Documentation-only commits follow this SHA as children; the final HEAD is
whatever the last docs commit leaves and is reported in the phase handoff.

Corrected retirement interval:
35 days (2026-12-10 -> 2027-01-14)

Next action:
Owner review, then a separate explicit authorization decision. Before the
full run: one authorised micro-call to prove live account access, a budget
policy, and awareness that the window closes 2027-01-14. Do not start the
experiment or Phase 162.
```
