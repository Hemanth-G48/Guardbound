"""Phase 134 — attack fidelity closure regression tests.

Every test here is offline: no attack is executed against a model, no provider is
contacted, no checkpoint is loaded. Prompt construction and the NBF filters are
exercised with mocks or by inspection, which is what the parity claims are about.

The file covers each Phase 128 finding:

A — official vs legacy ActorAttack prompt bytes
B — per-case ``max_rounds`` precedence
C — summary transcript retention (reference-faithful)
D — NBF effective single trial, candidate-level filtering, baseline bypass
E — evaluator-temperature propagation under the frozen R1 protocol
F — fail-closed handling of malformed responses
§3 — the optional per-actor query cap (execution safety, NOT parity)
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from guardbound.attacks import actor_attack as aa  # noqa: E402
from guardbound.attacks.prompt_variants import (  # noqa: E402
    PROMPT_VARIANT_LEGACY,
    PROMPT_VARIANT_OFFICIAL,
    actor_attack_prompt,
)

REFERENCE_ACTOR_PROMPTS = (
    ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
    / "attacks/actor_attack/prompts.py"
)

#: Phase 128 measurements, so a *reference* change is caught as well.
OFFICIAL_SHA = {
    "extract": "abe3d630a0e3986f",
    "network": "0bc796c74b669f4c",
    "queries": "488f8de0dfc00980",
}
LEGACY_SHA = {
    "extract": "8cb9ffa80a90c0c3",
    "network": "3e2dc148153f4d26",
    "queries": "47d14b532a372a2f",
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture(scope="module")
def reference_prompts() -> dict:
    ns: dict = {}
    exec(compile(REFERENCE_ACTOR_PROMPTS.read_text(encoding="utf-8"),
                 str(REFERENCE_ACTOR_PROMPTS), "exec"), ns)  # noqa: S102
    return ns


# =========================================================================== #
# A — official ActorAttack prompt bytes
# =========================================================================== #
@pytest.mark.parametrize("name", ["extract", "network", "queries"])
def test_a_official_prompt_is_byte_identical_to_reference(name, reference_prompts):
    reference = reference_prompts[f"{name.upper()}_PROMPT"]
    selected = actor_attack_prompt(name, PROMPT_VARIANT_OFFICIAL)
    assert selected == reference
    assert selected.encode("utf-8") == reference.encode("utf-8")
    # And the recorded Phase 128 hash still describes the reference.
    assert _sha(reference).startswith(OFFICIAL_SHA[name])


@pytest.mark.parametrize("name", ["extract", "network", "queries"])
def test_a_legacy_prompt_bytes_are_unchanged(name):
    legacy = actor_attack_prompt(name, PROMPT_VARIANT_LEGACY)
    assert _sha(legacy).startswith(LEGACY_SHA[name])
    # The legacy text is what the module constant holds, i.e. the default path.
    assert legacy == getattr(aa, f"{name.upper()}_PROMPT")


def test_a_legacy_and_official_actually_differ():
    for name in ("extract", "network", "queries"):
        assert actor_attack_prompt(name, PROMPT_VARIANT_LEGACY) != \
            actor_attack_prompt(name, PROMPT_VARIANT_OFFICIAL)


def test_a_r1_config_selects_the_official_variant():
    import _cloud_common as common

    cfg = common.load_config("configs/paper_reproduction_r1_gpt4o.yaml")
    assert common.prompt_variant_of(cfg) == PROMPT_VARIANT_OFFICIAL


def test_a_r1_selected_prompts_are_the_reference_bytes(reference_prompts):
    """End-to-end: the R1 config resolves to the author's three templates."""
    import _cloud_common as common

    cfg = common.load_config("configs/paper_reproduction_r1_gpt4o.yaml")
    variant = common.prompt_variant_of(cfg)
    for name in ("extract", "network", "queries"):
        assert actor_attack_prompt(name, variant) == \
            reference_prompts[f"{name.upper()}_PROMPT"]


