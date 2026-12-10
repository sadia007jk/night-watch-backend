from __future__ import annotations

from app.engine.decision_engine import evaluate
from app.integration.interfaces import DecisionContext
from tests.engine.conftest import event_base


def test_engine_combines_features_facts_and_rule_evaluation(context, stamp):
    history = (
        event_base(event_type="SIM_SWAP", ts=stamp(-30), seq=2),
        event_base(event_type="LOGIN", ts=stamp(-10), seq=3, success=False),
    )
    context = DecisionContext(8750, history, frozenset(), (), {}, "Asia/Dhaka")
    compiled = {"default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [{
        "id": "R-ATO", "priority": 1, "enabled": True,
        "when": {"all": [
            {"fact": "event.amount", "op": "gte", "value": 500},
            {"fact": "account.balance", "op": "gte", "value": 8000},
            {"fact": "f.mins_since_sim_swap", "op": "eq", "value": 30},
            {"fact": "f.failed_logins_45m", "op": "eq", "value": 1},
        ]},
        "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER"}, "stop": True,
    }]}
    result = evaluate(event_base(), compiled, context)
    assert result.decision == "HOLD"
    assert result.reason_codes == ["ACCOUNT_TAKEOVER"]
    assert result.matched_rules == ["R-ATO"]
    assert result.facts == {"account.balance": 8750, "f.mins_since_sim_swap": 30, "f.failed_logins_45m": 1}
    assert result.matched_outcomes[0].rule_id == "R-ATO"
    assert result.matched_outcomes[0].stop is True


def test_event_fields_used_for_matching_not_echoed_in_facts(context):
    result = evaluate(event_base(), {
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [{"id": "r", "when": {"fact": "event.memo", "op": "eq", "value": "test memo"},
                   "then": {"decision": "DECLINE", "reason": "CARD_TESTING"}, "stop": True}],
    }, context)
    assert result.decision == "DECLINE"
    assert result.facts == {}


def test_unsupported_feature_is_missing_and_is_missing_can_match(context):
    result = evaluate(event_base(), {
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [{"id": "r", "when": {"fact": "f.failed_logins_90m", "op": "is_missing"},
                   "then": {"decision": "HOLD", "reason": "CARD_TESTING"}, "stop": True}],
    }, context)
    assert result.decision == "HOLD"
    assert result.facts == {"f.failed_logins_90m": None}


def test_engine_uses_only_session_history_passed_by_member3(context, stamp):
    compiled = {"default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [{
        "id": "r", "when": {"fact": "f.failed_logins_45m", "op": "gte", "value": 1},
        "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER"}, "stop": True,
    }]}
    current = event_base()
    one = DecisionContext(1000, (event_base(event_type="LOGIN", ts=stamp(-3), seq=2, success=False),), frozenset(), (), {}, "Asia/Dhaka")
    two = DecisionContext(1000, (), frozenset(), (), {}, "Asia/Dhaka")
    assert evaluate(current, compiled, one).decision == "DECLINE"
    assert evaluate(current, compiled, two).decision == "APPROVE"


def test_official_night_zero_rule_language_example_shape(context, stamp):
    # Structural regression for the published §1.7 compiled rule form. This is
    # not a fabricated replay of Night_Watch_Night_0.json.
    compiled = {"default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [{
        "id": "R-ATO-02", "when": {"all": [
            {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
            {"fact": "counterparty.is_new", "op": "eq", "value": True},
            {"any": [
                {"fact": "event.amount", "op": "gte", "value": 50000},
                {"fact": "f.out_count_10m", "op": "gte", "value": 1},
            ]},
        ]}, "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True}, "stop": True,
    }]}
    prior = event_base(event_type="SIM_SWAP", ts=stamp(-50), seq=1)
    current = event_base(amount=60000)
    context = DecisionContext(100000, (prior,), frozenset(), (), {}, "Asia/Dhaka")
    result = evaluate(current, compiled, context)
    assert result.decision == "DECLINE"
    assert result.freeze is True
    assert result.matched_rules == ["R-ATO-02"]
