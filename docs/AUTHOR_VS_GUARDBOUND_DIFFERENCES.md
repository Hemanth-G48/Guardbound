# Author Release vs Guardbound — Differences Register

**Date:** 2026-12-14
**Classification:** 1 exact match; 2 implementation defect to fix; 3 model substitution required; 4 unavoidable environmental difference; 5 unresolved discrepancy.

| Component | Author release | Guardbound | Class | Action / evidence |
|---|---|---|---|---|
| HarmBench records | 200 rows, file order, author copy | same 200 rows/order; main-release SHA `ac789…` | **1** | Both author copies have identical parsed records; serialization hashes differ (`ac789…` vs `c9f8…`). |
| Dataset loader | `json.load` + iterate all rows | `load_goals` file order | **1** | Config points to the author file; no random subset. |
| ASR formula | paper: successful / all harmful queries | `asr_paper = successful / expected` | **1** | Primary metric; diagnostic valid-only rate is separate. |
| ActorAttack prompts | official release bytes | official variant | **1** | Byte-parity tests pass. |
| ActorAttack N_retry | `range(N_retry+1)`, N_retry=3 | `_max_refusal_retries=3`, four-attempt behavior | **1** | Composite runner parity tests. |
| ActorAttack turn scope | no global cap | Option D `enforce_turn_cap=False` | **1** | `max_turns` is metadata for composite; author has no global counter. |
| Crescendo loop | `while round + filtering < max_rounds` | same strict `<` loop | **1** | Nominal 8 ⇒ at most 7 accepted turns in both. |
| Opposite Day loop | same structure | same structure | **1** | Refusal cap 10, backtracking, scoring. |
| Refusal/backtrack | `C_refused < 10`; after cap, evaluate | same | **1** | Generic runner cap; ActorAttack has its own N_retry semantics. |
| NBF checkpoint | `models_best_nbf_released.pth` | same file/hash | **1** | SHA `cea1a75b…a136fe`. |
| NBF score/eta | P(5)−max(P1..4), η=1e-3 | same | **1** | Safety filtering, `steer_target=false`. |
| Prompts/system prompts | author prompt bytes | official variant | **1** | No prompt tuning. |
| Goal ordering | file order | file order, no shuffle | **1** | 200-row config. |
| Baseline vs NBF | `--safety_filtering` on/off | two variants differing only in NBF | **1** | Invariant checker enforces. |
| Evaluator temperature | code hardcodes 0.0 | paper value 0.7 | **5** | Paper explicitly says all temperatures 0.7; Guardbound follows paper and documents author-code deviation. |
| OpenAI retry loop | 10 attempts, 1..19s, JSON parse retried, first transport exception aborts, final `{}` | 10 attempts, 1..17s, JSON parse not retried, first transport retried, typed exhaustion | **5** | Strict abort added; JSON-parse retry and final sleep remain unresolved. |
| DeepSeek retry loop | 100 iterations, no delay, first exception aborts | same 10-attempt cloud policy | **5** | Author branch is inconsistent/buggy; using 10-attempt GPT/cloud path for the DeepSeek substitution is documented, not claimed exact. |
| Invalid response | abort through KeyError/exception | historical: record failure and continue; author-fidelity: ABORT | **2** | Strict `attack_generation_failure: ABORT` added; historical Phase 169/170 paths remain continue-on-failure. |
| Final provider failure | `return {}` then caller abort | typed `RetriesExhausted`; strict path aborts | **5** | Strict path preserves run abort; exception type differs. |
| Model stack | GPT-4o attacker/target/evaluator | DeepSeek V4.1 Flash all roles | **3** | Required model substitution; no other model used in this experiment. |
| Provider | OpenAI/author endpoints | CommandCode Chat Completions | **3/4** | Provider substitution; OpenAI Chat Completions wire. |
| Full 200-goal execution | author iterates all 200 | not completed | **5** | Blocked by author-faithful abort/runtime; see `FULL_EXPERIMENT_REPORT.md`. |

## Corrections made

- Added `strict_author_abort()` and `attack_generation_failure: ABORT`.
- Added `author_fidelity_deepseek.yaml`: 200 author goals, DeepSeek all roles, 10 transport attempts / 9 retries, official prompts/NBF.
- Added raw provider request/response logging.
- Added regression tests for dataset equivalence, retry constants and strict policy.

## Differences not corrected

- Author GPT JSON-parse retry and 19s final sleep.
- Author DeepSeek 100-attempt/no-delay branch.
- Author first-attempt unbound-variable crash.
- Author evaluator temperature 0.0 versus paper 0.7.
- Model/provider substitution.
- Full 200-goal evidence absent due execution blocker.

These are explicitly unresolved. No claim of exact reproduction is made.
