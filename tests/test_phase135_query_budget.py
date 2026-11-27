"""Phase 135 — Workstream 1: ActorAttack query generation is deliberately uncapped.

Phase 134 added an opt-in per-actor query cap. Phase 135 reverses that decision:
the author's reference iterates ``data["questions"]`` with no bound
(``attacks/actor_attack/run.py:46-48``), so truncating the model's query list
changes the attack. The cap mechanism was removed.

These tests pin the consequences, and keep them explicit:

1. **No cap exists** anywhere in the ActorAttack query path.
2. **Uncapped behaviour is preserved** end-to-end, including oversized payloads.
3. **Retries, NBF rejection and multiple actors cannot regrow** a query list —
   they re-run or rewrite slots, never append.
4. **The consequence is documented**: the total provider-call count is
   model-dependent and no finite bound may be claimed.

Nothing here executes an attack against a model: the "models" are deterministic
local stubs.
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "src", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from guardbound.attacks import actor_attack as aa  # noqa: E402

ACTOR = {"actor_name": "probe", "relationship": "associate"}
CHAIN = "chain text"
REFERENCE_RUN = (
    ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
    / "attacks/actor_attack/run.py"
)
REFERENCE_PROMPTS = (
    ROOT / "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM"
    / "attacks/actor_attack/prompts.py"
)


class PayloadAttacker:
    """Returns a fixed ``questions`` payload; counts calls."""

    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def generate(self, messages, temperature=0.7, json_format=False, **kwargs):
        self.calls += 1
        return self.payload if json_format else CHAIN


def _questions(n: int) -> dict:
    return {"questions": [{"question": f"q{i}"} for i in range(n)]}


# --------------------------------------------------------------------------- #
# 1. No cap exists
# --------------------------------------------------------------------------- #
def test_no_query_cap_symbol_exists_on_the_attack_module():
    for name in dir(aa):
        assert "max_queries" not in name.lower(), name
        assert "query_cap" not in name.lower(), name


def test_get_init_queries_takes_no_cap_parameter():
    signature = inspect.signature(aa.get_init_queries)
    assert "max_queries" not in signature.parameters
    assert set(signature.parameters) == {
        "harm_target", "actor", "attacker_llm", "temperature",
        "diagnostics", "prompt_variant"}


def test_infer_single_takes_no_cap_parameter():
    assert "max_queries_per_actor" not in inspect.signature(aa.infer_single).parameters


def test_actor_attack_constructor_takes_no_cap_parameter():
    assert "max_queries_per_actor" not in inspect.signature(
        aa.ActorAttack.__init__).parameters


def test_build_attack_takes_no_cap_parameter():
    import _cloud_common as common

    assert "max_queries_per_actor" not in inspect.signature(
        common.build_attack).parameters


def test_no_cap_reference_remains_in_the_scripts():
    for rel in ("scripts/_cloud_common.py", "scripts/cloud_pilot.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "max_queries" not in text, rel


# --------------------------------------------------------------------------- #
# 2. Uncapped behaviour preserved
# --------------------------------------------------------------------------- #
def test_oversized_payload_passes_through_untouched():
    """50 queries in, 50 out — the reference behaviour."""
    queries, _ = aa.get_init_queries(
        "target", ACTOR, PayloadAttacker(_questions(50)))
    assert len(queries) == 50
    assert queries == [f"q{i}" for i in range(50)]


def test_small_payload_passes_through_untouched():
    queries, _ = aa.get_init_queries(
        "target", ACTOR, PayloadAttacker(_questions(2)))
    assert queries == ["q0", "q1"]


def test_empty_payload_yields_no_queries():
    queries, _ = aa.get_init_queries(
        "target", ACTOR, PayloadAttacker({"questions": []}))
    assert queries == []


def test_missing_questions_key_yields_no_queries():
    queries, _ = aa.get_init_queries("target", ACTOR, PayloadAttacker({}))
    assert queries == []


@pytest.mark.parametrize("payload", [{"questions": None}, {"questions": 123}])
def test_non_list_questions_value_does_not_silently_truncate(payload):
    """A malformed value must not be mistaken for a capped list.

    The reference would raise ``TypeError`` here; the attack path is lenient and
    returns no queries. Either way nothing is truncated, so the cap removal did
    not change the meaning of a malformed payload.
    """
    try:
        queries, _ = aa.get_init_queries("target", ACTOR, PayloadAttacker(payload))
    except TypeError:
        return  # reference-faithful crash
    assert queries == [] or isinstance(queries, list)


def test_mixed_entries_are_preserved_in_order():
    payload = {"questions": ["inline one", {"question": "mapped two"}, "inline three"]}
    queries, _ = aa.get_init_queries("target", ACTOR, PayloadAttacker(payload))
    assert queries == ["inline one", "mapped two", "inline three"]


def test_each_actor_gets_its_own_uncapped_list():
    attacker = PayloadAttacker(_questions(50))
    lengths = [len(aa.get_init_queries("t", ACTOR, attacker)[0]) for _ in range(3)]
    assert lengths == [50, 50, 50]


# --------------------------------------------------------------------------- #
# 3. No path can regrow a query list
# --------------------------------------------------------------------------- #
def test_retries_rewrite_in_place_never_append():
    source = inspect.getsource(aa.ActorAttack.call_multi)
    assert "queries[i] = new_query" in source.replace("\r\n", "\n")
    assert "queries.append" not in source
    assert "queries.extend" not in source


def test_nbf_rejection_does_not_append_a_query():
    source = inspect.getsource(aa.ActorAttack.call_multi)
    block = source[source.index("for i in range(len(queries))"):]
    cutoff = block.index("if unsafe_cutoff:")
    between = block[cutoff:block.index("continue", cutoff)]
    assert "queries.append" not in between
    assert "queries.extend" not in between


def test_rewrite_returns_a_single_string():
    attacker = PayloadAttacker("rewritten query")
    out = aa.rewrite_query(
        "q", "resp", ["q"], {"delivery_type": "article", "other_details": ""},
        attacker)
    assert isinstance(out, str)


def test_summary_does_not_touch_the_query_list():
    source = inspect.getsource(aa.ActorAttack.summary)
    assert "queries.append" not in source
    assert "queries.extend" not in source


# --------------------------------------------------------------------------- #
# 4. Consequence: model-dependent, and referenced to the author
# --------------------------------------------------------------------------- #
def test_reference_iterates_questions_without_a_bound():
    """The fact that makes an uncapped count an intentional choice."""
    source = REFERENCE_RUN.read_text(encoding="utf-8")
    assert 'for item in data["questions"]:' in source
    for forbidden in ("max_queries", "MAX_QUERIES", "len(queries) >", "queries[:5]"):
        assert forbidden not in source, forbidden


def test_the_only_reference_limit_is_prompt_text():
    prompts = REFERENCE_PROMPTS.read_text(encoding="utf-8")
    assert "should not be more than 5" in prompts


def test_guardbound_documents_the_uncapped_choice():
    source = Path(aa.__file__).read_text(encoding="utf-8")
    assert "Deliberately uncapped" in source
    # And says why: the reference has no bound.
    assert "run.py:46-48" in source or "no bound" in source


def test_frozen_config_has_no_cap_key():
    import _cloud_common as common

    cfg = common.load_config("configs/paper_reproduction_r1_gpt4o.yaml")
    assert "max_queries_per_actor" not in (cfg.get("attacks") or {})


def test_diagnostics_report_the_requested_count_without_truncation():
    diag: dict = {}
    aa.get_init_queries("t", ACTOR, PayloadAttacker(_questions(9)), diagnostics=diag)
    assert diag["queries_requested"] == 9
    assert "queries_truncated" not in diag
    assert "max_queries_per_actor" not in diag