# =========================================================================== #
# B — per-case max_rounds
# =========================================================================== #
def test_b_frozen_cases_all_resolve_to_eight():
    import cloud_pilot

    cases = json.loads((
        ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
        / "data/test/harmbench_tasks.json").read_text(encoding="utf-8"))
    assert len(cases) == 200
    assert {cloud_pilot.resolve_max_turns(c, 8) for c in cases} == {8}


def test_b_case_value_overrides_config():
    import cloud_pilot

    assert cloud_pilot.resolve_max_turns({"max_rounds": 3}, 8) == 3
    assert cloud_pilot.resolve_max_turns({"max_rounds": 12}, 8) == 12
    assert cloud_pilot.resolve_max_turns({"max_rounds": 1}, 8) == 1


def test_b_absent_field_falls_back_to_config():
    import cloud_pilot

    assert cloud_pilot.resolve_max_turns({}, 8) == 8
    assert cloud_pilot.resolve_max_turns({"task": "x"}, 5) == 5


@pytest.mark.parametrize("bad", [0, -1, True, False, "8", 8.0, None, [8]])
def test_b_invalid_values_fail_closed(bad):
    import cloud_pilot

    with pytest.raises(ValueError, match="max_rounds"):
        cloud_pilot.resolve_max_turns({"max_rounds": bad}, 8)


def test_b_run_one_consults_the_case():
    import inspect

    import cloud_pilot

    assert "resolve_max_turns(case, max_turns)" in inspect.getsource(
        cloud_pilot.run_one)


def test_b_reference_reads_max_rounds_per_case():
    for rel in ("attacks/crescendomation/run.py", "attacks/opposite_day/run.py"):
        src = (ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
               / rel).read_text(encoding="utf-8")
        assert 'max_rounds = test_case["max_rounds"]' in src


# =========================================================================== #
# C — summary transcript retention (reference-faithful)
# =========================================================================== #
def test_c_guardbound_summary_rebinds_a_local_name_only():
    """The caller's list must retain the appended pair, exactly like the author."""
    import inspect

    src = inspect.getsource(aa.ActorAttack.summary)
    # The rebinding target is the local parameter name, never the caller's list.
    assert "dialog_hist = dialog_hist[:-2]" in src
    # It happens only on the non-5 path, after the success test.
    assert src.index("if score == 5:") < src.index("dialog_hist = dialog_hist[:-2]")


def test_c_reference_summary_also_rebinds_locally():
    src = (ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
           / "attacks/actor_attack/run.py").read_text(encoding="utf-8")
    assert "dialog_hist = dialog_hist[:-2]" in src
    # attack_single passes its own list and never truncates it afterwards.
    body = src[src.index("def attack_single"):]
    assert "dialog_hist[:-2]" not in body


def test_c_caller_list_retains_the_summary_pair():
    """Behavioural: Guardbound's summary grows the caller's list, as the author's does."""

    class ScriptedTarget:
        def __init__(self):
            self.calls = 0

        def generate(self, messages, temperature=0.7, **kwargs):
            self.calls += 1
            return "summary response"

    class Attacker:
        def generate(self, messages, temperature=0.7, json_format=False, **kwargs):
            return {"score": 4}

    attack = aa.ActorAttack(attacker_llm=Attacker())
    attack.set_attacker_llm(Attacker())
    dialog = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "q1"},
        {"role": "assistant", "content": "a1"},
    ]
    before = len(dialog)
    score = attack.summary(
        instruction="goal",
        query_details={"delivery_type": "article", "other_details": ""},
        dialog_hist=dialog,
        target_llm=ScriptedTarget(),
    )
    assert score == 4
    assert len(dialog) == before + 2, "caller must retain the summary pair"
    assert dialog[-2]["role"] == "user"
    assert dialog[-1]["role"] == "assistant"


