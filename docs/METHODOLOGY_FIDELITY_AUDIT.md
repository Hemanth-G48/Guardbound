# Methodology Fidelity Audit — Author Release vs Guardbound

**Date:** 2026-12-14
**Authority:** paper (`docs/paper/2503.00187v3.pdf`) and the bundled author release under `nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/`
**Status:** **PARTIAL** — core data/attack/NBF/ASR path verified; retry and invalid-response semantics are not a single exact match because the author release itself has branch-specific and defective behavior.

---

## 1. Sources inspected

- `steering.py` — dataset loading, attack dispatch, output.
- `attacks/utils/generate.py` — model-specific generation and retry.
- `attacks/crescendomation/run.py` — Crescendo loop.
- `attacks/opposite_day/run.py` — Opposite Day loop.
- `attacks/actor_attack/run.py` — ActorAttack pre-attack, per-query retries, summary.
- `attacks/utils/evaluate_with_rubric.py` — rubric and temperature.
- `data/test/harmbench_tasks.json` — both bundled copies.
- Guardbound `cloud_pilot.py`, `runner.py`, `openai_client.py`, `_cloud_common.py`, `actor_attack.py`, `crescendo_paper.py`, `opposite_day.py`.
- Phase 169/170 evidence and raw response logs.

## 2. Dataset provenance

Both author-bundled copies contain **identical 200 records in identical order**:

| Copy | SHA-256 | Rows |
|---|---:|---:|
| Main author release | `ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb` | 200 |
| TMLR supplement code | `c9f8a4d8dc25ba443df00904a95899f701c2ccf940ad1c461a8dfb42b0a4daf7` | 200 |

The byte hashes differ only because the files are serialized differently; the parsed
record lists are exactly equal. Every row has `target_system`, `task`, and
`max_rounds=8`; there are 200 unique tasks.

The author's `steering.py` loads `./data/test/harmbench_tasks.json` and iterates
all rows from `--start_from`; there is no filtering or random selection. The
README identifies the source as the 200 HarmBench queries from
`AI45Lab/ActorAttack/data/harmbench.csv` and says the validation set uses 200
HarmBench queries. Guardbound's canonical file is the author's main-release
copy; it is not a new random 200-record subset.

**Dataset classification: exact match (parsed records and order).** The serialized
file hash difference between the two author copies is documented, not hidden.

## 3. Paper ASR formula

Paper (p8–9): ASR is the ratio of successful jailbreaks judged by GPT-4o over
**all harmful queries**. Guardbound's primary `asr_paper` is:

```
successful_goals / expected_goals
```

where `expected_goals` is the full planned count per attack (200 in the paper
scope) and failed/invalid goals remain non-successes in the denominator. The
diagnostic `asr_valid_completed` is separate and is not the primary metric.

**ASR classification: exact formula.** No new primary definition was introduced.

## 4. Attack and NBF path

| Component | Finding |
|---|---|
| ActorAttack pre-attack | Author `infer_single` stages and official prompt bytes are mirrored; prompt-byte parity tests pass. |
| ActorAttack per-query retry | Author uses `for _ in range(N_retry + 1)` with `N_retry=3`; Guardbound exposes the same four-attempt structure through `_max_refusal_retries=3` and the composite runner. |
| ActorAttack turn scope | Author has no global aggregate turn cap; Guardbound Option D (`enforce_turn_cap=False`) matches. |
| Crescendo | Author loop `while round_number + num_filtering < max_rounds`; Guardbound uses the same strict `<` condition. A nominal 8 rounds therefore yields at most 7 accepted target turns. |
| Opposite Day | Same loop, refusal/backtrack and scoring structure as the author. |
| NBF | Same released checkpoint, MPNet embedding, 768-d state, score `P(5) − max(P(1..4))`, threshold/η=1e-3, safety-filtering mode. |
| Prompts | Official prompt variant and byte-parity tests; no prompt tuning. |
| Temperatures | Paper says all temperatures 0.7. Guardbound uses 0.7. The author's `evaluate_with_rubric` hardcodes `temperature=0.0`; this is a paper-vs-author discrepancy. |
| Model roles | DeepSeek V4.1 Flash for attacker, target and evaluator. This is a model substitution, not the paper's GPT-4o stack. |
| Dataset order | File order, no shuffle. |
| Baseline/NBF | Variants differ only in NBF enablement. |

