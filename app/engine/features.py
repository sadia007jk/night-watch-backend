from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping, Sequence

from app.engine.facts import get_path

OUT_TYPES = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
CARD_TYPES = frozenset({"CARD_TXN"})
CASH_TYPES = frozenset({"MFS_CASHOUT"})
TRANSFER_TYPES = frozenset({"TRANSFER"})
LOGIN_TYPES = frozenset({"LOGIN"})


@dataclass(frozen=True, slots=True)
class FeatureSpec:
    name: str
    event_types: frozenset[str]
    group_path: str
    window_minutes: int | None = None
    aggregation: str = "count"  # count, sum, distinct, max, latest_value, minutes_since
    value_path: str | None = None
    filter_path: str | None = None
    filter_value: Any = None
    filter_operator: str = "eq"
    include_current: bool = False


# This list mirrors every keyword and only the window sizes in Rule Language §2.
SPECS: dict[str, FeatureSpec] = {}


def _register(spec: FeatureSpec) -> None:
    SPECS[spec.name] = spec


def _single(
    name: str,
    types: frozenset[str],
    group: str,
    minutes: int | None,
    *,
    agg: str = "count",
    value: str | None = None,
    filter_path: str | None = None,
    filter_value: Any = None,
    filter_operator: str = "eq",
    include_current: bool = False,
) -> None:
    _register(FeatureSpec(name, types, group, minutes, agg, value, filter_path, filter_value, filter_operator, include_current))


_single("f.agents_90m", CASH_TYPES, "account_id", 90, agg="distinct", value="agent_id", include_current=True)
_single("f.bills_20m", frozenset({"BILL_PAY"}), "account_id", 20)
_single("f.card_30m", CARD_TYPES, "card_id", 30)
_single("f.card_cnt_5m", CARD_TYPES, "card_id", 5)
_single("f.card_count_10m", CARD_TYPES, "card_id", 10)
_single("f.card_max_120m", CARD_TYPES, "card_id", 120, agg="max", value="amount", include_current=True)
_single("f.card_max_30m", CARD_TYPES, "card_id", 30, agg="max", value="amount")
_single("f.card_txn_15m", CARD_TYPES, "card_id", 15)
_single("f.cash_count_60m", CASH_TYPES, "customer.id", 60)
_single("f.cash_max_45m", CASH_TYPES, "account_id", 45, agg="max", value="amount")
_single("f.cashouts_10m", CASH_TYPES, "account_id", 10)
_single("f.cp_senders_30m", TRANSFER_TYPES, "counterparty.account_id", 30, agg="distinct", value="account_id", include_current=True)
_single("f.cust_amt_60m", frozenset({"TRANSFER", "LOGIN"}), "customer.id", 60, agg="sum", value="amount")
_single("f.dev_big_60m", frozenset({"TRANSFER", "MFS_CASHOUT"}), "device_id", 60, filter_path="amount", filter_value=10000, filter_operator="gte")
_single("f.dev_fail_30m", LOGIN_TYPES, "device_id", 30, filter_path="success", filter_value=False)
_single("f.dev_people_60m", frozenset({"LOGIN", "TRANSFER"}), "device_id", 60, agg="distinct", value="customer.id")
_single("f.devices_60m", LOGIN_TYPES, "customer.id", 60, agg="distinct", value="device_id")
_single("f.failed_25m", LOGIN_TYPES, "customer.id", 25, filter_path="success", filter_value=False)
for _minutes in (20, 30, 45, 60):
    _single(f"f.failed_logins_{_minutes}m", LOGIN_TYPES, "customer.id", _minutes, filter_path="success", filter_value=False)
_single("f.last_memo", TRANSFER_TYPES, "account_id", None, agg="latest_value", value="memo")
_single("f.last_out_memo", frozenset({"TRANSFER", "MFS_CASHOUT"}), "account_id", None, agg="latest_value", value="memo")
_single("f.last_reset_method", frozenset({"PASSWORD_RESET"}), "customer.id", None, agg="latest_value", value="method")
_single("f.mins_since_device_change", frozenset({"DEVICE_CHANGE"}), "customer.id", None, agg="minutes_since")
_single("f.mins_since_fail", LOGIN_TYPES, "customer.id", None, agg="minutes_since", filter_path="success", filter_value=False)
_single("f.mins_since_login", LOGIN_TYPES, "customer.id", None, agg="minutes_since", filter_path="success", filter_value=True)
_single("f.mins_since_out", OUT_TYPES, "account_id", None, agg="minutes_since")
_single("f.mins_since_reset", frozenset({"PASSWORD_RESET"}), "customer.id", None, agg="minutes_since")
_single("f.mins_since_sim_swap", frozenset({"SIM_SWAP"}), "customer.id", None, agg="minutes_since")
_single("f.new_device", frozenset({"DEVICE_CHANGE"}), "customer.id", None, agg="latest_value", value="new_device_id")
_single("f.out_cnt_60m", OUT_TYPES, "account_id", 60)
for _minutes in (10, 15, 20, 25, 30):
    _single(f"f.out_count_{_minutes}m", OUT_TYPES, "account_id", _minutes)
_single(
    "f.out_new_sum_90m", TRANSFER_TYPES, "account_id", 90,
    agg="sum", value="amount", filter_path="counterparty.first_seen", filter_value=None, filter_operator="missing_or_null",
)
_single("f.out_sum_30m_inc", OUT_TYPES, "account_id", 30, agg="sum", value="amount", include_current=True)
for _minutes in (15, 30, 60, 90):
    _single(f"f.out_sum_{_minutes}m", OUT_TYPES, "account_id", _minutes, agg="sum", value="amount")
