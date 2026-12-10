from __future__ import annotations

from datetime import datetime, timedelta

from app.engine.features import calculate_feature
from tests.engine.conftest import event_base


def at_minutes_before(current, minutes, *, seconds=0, seq=1, **overrides):
    current_ts = datetime.fromisoformat(current["ts"])
    past_ts = current_ts - timedelta(minutes=minutes, seconds=seconds)
    row = event_base(ts=past_ts.isoformat(), seq=seq)
    row.update(overrides)
    return row


def test_agents_distinct_grouped_by_account_and_current_event_counts():
    current = event_base(event_type="MFS_CASHOUT", agent_id="AG-CURRENT")
    history = [
        at_minutes_before(current, 90, seq=1, type="MFS_CASHOUT", agent_id="AG-EDGE"),
        at_minutes_before(current, 45, seq=2, type="MFS_CASHOUT", agent_id="AG-EDGE"),
        at_minutes_before(current, 20, seq=3, type="MFS_CASHOUT", agent_id="AG-OTHER", account_id="A-2"),
        at_minutes_before(current, 10, seq=4, type="TRANSFER", agent_id="AG-X"),
    ]
    assert calculate_feature("f.agents_90m", current, history) == 2


def test_small_card_filter_and_inclusive_window_boundary():
    current = event_base(event_type="TRANSFER")
    history = [
        at_minutes_before(current, 10, seq=1, type="CARD_TXN", amount=100),
        at_minutes_before(current, 5, seq=2, type="CARD_TXN", amount=101),
        at_minutes_before(current, 10, seconds=1, seq=3, type="CARD_TXN", amount=1),
        at_minutes_before(current, 4, seq=4, type="CARD_TXN", amount=100, card_id="OTHER-CARD"),
    ]
    assert calculate_feature("f.small_card_10m", current, history) == 1


def test_large_device_event_filter_is_inclusive_at_10000():
    current = event_base(event_type="LOGIN")
    history = [
        at_minutes_before(current, 60, seq=1, type="TRANSFER", amount=10000),
        at_minutes_before(current, 20, seq=2, type="MFS_CASHOUT", amount=9999),
        at_minutes_before(current, 10, seq=3, type="TRANSFER", amount=50000, device_id="D-OTHER"),
        at_minutes_before(current, 5, seq=4, type="CARD_TXN", amount=50000),
    ]
    assert calculate_feature("f.dev_big_60m", current, history) == 1


def test_failed_logins_filter_customer_and_window_boundaries():
    current = event_base(event_type="TRANSFER")
    history = [
        at_minutes_before(current, 45, seq=1, type="LOGIN", success=False),
        at_minutes_before(current, 20, seq=2, type="LOGIN", success=True),
        at_minutes_before(current, 10, seq=3, type="LOGIN", success=False, customer={"id": "C-2"}),
        at_minutes_before(current, 4, seq=4, type="PASSWORD_RESET", success=False),
    ]
    assert calculate_feature("f.failed_logins_45m", current, history) == 1
    assert calculate_feature("f.failed_25m", current, history) == 0


def test_latest_reset_method_uses_latest_reset_not_arrival_order():
    current = event_base(event_type="TRANSFER", ts="2026-12-10T22:30:00+06:00")
    older = at_minutes_before(current, 20, seq=1, type="PASSWORD_RESET", method="SMS_OTP")
    newer = at_minutes_before(current, 10, seq=2, type="PASSWORD_RESET", method="CALL_CENTER")
    assert calculate_feature("f.last_reset_method", current, [newer, older]) == "CALL_CENTER"


def test_minutes_since_is_whole_minutes_rounded_down():
    current = event_base(event_type="TRANSFER", ts="2026-12-10T22:30:00+06:00")
    previous = at_minutes_before(current, 1, seconds=59, seq=1, type="SIM_SWAP")
    assert calculate_feature("f.mins_since_sim_swap", current, [previous]) == 1


def test_distinct_values_with_different_json_types_are_distinct():
    current = event_base(event_type="TRANSFER", account_id="A-1")
    history = [
        at_minutes_before(current, 1, seq=1, type="TRANSFER", account_id=1),
        at_minutes_before(current, 2, seq=2, type="TRANSFER", account_id="A-1"),
    ]
    # Prior history-only payers: int 1 and string A-1 are distinct values.
    assert calculate_feature("f.payers_60m", current, history) == 2