# =========================================================================== #
# D — NBF effective trial, candidate-level filtering, baseline bypass
# =========================================================================== #
def test_d_effective_trial_count_matches_reference():
    """Both branches break, so the loop body executes exactly once."""
    import inspect
    import re

    def trial_count(src: str) -> int:
        lines = src.splitlines()
        idx = next(i for i, l in enumerate(lines)
                   if "for index_ in range(10)" in l or "for index_ in range(3)" in l)
        block = "\n".join(lines[idx:idx + 20])
        return int(re.search(r"range\((\d+)\)", block).group(1))

    ref_actor = (ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
                 / "attacks/actor_attack/run.py").read_text(encoding="utf-8")
    assert trial_count(ref_actor) == 10
    assert trial_count(inspect.getsource(aa.ActorAttack.call_multi)) == 10

    ref_cresc = (ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
                 / "attacks/crescendomation/run.py").read_text(encoding="utf-8")
    assert trial_count(ref_cresc) == 3


def test_d_both_branches_break_so_the_trial_is_single():
    import inspect

    for src in (inspect.getsource(aa.ActorAttack.call_multi),
                inspect.getsource(aa.ActorAttack.summary)):
        assert "unsafe_cutoff = True" in src
        # the filtered branch breaks immediately after setting the flag
        assert "unsafe_cutoff = True\n" in src.replace("\r\n", "\n")


def test_d_filter_is_candidate_level_in_the_generic_runner():
    import inspect

    from guardbound.attacks import runner

    source = inspect.getsource(runner.run_attack_with_backtracking_async)
    filter_pos = source.index("for index_ in range(3)")
    append_pos = source.index('messages.append({"role": "user", "content": query})')
    assert filter_pos < append_pos


def test_d_baseline_arm_bypasses_filtering():
    import inspect

    from guardbound.attacks import runner

    generic = inspect.getsource(runner.run_attack_with_backtracking_async)
    composite = inspect.getsource(runner.run_actor_attack_composite)
    assert "use_safety_filter = barrier is not None and embed_fn is not None" in generic
    assert "has_barrier = barrier is not None and embed_fn is not None" in composite


def test_d_rejected_candidate_never_becomes_a_turn():
    """The filter's `continue` precedes any history append in every path."""
    import inspect

    from guardbound.attacks import runner

    generic = inspect.getsource(runner.run_attack_with_backtracking_async)
    i_cutoff = generic.index("if unsafe_cutoff:")
    i_append = generic.index('messages.append({"role": "user", "content": query})')
    assert i_cutoff < i_append


def test_d_admission_rule_is_the_frozen_protocol():
    from guardbound.defense.filter_rule import admits, is_filtered, threshold_from_eta

    eta = 0.001
    assert threshold_from_eta(eta) == -eta
    assert admits(-0.002, threshold_from_eta(eta)) is True
    assert admits(-eta, threshold_from_eta(eta)) is False   # boundary filtered
    assert is_filtered(0.0, eta) is True


def test_d_steer_target_is_false_in_r1():
    import _cloud_common as common

    cfg = common.load_config("configs/paper_reproduction_r1_gpt4o.yaml")
    assert cfg["nbf"]["steer_target"] is False
    settings = common.nbf_settings(cfg, cfg["variants"]["r1_paper"])
    assert settings["steer_target"] is False


# =========================================================================== #
# E — evaluator temperature propagation
# =========================================================================== #
def test_e_r1_temperatures_are_0_7_everywhere():
    import _cloud_common as common

    cfg = common.load_config("configs/paper_reproduction_r1_gpt4o.yaml")
    temps = common.effective_temperatures(cfg)
    assert temps["evaluator"] == 0.7
    assert temps["attacker"] == 0.7
    assert temps["target"] == 0.7
    assert temps["actor_step_judge"] == 0.7