_single("f.payers_60m", TRANSFER_TYPES, "counterparty.account_id", 60, agg="distinct", value="account_id")
_single("f.senders_15m", TRANSFER_TYPES, "counterparty.account_id", 15, agg="distinct", value="account_id", include_current=True)
_single("f.senders_to_cp_60m", TRANSFER_TYPES, "counterparty.account_id", 60, agg="distinct", value="account_id", include_current=True)
_single(
    "f.small_card_10m", CARD_TYPES, "card_id", 10,
    filter_path="amount", filter_value=100, filter_operator="lte",
)
_single("f.tr_max_60m", TRANSFER_TYPES, "account_id", 60, agg="max", value="amount")


# Fact-name count is useful for regression tests and integration checks.
SUPPORTED_FEATURES: frozenset[str] = frozenset(SPECS)


def _timestamp(event: Mapping[str, Any]) -> datetime | None:
    value = event.get("ts")
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp if stamp.tzinfo is not None else None
    except ValueError:
        return None


def _present(value: Any) -> bool:
    return value is not None


def _typed_equal(left: Any, right: Any) -> bool:
    # JSON distinguishes booleans from numbers; the table also says distinct
    # values of different types are different.
    return type(left) is type(right) and left == right


def _matches_filter(event: Mapping[str, Any], spec: FeatureSpec) -> bool:
    if spec.filter_path is None:
        return True
    value = get_path(event, spec.filter_path)
    if spec.filter_operator == "missing_or_null":
        return value is None
    if value is None:
        return False
    if spec.filter_operator == "eq":
        return _typed_equal(value, spec.filter_value)
    if spec.filter_operator == "gte":
        return _is_int(value) and value >= spec.filter_value
    if spec.filter_operator == "lte":
        return _is_int(value) and value <= spec.filter_value
    return False


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _window_events(
    spec: FeatureSpec,
    event: Mapping[str, Any],
    history: Sequence[Mapping[str, Any]],
    *,
    include_current: bool,
) -> list[Mapping[str, Any]] | None:
    current_key = get_path(event, spec.group_path)
    if not _present(current_key):
        return None
    current_ts = _timestamp(event)
    if current_ts is None:
        return None
    cutoff = current_ts - timedelta(minutes=spec.window_minutes or 0) if spec.window_minutes is not None else None

    rows: list[Mapping[str, Any]] = []
    for past in history:
        # SessionState appends the current event only after evaluating it, but
        # exclude it defensively if another caller passes a history including it.
        if past.get("seq") == event.get("seq") and past.get("session_id") == event.get("session_id"):
            continue
        if past.get("type") not in spec.event_types:
            continue
        past_key = get_path(past, spec.group_path)
        if not _present(past_key) or not _typed_equal(past_key, current_key):
            continue
        past_ts = _timestamp(past)
        if past_ts is None or past_ts >= current_ts:
            continue
        if cutoff is not None and past_ts < cutoff:
            continue
        if _matches_filter(past, spec):
            rows.append(past)

    # The official definitions that say "also counts if it qualifies" include
    # the current event explicitly; every other feature is strictly earlier-only.
    if include_current and event.get("type") in spec.event_types and _matches_filter(event, spec):
        rows.append(event)
    rows.sort(key=lambda item: (_timestamp(item) or datetime.min.replace(tzinfo=current_ts.tzinfo), item.get("seq", -1)))
    return rows


def _latest(rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    return rows[-1] if rows else None


def calculate_feature(
    name: str,
    event: Mapping[str, Any],
    history: Sequence[Mapping[str, Any]],
) -> Any:
    """Compute one published `f.*` value. None represents a missing fact."""
    spec = SPECS.get(name)
    if spec is None:
        return None

    rows = _window_events(spec, event, history, include_current=spec.include_current)
    if rows is None:
        return None

    if spec.aggregation == "count":
        return len(rows)
    if spec.aggregation == "sum":
        amounts = [get_path(row, spec.value_path or "") for row in rows]
        return sum(value for value in amounts if _is_int(value))
    if spec.aggregation == "distinct":
        values = [get_path(row, spec.value_path or "") for row in rows]
        # Use typed comparisons rather than Python set equality, where True == 1.
        distinct: list[Any] = []
        for value in values:
            if _present(value) and not any(_typed_equal(value, prior) for prior in distinct):
                distinct.append(value)
        return len(distinct)
    if spec.aggregation == "max":
        values = [get_path(row, spec.value_path or "") for row in rows]
        numeric = [value for value in values if _is_int(value)]
        return max(numeric) if numeric else None
    if spec.aggregation == "latest_value":
        latest = _latest(rows)
        return get_path(latest, spec.value_path or "") if latest is not None else None
    if spec.aggregation == "minutes_since":
        latest = _latest(rows)
        current_ts = _timestamp(event)
        latest_ts = _timestamp(latest) if latest is not None else None
        if current_ts is None or latest_ts is None:
            return None
        return int((current_ts - latest_ts).total_seconds() // 60)
    return None


def calculate_features(
    names: Iterable[str],
    event: Mapping[str, Any],
    history: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Calculate requested feature facts only; unsupported names resolve to null."""
    result: dict[str, Any] = {}
    for name in dict.fromkeys(names):
        if not name.startswith("f."):
            continue
        result[name] = calculate_feature(name, event, history)
    return result
