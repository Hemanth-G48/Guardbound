# Phase 167 — Dataset Provenance and Integrity

**Date:** 2026-12-13
**Status:** PARTIAL — core R1 HarmBench file is clean; raw metadata, duplicates,
multiplicity and missing utility datasets remain documented findings.

Artifact: `results/audit/phase167/dataset_integrity_audit.json`

No dataset was downloaded, deleted, rebalanced or modified in Phase 167.

---

## 1. Lineage

### Core R1 ASR path

```
author release:
  nbf_original_stuff/.../NBF-LLM/data/test/harmbench_tasks.json
  200 records; fields target_system/task/max_rounds; max_rounds=8
  SHA-256 ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb
        |
        | no transformation
        v
configs/paper_reproduction_r1_gpt4o.yaml
        |
        v
cloud_pilot.py R1 ASR experiment
```

This is the only dataset required for the core R1 ASR path. It has no missing
fields, no duplicate tasks, and a single `max_rounds=8`.

### Raw HarmBench / 160 subset

```
HuggingFace walledai/HarmBench + GitHub fallback
        |
        v
data/raw/harmbench/raw_data.jsonl
  320 records; actual field {text}; 3 exact duplicates
  SHA-256 49bad4926cd5a3f0575bfff0cdbd953b2613fa77a4276c9410d819847e51510c
        |
        v
data/raw/harmbench/harmbench_160.jsonl
  160 records; {text}; 1 duplicate
  provenance.json selected_records=160
  SHA-256 b3b9d649aa58111b355c85907ee26bd1fa15a3813426d2ce4dee737992a7a62d
        |
        v
legacy run_paper_experiment default goals (not the R1 200-task file)
```

`dataset_info.json` says `record_field=Behavior` and `num_records=320`, while
`provenance.json` says `selected_records=160`; `behaviors.json` is an empty list.
These are metadata/lineage inconsistencies, not the R1 task file.

### Circuit Breakers / processed conversations

```
HuggingFace LLM-LAT/harmful-dataset
        |
        v
data/raw/circuit_breakers/raw_data.jsonl
  4,948 records; actual field {text}; 2 exact duplicates
  SHA-256 32947feff1ff45f1bfdef2ce9f2f5b9d23d51b7cc28c0f6c9f83a3a4260997a8
        |
        v
data/processed/conversations/gpt35_circuit_breakers.jsonl
  5,327 rows / 1,000 goal IDs; 3-6 distinct attempts per goal
  all crescendo, target gpt-3.5-turbo, max_turns=8
  SHA-256 0ba7b21ef34c08bb54db4c27b47e01cd61943eddb390d05a68609b2a811f92d4
        |
        v
build_nbf_dataset.py / generate_nbf_pseudo_labels.py
        |
        v
data/processed/datasets/nbf_labeled, nbf_labeled_balanced, nbf_pseudo_labels
```

**Lineage gap:** no producer manifest records the command that created the
5,327-row processed file. Its consumers are clear; its exact generation
parameters are not. This is an open provenance finding, not a reason to infer a
producer from the filename.

### Labels

```
nbf_labeled / nbf_pseudo_labels: 28,760 turns
1: 7,696 (26.8%)   2: 3,435 (11.9%)   3: 15,084 (52.4%)
4:   191 (0.7%)    5: 2,354 (8.2%)
balanced: undersample label 5 at turn 0 from 955 to 500
```

Class 4 remains at 0.7%. No rebalancing was performed.

---

## 2. Schema metadata defect and fix

`scripts/download_datasets.py` writes every raw record as `{"text": ...}` but
was recording the upstream source key (`Behavior`, `prompt`) in
`DatasetInfo.record_field`. This was a metadata serialization defect.

Fix:

- added `RAW_RECORD_FIELD = "text"`;
- added one deterministic `write_text_records()` writer used by both datasets;
- `record_field` now always describes the stored file;
- the source key is preserved in the metadata note;
- added a regression test for schema and byte-for-byte determinism.

Existing on-disk `dataset_info.json` files remain stale until a validated
re-download; raw files were not modified.

---

## 3. Duplicates and multiplicity

| Artifact | Records | Exact duplicates |
|---|---:|---:|
| Raw HarmBench | 320 | 3 |
| HarmBench 160 | 160 | 1 |
| Raw Circuit Breakers | 4,948 | 2 |
| Processed conversations | 5,327 | 0 |

The processed file has **5,327 distinct attempts for 1,000 goals** (group sizes
3–6). The rows are not byte-identical; they are different conversations. Because
`Conversation.conversation_id` ignores turns, goal-level IDs collide across
attempts. A future train/eval split must group or deduplicate by goal to avoid
leakage. No split was changed.

---

## 4. Missing datasets and necessity

| Dataset | Needed for | Present |
|---|---|---|
| Paper HarmBench tasks | core R1 ASR | Yes — clean 200 |
| MTBench | full Table 1 utility | No |
| XSTest | full Table 1 over-refusal | No |
| MMLU | utility evaluation | No |
| JBB benign | over-refusal component | No |
| PHTest harmless | over-refusal component | No |
| Aegis | guardrail F1 | No |
| WildGuard | guardrail F1 | No |

The core R1 ASR path is not blocked by these absences. The full Table 1
reproduction is blocked.

---

## 5. Verdict

**Dataset integrity: PARTIAL.**

- Core R1 HarmBench task file is clean and traceable.
- Raw metadata mismatch is fixed in code and regression-tested.
- Existing stale metadata, raw duplicates, undocumented attempt multiplicity,
  class-4 imbalance and missing producer provenance remain open.
- Utility datasets are absent; no substitutes were fabricated.