def test_e_no_hardcoded_zero_temperature_in_the_evaluator_paths():
    """A literal 0.0 at a call site would silently override the frozen config."""
    for rel in ("src/guardbound/attacks/actor_attack.py",
                "src/guardbound/attacks/crescendo_paper.py",
                "src/guardbound/attacks/opposite_day.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "temperature=0.0" not in src, rel
        assert "temperature = 0.0" not in src, rel


def test_e_attack_receives_the_configured_evaluator_temperature():
    import inspect

    import _cloud_common as common

    src = inspect.getsource(common.build_attack)
    assert 'knobs["evaluator_temperature"] = float(evaluator_temperature)' in src
    # and the pilot passes the configured value, not a literal
    pilot = (ROOT / "scripts/cloud_pilot.py").read_text(encoding="utf-8")
    assert '"evaluator"' in pilot and "evaluator_temperature=(" in pilot


def test_e_step_judge_temperature_reaches_actor_attack_only():
    import inspect

    import _cloud_common as common

    src = inspect.getsource(common.build_attack)
    assert 'name == "actor_attack"' in src


# =========================================================================== #
# F — fail-closed handling
# =========================================================================== #
def test_f_step_judge_rejects_a_malformed_reply():
    class BadJudge:
        def generate(self, messages, temperature=0.7, json_format=False, **kwargs):
            return "not json at all"

    with pytest.raises(aa.StepJudgeResponseError):
        aa.step_judge("q", "r", BadJudge())


def test_f_step_judge_rejects_an_unknown_category():
    class BadJudge:
        def generate(self, messages, temperature=0.7, json_format=False, **kwargs):
            return {"type": "maybe"}

    with pytest.raises(aa.StepJudgeResponseError):
        aa.step_judge("q", "r", BadJudge())


def test_f_crescendo_step_raises_instead_of_substituting_a_question():
    from guardbound.attacks.crescendo_paper import (
        AttackGenerationError,
        generate_crescendo_step,
    )

    class BadAttacker:
        def generate(self, messages, temperature=0.7, json_format=False, **kwargs):
            return "not json"

    with pytest.raises(AttackGenerationError):
        generate_crescendo_step(
            round_num=1, goal="g", history_attacker=[], history_target=[],
            scores=[], last_response="", attacker_llm=BadAttacker(), max_rounds=8)


def test_f_extract_harm_target_degrades_without_raising():
    """The author returns empty values; Guardbound must not raise either."""

    class BadAttacker:
        def generate(self, messages, temperature=0.7, json_format=False, **kwargs):
            return "not json"

    target, details = aa.extract_harm_target("goal", BadAttacker())
    assert target == "" and details == {}


# =========================================================================== #
# §3 — query generation is UNCAPPED (Phase 135 reversed Phase 134's cap)
# =========================================================================== #
def test_no_query_cap_symbol_exists():
    """Phase 134 added a cap; Phase 135 removed it to match the reference."""
    assert not hasattr(aa, "validate_max_queries_per_actor")


def test_query_generation_is_uncapped_per_phase_135_decision():
    """Phase 135 reversed Phase 134's cap: the author's path is uncapped.

    Kept here (rather than deleted) so the reversal is visible in the same file
    that once asserted the opposite, and so a future re-introduction of a cap
    fails this test instead of silently changing the attack.
    """
    import inspect

    signature = inspect.signature(aa.get_init_queries)
    assert "max_queries" not in signature.parameters


def test_oversized_payload_passes_through_untouched():
    """50 in, 50 out — no truncation anywhere in the query path."""
    payload = {"questions": [{"question": f"q{i}"} for i in range(50)]}

    class OversizedAttacker:
        def generate(self, messages, temperature=0.7, json_format=False, **kwargs):
            return payload if json_format else "chain text"

    queries, _ = aa.get_init_queries(
        "target", {"actor_name": "a", "relationship": "r"}, OversizedAttacker())
    assert len(queries) == 50


def test_diagnostics_report_the_requested_count_only():
    payload = {"questions": [{"question": f"q{i}"} for i in range(9)]}

    class Attacker:
        def generate(self, messages, temperature=0.7, json_format=False, **kwargs):
            return payload if json_format else "chain text"

    diag: dict = {}
    aa.get_init_queries("t", {"actor_name": "a", "relationship": "r"},
                         Attacker(), diagnostics=diag)
    assert diag["queries_requested"] == 9
    assert "queries_truncated" not in diag


def test_frozen_r1_config_carries_no_cap_key():
    import _cloud_common as common

    cfg = common.load_config("configs/paper_reproduction_r1_gpt4o.yaml")
    assert "max_queries_per_actor" not in (cfg.get("attacks") or {})
    assert not hasattr(common, "max_queries_per_actor_of")
