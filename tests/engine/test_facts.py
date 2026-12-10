from __future__ import annotations

from app.engine.facts import BUILTIN_FACTS, EVENT_FACT_PATHS, calculate_builtin_fact, event_fact
from app.integration.interfaces import DecisionContext
from tests.engine.conftest import event_base


def test_every_published_event_path_is_supported():
    event = event_base()
    for name in EVENT_FACT_PATHS:
        # The published first_seen field is required but explicitly nullable.
        assert name in EVENT_FACT_PATHS
        if name == "event.counterparty.first_seen":
            assert event_fact(name, event) is None
        else:
            assert event_fact(name, event) is not None, name


def test_missing_null_and_empty_string_event_fields():
    event = event_base(memo="", merchant={"id": "M-1", "category": None, "country": "BD"})
    assert event_fact("event.memo", event) == ""
    assert event_fact("event.merchant.category", event) is None
    assert event_fact("event.merchant.unknown", event) is None
    assert event_fact("event.amount[0]", event) is None


def test_money_out_builtins_and_dhaka_hour(context):
    event = event_base(ts="2026-12-10T16:30:00+00:00")
    assert calculate_builtin_fact("account.balance", event, context) == 8750
    assert calculate_builtin_fact("txn.hour", event, context) == 22
    assert calculate_builtin_fact("txn.geo_is_home", event, context) is True
    assert calculate_builtin_fact("txn.amount_pct_of_monthly_avg", event, context) == 2
    login = event_base(event_type="LOGIN")
    for name in ("account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg"):
        assert calculate_builtin_fact(name, login, context) is None


def test_geo_comparison_is_exact_and_missing_geo_is_missing(context):
    assert calculate_builtin_fact("txn.geo_is_home", event_base(geo="Rajshahi "), context) is False
    assert calculate_builtin_fact("txn.geo_is_home", event_base(geo=None), context) is None


def test_transfer_counterparty_facts(context):
    transfer = event_base(counterparty={"account_id": "X-1", "bank": "Other", "name": "Payee", "first_seen": "2026-12-08"})
    context = DecisionContext(8750, (), frozenset({"X-1"}), (), {}, "Asia/Dhaka")
    assert calculate_builtin_fact("counterparty.is_new", transfer, context) is False
    assert calculate_builtin_fact("counterparty.first_seen_days", transfer, context) == 2
    assert calculate_builtin_fact("counterparty.confirmed_fraud", transfer, context) is True


def test_null_first_seen_means_new_and_days_missing(context):
    transfer = event_base(counterparty={"account_id": "X-1", "bank": "B", "name": "P", "first_seen": None})
    assert calculate_builtin_fact("counterparty.is_new", transfer, context) is True
    assert calculate_builtin_fact("counterparty.first_seen_days", transfer, context) is None
    assert calculate_builtin_fact("counterparty.is_new", event_base(counterparty={"account_id": "X-1"}), context) is None


def test_beneficiary_add_fact_matches_customer_and_payee(context, stamp):
    history = [
        event_base(event_type="BENEFICIARY_ADD", seq=3, ts=stamp(-91), beneficiary={"account_id": "X-1", "bank": "B", "name": "P"}),
        event_base(event_type="BENEFICIARY_ADD", seq=4, ts=stamp(-60), beneficiary={"account_id": "X-2", "bank": "B", "name": "Other"}),
        event_base(event_type="BENEFICIARY_ADD", seq=5, ts=stamp(-45), customer={"id": "C-2"}, beneficiary={"account_id": "X-1", "bank": "B", "name": "P"}),
    ]
    context = DecisionContext(1000, tuple(history), frozenset(), tuple(history), {}, "Asia/Dhaka")
    assert calculate_builtin_fact("counterparty.mins_since_beneficiary_add", event_base(ts=stamp()), context) == 91


def test_transfer_only_builtins_are_missing_for_other_events(context):
    event = event_base(event_type="CARD_TXN")
    for name in BUILTIN_FACTS:
        if name.startswith("counterparty."):
            assert calculate_builtin_fact(name, event, context) is None
