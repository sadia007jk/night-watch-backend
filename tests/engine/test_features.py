from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.engine.features import SPECS, SUPPORTED_FEATURES, calculate_feature, calculate_features
from tests.engine.conftest import event_base


def past(current, minutes, *, seq, **overrides):
    ts = datetime.fromisoformat(current["ts"]) - timedelta(minutes=minutes)
    result = event_base(ts=ts.isoformat(), seq=seq)
    result.update(overrides)
    return result


def test_keyword_table_registers_all_49_features():
    assert len(SUPPORTED_FEATURES) == 49
    assert SUPPORTED_FEATURES == frozenset(SPECS)


@pytest.mark.parametrize("name,spec", sorted(SPECS.items()))
def test_every_feature_has_defined_empty_history_behavior(name, spec):
    current = event_base(event_type=next(iter(spec.event_types)))
    current.update({"account_id": "A-1", "card_id": "CARD-1", "device_id": "D-1", "agent_id": "AG-1", "amount": 300})
    current["customer"]["id"] = "C-1"
    current["counterparty"]["account_id"] = "X-1"
    value = calculate_feature(name, current, ())
    if spec.aggregation == "max" and spec.include_current:
        assert value == 300, name
    elif spec.aggregation in {"max", "latest_value", "minutes_since"}:
        assert value is None, name
    elif spec.include_current and spec.aggregation == "distinct":
        assert value == 1, name
    elif spec.include_current and spec.aggregation == "sum":
        assert value == 300, name
    else:
        assert value == 0, name


def test_window_lower_boundary_is_inclusive_and_just_outside_is_excluded():
    current = event_base(event_type="TRANSFER", ts="2026-12-10T22:00:00+06:00")
    at_boundary = past(current, 10, seq=2, type="TRANSFER")
    outside = past(current, 10, seq=1, type="TRANSFER")
    outside["ts"] = "2026-12-10T21:49:59+06:00"
    assert calculate_feature("f.out_count_10m", current, [outside, at_boundary]) == 1


def test_history_order_is_timestamp_based_not_input_order():
    current = event_base(event_type="LOGIN", ts="2026-12-10T22:10:00+06:00")
    newest = past(current, 1, seq=2, type="SIM_SWAP")
    oldest = past(current, 8, seq=1, type="SIM_SWAP")
    assert calculate_feature("f.mins_since_sim_swap", current, [newest, oldest]) == 1


def test_current_event_inclusion_is_feature_specific():
    current = event_base(event_type="CARD_TXN")
    assert calculate_feature("f.card_max_120m", current, []) == 500
    assert calculate_feature("f.card_max_30m", current, []) is None
    assert calculate_feature("f.card_30m", current, []) == 0


def test_distinct_sender_count_includes_current_and_groups_by_payee():
    current = event_base(event_type="TRANSFER", counterparty={"account_id": "X-1", "bank": "B", "name": "P", "first_seen": None})
    hist = [
        past(current, 5, seq=1, type="TRANSFER", account_id="A-2"),
        past(current, 4, seq=2, type="TRANSFER", account_id="A-2"),
    ]
    assert calculate_feature("f.senders_to_cp_60m", current, hist) == 2
    assert calculate_feature("f.payers_60m", current, hist) == 1


def test_grouping_key_missing_makes_feature_missing():
    current = event_base(event_type="CARD_TXN", card_id=None)
    assert calculate_feature("f.card_count_10m", current, []) is None


def test_sums_skip_missing_amounts_and_new_payee_filter_is_exact():
    current = event_base(event_type="TRANSFER")
    history = [
        past(current, 1, seq=1, type="TRANSFER", amount=100, counterparty={"account_id": "X-A", "bank": "B", "name": "A", "first_seen": None}),
        past(current, 2, seq=2, type="TRANSFER", amount=None, counterparty={"account_id": "X-B", "bank": "B", "name": "B", "first_seen": "2026-12-01"}),
        past(current, 3, seq=3, type="TRANSFER", amount=300, counterparty={"account_id": "X-C", "bank": "B", "name": "C", "first_seen": "2026-12-01"}),
    ]
    assert calculate_feature("f.out_sum_30m", current, history) == 400
    assert calculate_feature("f.out_new_sum_90m", current, history) == 100


def test_latest_event_with_missing_value_does_not_fall_back():
    current = event_base(event_type="TRANSFER", ts="2026-12-10T22:10:00+06:00")
    earlier = past(current, 8, seq=1, type="TRANSFER", memo="older memo")
    later = past(current, 3, seq=2, type="TRANSFER", memo=None)
    assert calculate_feature("f.last_memo", current, [earlier, later]) is None


def test_inclusive_sum_counts_current_once_even_if_history_contains_same_seq():
    current = event_base(event_type="CARD_TXN", amount=100)
    already_in_history = dict(current)
    assert calculate_feature("f.out_sum_30m_inc", current, [already_in_history]) == 100


def test_unknown_or_unsupported_feature_is_missing():
    current = event_base()
    assert calculate_feature("f.failed_logins_90m", current, []) is None
    assert calculate_features(["f.not_real", "f.out_count_10m"], current, []) == {
        "f.not_real": None, "f.out_count_10m": 0,
    }
