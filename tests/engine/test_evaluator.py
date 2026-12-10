from __future__ import annotations

import pytest

from app.engine.evaluator import collect_fact_names, evaluate_condition, evaluate_operator, evaluate_rules


@pytest.mark.parametrize(
    "fact,op,value,expected",
    [
        (1, "eq", 1, True), (True, "eq", 1, False), ("ABC", "eq", "abc", False),
        (1, "neq", 2, True), (None, "neq", 1, False),
        (None, "is_missing", "ignored", True), ("", "is_missing", None, False),
        (3, "gt", 2, True), (3, "gte", 3, True), (3, "lt", 4, True), (3, "lte", 3, True),
        (True, "gte", 0, False), ("x", "in", [1, "x"], True), ("x", "in", [], False),
        ("x", "not_in", ["y"], True), (None, "not_in", [], False),
        ("A\u0000B", "contains_any", ["a\u0000"], True),
        ("Cafe\u0301", "contains_any", ["CAFÉ"], True),
        ("abc", "contains_any", [""], True), ("abc", "contains_any", [], False),
        (7, "contains_any", ["7"], False), ("abc", "contains_any", [1], False),
        (1, "made_up", 1, False),
    ],
)
def test_operators(fact, op, value, expected):
    assert evaluate_operator(fact, op, value) is expected


def test_all_any_not_nested_and_empty_group_semantics():
    facts = {"a": 1, "b": 2}
    resolve = facts.get
    assert evaluate_condition({"all": []}, resolve) is True
    assert evaluate_condition({"any": []}, resolve) is False
    assert evaluate_condition({"all": [
        {"fact": "a", "op": "gte", "value": 1},
        {"not": {"fact": "b", "op": "lt", "value": 2}},
    ]}, resolve) is True
    assert evaluate_condition({"any": [
        {"fact": "missing", "op": "neq", "value": 1},
        {"fact": "b", "op": "eq", "value": 2},
    ]}, resolve) is True


def test_priority_ties_enabled_disabled_and_stop_behavior():
    compiled = {
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {"id": "z", "priority": 2, "enabled": True, "when": {"fact": "x", "op": "eq", "value": 1},
             "then": {"decision": "HOLD", "reason": "CARD_TESTING"}, "stop": False},
            {"id": "disabled", "priority": 0, "enabled": False, "when": {"fact": "x", "op": "eq", "value": 1},
             "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY"}, "stop": True},
            {"id": "b", "priority": 1, "enabled": True, "when": {"fact": "x", "op": "eq", "value": 1},
             "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True}, "stop": False},
            {"id": "a", "priority": 1, "enabled": True, "when": {"fact": "x", "op": "eq", "value": 1},
             "then": {"decision": "APPROVE", "reason": "NONE"}, "stop": True},
            {"id": "after-stop", "priority": 3, "enabled": True, "when": {"fact": "x", "op": "eq", "value": 1},
             "then": {"decision": "DECLINE", "reason": "CARD_TESTING"}, "stop": True},
        ],
    }
    result = evaluate_rules(compiled, lambda _name: 1)
    assert result.matched_rules == ("a",)
    assert result.decision == "APPROVE"
    assert result.reason_codes == ("NONE",)
    assert result.freeze is False
    assert result.matched_outcomes[0].stop is True


def test_continue_collects_matches_last_match_supplies_final_decision():
    compiled = {
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {"id": "first", "priority": 1, "when": {"fact": "x", "op": "eq", "value": 1},
             "then": {"decision": "HOLD", "reason": "CARD_TESTING"}, "stop": False},
            {"id": "second", "priority": 2, "when": {"fact": "x", "op": "eq", "value": 1},
             "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": True}, "stop": False},
        ],
    }
    result = evaluate_rules(compiled, lambda _name: 1)
    assert result.matched_rules == ("first", "second")
    assert result.decision == "DECLINE"
    assert result.reason_codes == ("CARD_TESTING", "MULE_ACTIVITY")
    assert result.freeze is True
    assert [item.stop for item in result.matched_outcomes] == [False, False]


def test_default_is_used_only_when_no_rule_matches():
    compiled = {
        "default": {"decision": "HOLD", "reason": "SOCIAL_ENGINEERING_SCAM"},
        "rules": [{"id": "r", "when": {"fact": "x", "op": "eq", "value": 1},
                   "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY"}, "stop": True}],
    }
    result = evaluate_rules(compiled, lambda _name: None)
    assert result.decision == "HOLD"
    assert result.reason_codes == ("SOCIAL_ENGINEERING_SCAM",)
    assert result.matched_rules == ()


def test_fact_collection_skips_disabled_and_deduplicates():
    compiled = {"rules": [
        {"id": "a", "enabled": True, "when": {"all": [
            {"fact": "f.one", "op": "eq", "value": 1},
            {"fact": "f.one", "op": "eq", "value": 1},
            {"fact": "event.amount", "op": "gt", "value": 10},
        ]}},
        {"id": "b", "enabled": False, "when": {"fact": "f.disabled", "op": "eq", "value": 1}},
    ]}
    assert collect_fact_names(compiled) == ("f.one", "event.amount")


def test_official_compiled_rule_shape_with_when_then_and_stop():
    result = evaluate_rules({
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [{"id": "R", "when": {"fact": "flag", "op": "eq", "value": True},
                   "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True}, "stop": True}],
    }, lambda _: True)
    assert result.decision == "DECLINE"
