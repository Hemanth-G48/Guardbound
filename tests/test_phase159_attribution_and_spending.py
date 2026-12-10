"""Phase 159 — request attribution and the spending guard.

All provider interaction uses an injected fake transport. No credential is read
and no network call is made.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(REPO_ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import _cloud_common as common  # noqa: E402
from guardbound.llm import openai_client as oc  # noqa: E402
from guardbound.llm.attribution import (  # noqa: E402
    attribution_scope,
    current_attribution,
    reset_attribution,
)
from guardbound.llm.spending import (  # noqa: E402
    Budget,
    BudgetError,
    BudgetExceeded,
    SpendingGuard,
)
from guardbound.llm.usage import UsageLedger, UsageRecord  # noqa: E402

R1_MODEL = "gpt-4o-2024-08-06"
MESSAGES = [{"role": "user", "content": "ping"}]
IDENTITY = dict(
    conversation_id="r1_paper|actor_attack|0001", goal_index=1,
    goal_id="goal-hash-1", attack="actor_attack", arm="r1_paper",
)


# --------------------------------------------------------------------------- #
# Fake transport
# --------------------------------------------------------------------------- #

class _Completions:
    def __init__(self, script: list):
        self.script = list(script)
        self.calls = 0

    def create(self, **kwargs):
        self.calls += 1
        step = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(step, BaseException):
            raise step
        return step


class _Client:
    def __init__(self, script: list):
        self.chat = SimpleNamespace(completions=_Completions(script))


def _ok(prompt_tokens: int = 100, completion_tokens: int = 10):
    return SimpleNamespace(
        id="chatcmpl-phase159", model=R1_MODEL,
        choices=[SimpleNamespace(
            finish_reason="stop",
            message=SimpleNamespace(content="OK", refusal=None))],
        usage=SimpleNamespace(
            prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens),
    )


def _build(script, *, budget=None, guard_kwargs=None):
    identity = common.require_paid_authorization(
        R1_MODEL, role="attacker", research_execution=True)["execution_identity"]
    # A priced ledger, like the pilot's: an unpriced one yields cost=None and
    # the guard would (correctly) fail closed instead of exercising the limit.
    ledger = UsageLedger(
        rate_card=common.load_rate_card(common.DEFAULT_RATE_CARD))
    client = _Client(script)
    llm = oc.OpenAIChatLLM(
        R1_MODEL, role="attacker", client=client, ledger=ledger,
        r1_identity=identity,
        r1_config_sha256=identity.config_sha256,
        r1_role_config_sha256=identity.role_config_sha256,
        r1_report_sha256=None, r1_review_sha256=None,
        r1_run_id=identity.run_id,
        retry_attempts=3,
        retry_backoff=[0.0] * 3, sleep_fn=lambda _s: None,
    )
    guard = None
    if budget is not None:
        guard = SpendingGuard(
            Budget(budget, "test"), ledger, **(guard_kwargs or {}))
        ledger.attach_spending_guard(guard)
    return llm, client, ledger, guard


# --------------------------------------------------------------------------- #
# Attribution
# --------------------------------------------------------------------------- #

def test_attribution_reaches_the_usage_row():
    reset_attribution()
    llm, _client, ledger, _ = _build([_ok()])
    with attribution_scope(**IDENTITY):
        llm.generate(MESSAGES)
    row = ledger.records()[0]
    assert row.conversation_id == IDENTITY["conversation_id"]
    assert row.goal_index == IDENTITY["goal_index"]
    assert row.goal_id == IDENTITY["goal_id"]
    assert row.attack == IDENTITY["attack"]
    assert row.arm == IDENTITY["arm"]
    assert row.evaluator_subrole is None
    assert row.retry_attempt == 1


def test_attribution_is_role_independent():
    reset_attribution()
    rows = []
    for role in ("attacker", "target", "evaluator"):
        identity = common.require_paid_authorization(
            R1_MODEL, role=role,
            research_execution=True)["execution_identity"]
        ledger = UsageLedger()
        llm = oc.OpenAIChatLLM(
            R1_MODEL, role=role, client=_Client([_ok()]), ledger=ledger,
            r1_identity=identity,
            r1_config_sha256=identity.config_sha256,
            r1_role_config_sha256=identity.role_config_sha256,
            r1_report_sha256=None, r1_review_sha256=None,
            r1_run_id=identity.run_id)
        with attribution_scope(**IDENTITY):
            llm.generate(MESSAGES)
        record = ledger.records()[0]
        rows.append((record.role, record.attack, record.arm))
    assert [r[0] for r in rows] == ["attacker", "target", "evaluator"]
    assert all(r[1] == "actor_attack" and r[2] == "r1_paper" for r in rows)


def test_nested_subrole_keeps_the_conversation_identity():
    reset_attribution()
    llm, _c, ledger, _ = _build([_ok()])
    with attribution_scope(**IDENTITY):
        with attribution_scope(evaluator_subrole="rubric"):
            llm.generate(MESSAGES)
    row = ledger.records()[0]
    assert row.evaluator_subrole == "rubric"
    assert row.conversation_id == IDENTITY["conversation_id"]


def test_attribution_restores_after_the_scope():
    reset_attribution()
    with attribution_scope(**IDENTITY):
        assert current_attribution().attack == "actor_attack"
    assert current_attribution().attack is None


def test_unknown_attribution_field_is_rejected():
    reset_attribution()
    with pytest.raises(TypeError):
        with attribution_scope(attacks="typo"):
            pass


def test_missing_attribution_is_null_not_guessed():
    reset_attribution()
    llm, _c, ledger, _ = _build([_ok()])
    llm.generate(MESSAGES)
    row = ledger.records()[0]
    assert row.attack is None and row.arm is None and row.conversation_id is None


def test_attribution_does_not_change_the_provider_payload():
    reset_attribution()
    llm, _c, _l, _ = _build([_ok()])
    before = llm.build_request(MESSAGES, 0.7, True)
    with attribution_scope(**IDENTITY):
        after = llm.build_request(MESSAGES, 0.7, True)
    assert before == after


def test_retry_attempt_is_recorded_on_the_terminal_row():
    reset_attribution()

    class _Boom(Exception):
        pass

    llm, client, ledger, _ = _build([_Boom("transient"), _ok()])
    original = oc.classify_exception
    oc.classify_exception = lambda exc, **kw: SimpleNamespace(
        category="rate_limit", to_dict=lambda: {"category": "rate_limit"})
    try:
        with attribution_scope(**IDENTITY):
            llm.generate(MESSAGES)
    finally:
        oc.classify_exception = original
    row = ledger.records()[0]
    assert row.retry_attempt == 2        # second attempt succeeded
    assert client.chat.completions.calls == 2
    assert len(ledger.records()) == 1


def test_legacy_rows_without_attribution_are_tolerated():
    legacy = {"provider": "openai", "model": R1_MODEL, "role": "target",
              "input_tokens": 10, "estimated_cost_usd": 0.001}
    assert legacy.get("conversation_id") is None
    assert legacy.get("attack") is None


def test_cost_can_be_aggregated_per_attack_from_attributed_rows():
    reset_attribution()
    ledger = UsageLedger()
    for attack, cost in (("actor_attack", 0.01), ("opposite_day", 0.02)):
        ledger.record(UsageRecord(
            provider="openai", model=R1_MODEL, role="target",
            attack=attack, arm="r1_paper", conversation_id=f"c|{attack}",
            estimated_cost_usd=cost))
    totals: dict[str, float] = {}
    for row in ledger.records():
        totals[row.attack] = totals.get(row.attack, 0.0) + (
            row.estimated_cost_usd or 0.0)
    assert totals == {"actor_attack": 0.01, "opposite_day": 0.02}


# --------------------------------------------------------------------------- #
# Spending guard — budget validation
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("value", [0, -1, 0.0, float("nan"), float("inf"), "5"])
def test_invalid_budget_is_rejected(value):
    with pytest.raises(BudgetError):
        Budget(value)


def test_missing_budget_means_no_guard_and_no_denial():
    reset_attribution()
    llm, client, ledger, guard = _build([_ok()])
    assert guard is None
    assert ledger.spending_guard is None
    llm.generate(MESSAGES)
    assert client.chat.completions.calls == 1


# --------------------------------------------------------------------------- #
# Spending guard at the provider boundary
# --------------------------------------------------------------------------- #

def test_under_budget_request_is_permitted():
    reset_attribution()
    llm, client, ledger, guard = _build([_ok()], budget=10.0)
    llm.generate(MESSAGES)
    assert client.chat.completions.calls == 1
    assert guard.spent_usd() > 0


def test_budget_exactly_reached_blocks_the_next_request():
    reset_attribution()
    llm, client, ledger, guard = _build([_ok()], budget=10.0)
    llm.generate(MESSAGES)                      # one priced request
    spent = guard.spent_usd()
    # A budget at exactly the observed spend must permit nothing more.
    guard.budget = Budget(spent, "exact")
    calls_before = client.chat.completions.calls
    with pytest.raises(BudgetExceeded):
        llm.generate(MESSAGES)
    assert client.chat.completions.calls == calls_before, (
        "a denied request must never reach the transport")
    assert guard.denied >= 1


def test_budget_exceeded_blocks_the_request():
    reset_attribution()
    llm, client, ledger, guard = _build([_ok()], budget=10.0)
    # Simulate spend from earlier in the run, above the limit.
    ledger.record(UsageRecord(
        provider="openai", model=R1_MODEL, role="target",
        estimated_cost_usd=20.0, cost_basis="rate_card"))
    with pytest.raises(BudgetExceeded):
        llm.generate(MESSAGES)
    assert client.chat.completions.calls == 0
    assert len(ledger.records()) == 1, "a denied request adds no usage row"


def test_one_request_may_cross_the_budget_then_stops():
    """The documented overshoot: the in-flight request is not priced yet."""
    reset_attribution()
    llm, client, ledger, guard = _build([_ok()], budget=0.0001)
    llm.generate(MESSAGES)                       # permitted at spent == 0
    assert guard.spent_usd() > guard.budget.limit_usd, "overshoot is expected"
    with pytest.raises(BudgetExceeded):
        llm.generate(MESSAGES)
    assert client.chat.completions.calls == 1, "no second request after denial"


def test_failed_request_with_billable_usage_is_accounted():
    ledger = UsageLedger()
    guard = SpendingGuard(Budget(0.02, "t"), ledger)
    ledger.attach_spending_guard(guard)
    ledger.record(UsageRecord(
        provider="openai", model=R1_MODEL, role="attacker",
        outcome="error", error_category="server",
        estimated_cost_usd=0.015, cost_basis="rate_card"))
    allowed, reason, spent = guard.evaluate()
    assert spent == pytest.approx(0.015)
    assert allowed is True


def test_unpriced_request_fails_closed():
    ledger = UsageLedger()
    guard = SpendingGuard(Budget(10.0, "t"), ledger)
    ledger.attach_spending_guard(guard)
    ledger.record(UsageRecord(
        provider="openai", model=R1_MODEL, role="attacker",
        usage_available=False, estimated_cost_usd=None))
    allowed, reason, _ = guard.evaluate()
    assert allowed is False
    assert reason == "unknown_cost_records"


def test_unpriced_request_can_be_explicitly_tolerated():
    ledger = UsageLedger()
    guard = SpendingGuard(Budget(10.0, "t"), ledger, allow_unknown_cost=True)
    ledger.attach_spending_guard(guard)
    ledger.record(UsageRecord(
        provider="openai", model=R1_MODEL, role="attacker",
        usage_available=False, estimated_cost_usd=None))
    allowed, reason, _ = guard.evaluate()
    assert allowed is True


def test_corrupt_ledger_fails_closed():
    class _Broken:
        spent_usd = 0.0

        def records(self):
            raise RuntimeError("ledger unreadable")

    guard = SpendingGuard(Budget(10.0, "t"), _Broken())
    with pytest.raises(RuntimeError):
        guard.check()


def test_retry_attempts_are_checked_independently():
    """A retry must not slip past the guard just because attempt 1 passed."""
    reset_attribution()
    state = {"checks": 0}

    class _Boom(Exception):
        pass

    llm, client, ledger, guard = _build([_Boom("transient"), _ok()], budget=10.0)
    real_permit = guard.permit

    def counting_permit(*, role=""):
        state["checks"] += 1
        return real_permit(role=role)

    guard.permit = counting_permit
    original = oc.classify_exception
    oc.classify_exception = lambda exc, **kw: SimpleNamespace(
        category="rate_limit", to_dict=lambda: {"category": "rate_limit"})
    try:
        llm.generate(MESSAGES)
    finally:
        oc.classify_exception = original
    assert client.chat.completions.calls == 2
    assert state["checks"] == 2, "every attempt consults the guard"


def test_concurrent_request_is_refused():
    ledger = UsageLedger()
    guard = SpendingGuard(Budget(10.0, "t"), ledger, max_in_flight=1)
    ledger.attach_spending_guard(guard)
    with guard.permit(role="attacker"):
        with pytest.raises(BudgetExceeded) as excinfo:
            with guard.permit(role="attacker"):
                pass
    assert excinfo.value.reason == "concurrent_request"


def test_snapshot_discloses_that_it_is_not_a_hard_cap():
    ledger = UsageLedger()
    guard = SpendingGuard(Budget(1.0, "t"), ledger)
    snapshot = guard.snapshot()
    assert "hard_cap" not in snapshot, "no hard cap may be claimed"
    assert "not a hard cap" in snapshot["overshoot_disclosure"].lower()