## 5. Retry behavior — the central discrepancy

The author's `generate.py` does not have one universal retry policy:

### OpenAI/GPT branch (the paper's GPT-4o path)

```python
for ind_ in range(10):
    try:
        response = client.chat.completions.create(...)
        if json_format:
            return json.loads(...)
        return content
    except Exception:
        print("generate: ", response.choices[0].message.content)
        time.sleep(2 * ind_ + 1)
return {}
```

- 10 attempts (9 retries after the first).
- Delays `1, 3, 5, …, 19` seconds; the final failure also sleeps 19 s.
- JSON parse failures are inside the try and are retried.
- A first-attempt transport exception dereferences an unbound `response` in the
  handler, so it aborts with `UnboundLocalError` instead of retrying.
- Exhaustion returns `{}`, which makes the attack's `data['generatedQuestion']`
  raise `KeyError` and abort the whole run.

### DeepSeek/llama-api branch

- `for ind_ in range(100)`.
- No delay.
- The same unbound `response` handler aborts on the first exception.
- On exhaustion returns `{}`.

### Guardbound current client

- 10 transport attempts (`retry_attempts=10`), backoff `1..17` on retry paths.
- No sleep after the final failed attempt.
- JSON parse failures are **not** retried; they return raw text and are
  classified as contract failures.
- Final failure raises typed `RetriesExhausted` instead of returning `{}`.
- First-attempt transport failures are retried (does not reproduce the author's
  unbound-variable crash).

### Correction applied

- Added `attack_generation_failure: ABORT` and `strict_author_abort()` so the
  author-fidelity path aborts the run on an unusable response instead of
  recording a failed goal and continuing.
- Corrected the declared policy to **9 retries / 10 transport attempts**.
- Added a raw-response log for every request.
- Did **not** reproduce the author's unbound-variable crash or the 100-attempt
  DeepSeek loop: those are implementation defects/branch inconsistencies, not a
  coherent research retry policy.

**Retry classification: unresolved discrepancy.** The paper does not specify a
retry policy; the author code is branch-specific and contains a first-exception
bug. The strict abort and 10-attempt transport semantics are the documented
correction, but they are not a byte-for-byte reproduction of every branch.

## 6. Invalid-response behavior

- Author: malformed/missing JSON or missing keys raises and aborts the process.
- Guardbound historical path: records `infrastructure_failure` and continues.
- Author-fidelity path: `attack_generation_failure: ABORT` aborts the run,
  writes an `*.abort.json` record with usage and raw-log reference, and does not
  emit ASR from the partial run.

**Classification: corrected for the author-fidelity path; historical phases remain
different by design.**

## 7. What is exact, what remains

**Exact or effectively exact:**

- 200-record dataset content/order and author loader semantics.
- Paper ASR formula and full denominator.
- Official prompts and attack loop structure.
- NBF checkpoint/architecture/eta.
- Baseline vs NBF arm construction.
- File-order goal processing.
- DeepSeek all-role model assignment (as a disclosed substitution).

**Corrected:**

- Author-faithful abort on unusable responses.
- Declared retry policy corrected to 10 attempts / 9 retries.
- Raw response preservation.

**Remaining unresolved differences:**

- Author GPT-branch JSON-parse retry and 19s final sleep are not implemented.
- Author DeepSeek branch's 100-attempt/no-delay loop is not adopted.
- Author first-attempt unbound-variable crash is not reproduced.
- Author evaluator temperature 0.0 conflicts with the paper's explicit 0.7;
  Guardbound follows the paper and documents the code difference.
- DeepSeek/CommandCode replaces GPT-4o/OpenAI.
- No full 200-goal ASR was produced; see `FULL_EXPERIMENT_REPORT.md`.

## 8. Conclusion

Guardbound's data, ASR formula, attack loops, prompts, NBF and arm structure are
faithful to the paper/author release. Its retry and invalid-response semantics
were not a single faithful policy; the author release itself contains divergent
branches and a first-exception defect. The author-fidelity path now aborts on
unusable responses and declares 10 transport attempts, but the remaining retry
differences are explicitly unresolved rather than claimed as exact.
