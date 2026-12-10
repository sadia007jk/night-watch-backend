"""Calculate official NIGHT WATCH facts and history features.

``history`` contains valid, non-duplicate events already processed in seq order.
The current event is supplied separately so current-inclusive features can add it
exactly once without contaminating other calculations.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from .rule_compiler import OPAQUE_MISSING_PREFIX


_DHAKA = ZoneInfo("Asia/Dhaka")
_MONEY_OUT = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
_OUTGOING = _MONEY_OUT
_WINDOWS = {
    "failed_logins": (20, 30, 45, 60),
    "out_count": (10, 15, 20, 25, 30),
    "out_sum": (15, 30, 60, 90),
}


def _path(*parts: str) -> tuple[str, ...]:
    return tuple(parts)


_EVENT_PATHS: dict[str, tuple[str, ...]] = {
    "event.type": _path("type"),
    "event.amount": _path("amount"),
    "event.account_id": _path("account_id"),
    "event.customer.id": _path("customer", "id"),
    "event.customer.segment": _path("customer", "segment"),
    "event.customer.age_band": _path("customer", "age_band"),
    "event.customer.account_age_days": _path("customer", "account_age_days"),
    "event.customer.last_active_days": _path("customer", "last_active_days"),
    "event.customer.avg_monthly_out": _path("customer", "avg_monthly_out"),
    "event.customer.home_geo": _path("customer", "home_geo"),
    "event.geo": _path("geo"),
    "event.device_id": _path("device_id"),
    "event.rail": _path("rail"),
    "event.memo": _path("memo"),
    "event.counterparty.account_id": _path("counterparty", "account_id"),
    "event.counterparty.bank": _path("counterparty", "bank"),
    "event.counterparty.name": _path("counterparty", "name"),
    "event.counterparty.first_seen": _path("counterparty", "first_seen"),
    "event.agent_id": _path("agent_id"),
    "event.card_id": _path("card_id"),
    "event.merchant.id": _path("merchant", "id"),
    "event.merchant.category": _path("merchant", "category"),
    "event.merchant.country": _path("merchant", "country"),
    "event.entry_mode": _path("entry_mode"),
    "event.biller_category": _path("biller_category"),
    "event.source": _path("source"),
    "event.source_country": _path("source_country"),
    "event.success": _path("success"),
    "event.old_device_id": _path("old_device_id"),
    "event.new_device_id": _path("new_device_id"),
    "event.method": _path("method"),
    "event.beneficiary.account_id": _path("beneficiary", "account_id"),
    "event.beneficiary.bank": _path("beneficiary", "bank"),
    "event.beneficiary.name": _path("beneficiary", "name"),
    "event.ref_seq": _path("ref_seq"),
    "event.verdict": _path("verdict"),
}


@dataclass(frozen=True)
class _Feature:
    event_types: frozenset[str]
    key_path: tuple[str, ...]
    window_minutes: int | None
    operation: str  # count, distinct, sum, max, latest, or elapsed
    value_path: tuple[str, ...] | None = None
    include_current: bool = False
    amount_filter: str | None = None  # gte_10000 or lte_100
    first_seen_missing: bool = False


def _feature(
    event_types: Iterable[str], key_path: tuple[str, ...], window: int | None,
    operation: str, value_path: tuple[str, ...] | None = None, *,
    include_current: bool = False, amount_filter: str | None = None,
    first_seen_missing: bool = False,
) -> _Feature:
    return _Feature(
        frozenset(event_types), key_path, window, operation, value_path,
        include_current, amount_filter, first_seen_missing,
    )


_ACCOUNT = _path("account_id")
_CUSTOMER = _path("customer", "id")
_DEVICE = _path("device_id")
_CARD = _path("card_id")
_PAYEE = _path("counterparty", "account_id")
_AMOUNT = _path("amount")
_AGENT = _path("agent_id")
_FEATURES: dict[str, _Feature] = {
    "f.agents_90m": _feature({"MFS_CASHOUT"}, _ACCOUNT, 90, "distinct", _AGENT, include_current=True),
    "f.bills_20m": _feature({"BILL_PAY"}, _ACCOUNT, 20, "count"),
    "f.card_30m": _feature({"CARD_TXN"}, _CARD, 30, "count"),
    "f.card_cnt_5m": _feature({"CARD_TXN"}, _CARD, 5, "count"),
    "f.card_count_10m": _feature({"CARD_TXN"}, _CARD, 10, "count"),
    "f.card_max_120m": _feature({"CARD_TXN"}, _CARD, 120, "max", _AMOUNT, include_current=True),
    "f.card_max_30m": _feature({"CARD_TXN"}, _CARD, 30, "max", _AMOUNT),
    "f.card_txn_15m": _feature({"CARD_TXN"}, _CARD, 15, "count"),
    "f.cash_count_60m": _feature({"MFS_CASHOUT"}, _CUSTOMER, 60, "count"),
    "f.cash_max_45m": _feature({"MFS_CASHOUT"}, _ACCOUNT, 45, "max", _AMOUNT),
    "f.cashouts_10m": _feature({"MFS_CASHOUT"}, _ACCOUNT, 10, "count"),
    "f.cp_senders_30m": _feature({"TRANSFER"}, _PAYEE, 30, "distinct", _ACCOUNT, include_current=True),
    "f.cust_amt_60m": _feature({"TRANSFER", "LOGIN"}, _CUSTOMER, 60, "sum", _AMOUNT),
    "f.dev_big_60m": _feature({"TRANSFER", "MFS_CASHOUT"}, _DEVICE, 60, "count", amount_filter="gte_10000"),
    "f.dev_fail_30m": _feature({"LOGIN"}, _DEVICE, 30, "count", amount_filter="failed_login"),
    "f.dev_people_60m": _feature({"LOGIN", "TRANSFER"}, _DEVICE, 60, "distinct", _CUSTOMER),
    "f.devices_60m": _feature({"LOGIN"}, _CUSTOMER, 60, "distinct", _DEVICE),
    "f.failed_25m": _feature({"LOGIN"}, _CUSTOMER, 25, "count", amount_filter="failed_login"),
    "f.last_memo": _feature({"TRANSFER"}, _ACCOUNT, None, "latest", _path("memo")),
    "f.last_out_memo": _feature({"TRANSFER", "MFS_CASHOUT"}, _ACCOUNT, None, "latest", _path("memo")),
    "f.last_reset_method": _feature({"PASSWORD_RESET"}, _CUSTOMER, None, "latest", _path("method")),
    "f.mins_since_device_change": _feature({"DEVICE_CHANGE"}, _CUSTOMER, None, "elapsed"),
    "f.mins_since_fail": _feature({"LOGIN"}, _CUSTOMER, None, "elapsed", amount_filter="failed_login"),
    "f.mins_since_login": _feature({"LOGIN"}, _CUSTOMER, None, "elapsed", amount_filter="successful_login"),
    "f.mins_since_out": _feature(_OUTGOING, _ACCOUNT, None, "elapsed"),
    "f.mins_since_reset": _feature({"PASSWORD_RESET"}, _CUSTOMER, None, "elapsed"),
    "f.mins_since_sim_swap": _feature({"SIM_SWAP"}, _CUSTOMER, None, "elapsed"),
    "f.new_device": _feature({"DEVICE_CHANGE"}, _CUSTOMER, None, "latest", _path("new_device_id")),
    "f.out_cnt_60m": _feature(_OUTGOING, _ACCOUNT, 60, "count"),
    "f.out_new_sum_90m": _feature({"TRANSFER"}, _ACCOUNT, 90, "sum", _AMOUNT, first_seen_missing=True),
    "f.out_sum_30m_inc": _feature(_OUTGOING, _ACCOUNT, 30, "sum", _AMOUNT, include_current=True),
    "f.payers_60m": _feature({"TRANSFER"}, _PAYEE, 60, "distinct", _ACCOUNT),
    "f.senders_15m": _feature({"TRANSFER"}, _PAYEE, 15, "distinct", _ACCOUNT, include_current=True),
    "f.senders_to_cp_60m": _feature({"TRANSFER"}, _PAYEE, 60, "distinct", _ACCOUNT, include_current=True),
    "f.small_card_10m": _feature({"CARD_TXN"}, _CARD, 10, "count", amount_filter="lte_100"),
    "f.tr_max_60m": _feature({"TRANSFER"}, _ACCOUNT, 60, "max", _AMOUNT),
}

for _window in _WINDOWS["failed_logins"]:
    _FEATURES[f"f.failed_logins_{_window}m"] = _feature(
        {"LOGIN"}, _CUSTOMER, _window, "count", amount_filter="failed_login"
    )
for _window in _WINDOWS["out_count"]:
    _FEATURES[f"f.out_count_{_window}m"] = _feature(_OUTGOING, _ACCOUNT, _window, "count")
for _window in _WINDOWS["out_sum"]:
    _FEATURES[f"f.out_sum_{_window}m"] = _feature(_OUTGOING, _ACCOUNT, _window, "sum", _AMOUNT)


def collect_required_facts(rules: Iterable[Mapping[str, Any]]) -> set[str]:
    """Return every leaf fact referenced by compiled rules, including nested groups."""
    facts: set[str] = set()

    def visit(node: Any) -> None:
        if isinstance(node, Mapping):
            fact_name = node.get("fact")
            if isinstance(fact_name, str):
                facts.add(fact_name)
                return
            for child in node.values():
                visit(child)
        elif isinstance(node, (list, tuple)):
            for child in node:
                visit(child)

    for rule in rules:
        condition = rule.get("when")
        if condition is not None:
            visit(condition)
    return facts


def build_facts(
    event: Mapping[str, Any],
    history: Iterable[Mapping[str, Any]],
    *,
    balance_before: int | None,
    confirmed_fraud_payees: Iterable[Any],
    required_facts: Iterable[str],
) -> dict[str, Any]:
    """Build only requested, officially defined facts for one rule-engine event.

    Unsupported names, including ``__opaque_missing__:`` compiler sentinels, are
    omitted. A supported fact that is unavailable on this event is included with
    ``None`` so response generation can represent it as missing.
    """
    prior = tuple(history)
    confirmed = tuple(confirmed_fraud_payees)
    requested = set(required_facts)
    result: dict[str, Any] = {}

    for name in requested:
        if name.startswith(OPAQUE_MISSING_PREFIX):
            continue
        if name in _EVENT_PATHS:
            result[name] = _get_path(event, _EVENT_PATHS[name])
        elif name in _FEATURES:
            result[name] = _calculate_feature(name, _FEATURES[name], event, prior)
        elif name in _WINDOW_BUILTINS:
            result[name] = _WINDOW_BUILTINS[name](event, prior, balance_before, confirmed)

    return result


def _get_path(value: Mapping[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = value
    for part in path:
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    return current


def _has_path(value: Mapping[str, Any], path: tuple[str, ...]) -> bool:
    current: Any = value
    for part in path:
        if not isinstance(current, Mapping) or part not in current:
            return False
        current = current[part]
    return True


def _strict_equal(left: Any, right: Any) -> bool:
    return type(left) is type(right) and left == right


def _valid_integer(value: Any) -> bool:
    return type(value) is int


def _timestamp(event: Mapping[str, Any]) -> datetime:
    value = event["ts"]
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("event ts must include a timezone offset")
    return parsed.astimezone(_DHAKA)


def _event_matches_filter(event: Mapping[str, Any], feature: _Feature) -> bool:
    event_type = event.get("type")
    if event_type not in feature.event_types:
        return False
    if feature.amount_filter == "failed_login":
        return event_type == "LOGIN" and event.get("success") is False
    if feature.amount_filter == "successful_login":
        return event_type == "LOGIN" and event.get("success") is True
    if feature.amount_filter == "gte_10000":
        amount = event.get("amount")
        return _valid_integer(amount) and amount >= 10000
    if feature.amount_filter == "lte_100":
        amount = event.get("amount")
        return _valid_integer(amount) and amount <= 100
    if feature.first_seen_missing:
        return event_type == "TRANSFER" and (
            not _has_path(event, _path("counterparty", "first_seen"))
            or _get_path(event, _path("counterparty", "first_seen")) is None
        )
    return True


def _calculate_feature(
    name: str,
    feature: _Feature,
    event: Mapping[str, Any],
    history: Sequence[Mapping[str, Any]],
) -> Any:
    current_key = _get_path(event, feature.key_path)
    if current_key is None:
        return None

    if feature.operation in {"latest", "elapsed"}:
        eligible = [
            prior for prior in history
            if _event_matches_filter(prior, feature)
            and _same_key(prior, feature.key_path, current_key)
        ]
        if not eligible:
            return None
        latest = eligible[-1]  # history is in seq order and ts increases with seq
        if feature.operation == "latest":
            assert feature.value_path is not None
            return _get_path(latest, feature.value_path)
        return _whole_minutes(_timestamp(event) - _timestamp(latest))

    candidates: list[Mapping[str, Any]] = [
        prior for prior in history
        if prior is not event
        and not _same_event_seq(prior, event)
        and _event_matches_filter(prior, feature)
        and _same_key(prior, feature.key_path, current_key)
    ]
    if feature.include_current and _event_matches_filter(event, feature):
        candidates.append(event)

    if feature.window_minutes is not None:
        current_time = _timestamp(event)
        candidates = [
            candidate for candidate in candidates
            if _within_window(candidate, current_time, feature.window_minutes)
        ]

    if feature.operation == "count":
        return len(candidates)
    if feature.operation == "distinct":
        assert feature.value_path is not None
        values = [_get_path(candidate, feature.value_path) for candidate in candidates]
        present = [value for value in values if value is not None]
        return len({_typed_hashable(value) for value in present})
    assert feature.value_path is not None
    amounts = [
        value for candidate in candidates
        if _valid_integer(value := _get_path(candidate, feature.value_path))
    ]
    if feature.operation == "sum":
        return sum(amounts)
    if feature.operation == "max":
        return max(amounts) if amounts else None
    raise AssertionError(f"unknown feature operation: {feature.operation} ({name})")


def _same_event_seq(prior: Mapping[str, Any], current: Mapping[str, Any]) -> bool:
    return "seq" in current and "seq" in prior and _strict_equal(prior["seq"], current["seq"])


def _same_key(event: Mapping[str, Any], key_path: tuple[str, ...], current_key: Any) -> bool:
    value = _get_path(event, key_path)
    return value is not None and _strict_equal(value, current_key)


def _typed_hashable(value: Any) -> tuple[type, Any]:
    # Official identifier fields are scalar. Retain a defensive JSON fallback so
    # distinct values of different JSON types can never collapse (e.g. true/1).
    try:
        hash(value)
        normalized = value
    except TypeError:
        normalized = repr(value)
    return type(value), normalized


def _within_window(event: Mapping[str, Any], current_time: datetime, minutes: int) -> bool:
    try:
        delta = current_time - _timestamp(event)
    except (KeyError, TypeError, ValueError):
        return False
    seconds = delta.total_seconds()
    return 0 <= seconds <= minutes * 60


def _whole_minutes(delta: Any) -> int:
    return int(delta.total_seconds() // 60)


def _builtin_account_balance(event: Mapping[str, Any], history: Sequence[Mapping[str, Any]], balance: int | None, confirmed: Sequence[Any]) -> Any:
    if event.get("type") not in _MONEY_OUT or not _valid_integer(balance):
        return None
    return balance


def _builtin_hour(event: Mapping[str, Any], history: Sequence[Mapping[str, Any]], balance: int | None, confirmed: Sequence[Any]) -> Any:
    if event.get("type") not in _MONEY_OUT:
        return None
    return _timestamp(event).hour


def _builtin_geo_home(event: Mapping[str, Any], history: Sequence[Mapping[str, Any]], balance: int | None, confirmed: Sequence[Any]) -> Any:
    if event.get("type") not in _MONEY_OUT:
        return None
    geo_path, home_path = _path("geo"), _path("customer", "home_geo")
    geo, home = _get_path(event, geo_path), _get_path(event, home_path)
    if geo is None or home is None:
        return None
    return _strict_equal(geo, home)


def _builtin_amount_pct(event: Mapping[str, Any], history: Sequence[Mapping[str, Any]], balance: int | None, confirmed: Sequence[Any]) -> Any:
    if event.get("type") not in _MONEY_OUT:
        return None
    amount = event.get("amount")
    average = _get_path(event, _path("customer", "avg_monthly_out"))
    if not _valid_integer(amount) or not _valid_integer(average):
        return None
    return amount * 100 // max(1, average)


def _builtin_is_new(event: Mapping[str, Any], history: Sequence[Mapping[str, Any]], balance: int | None, confirmed: Sequence[Any]) -> Any:
    if event.get("type") != "TRANSFER":
        return None
    path = _path("counterparty", "first_seen")
    if not _has_path(event, path):
        return None
    return _get_path(event, path) is None


def _builtin_first_seen_days(event: Mapping[str, Any], history: Sequence[Mapping[str, Any]], balance: int | None, confirmed: Sequence[Any]) -> Any:
    if event.get("type") != "TRANSFER":
        return None
    first_seen = _get_path(event, _path("counterparty", "first_seen"))
    if first_seen is None:
        return None
    current_day = _timestamp(event).date()
    return (current_day - date.fromisoformat(first_seen)).days


def _builtin_confirmed_fraud(event: Mapping[str, Any], history: Sequence[Mapping[str, Any]], balance: int | None, confirmed: Sequence[Any]) -> Any:
    if event.get("type") != "TRANSFER":
        return None
    path = _path("counterparty", "account_id")
    payee = _get_path(event, path)
    if payee is None:
        return None
    return any(_strict_equal(payee, known) for known in confirmed)


def _builtin_beneficiary_minutes(event: Mapping[str, Any], history: Sequence[Mapping[str, Any]], balance: int | None, confirmed: Sequence[Any]) -> Any:
    if event.get("type") != "TRANSFER":
        return None
    customer = _get_path(event, _CUSTOMER)
    payee = _get_path(event, _PAYEE)
    if customer is None or payee is None:
        return None
    matches = [
        past for past in history
        if past.get("type") == "BENEFICIARY_ADD"
        and _same_key(past, _CUSTOMER, customer)
        and _same_key(past, _path("beneficiary", "account_id"), payee)
    ]
    if not matches:
        return None
    return _whole_minutes(_timestamp(event) - _timestamp(matches[-1]))


_WINDOW_BUILTINS = {
    "account.balance": _builtin_account_balance,
    "txn.hour": _builtin_hour,
    "txn.geo_is_home": _builtin_geo_home,
    "txn.amount_pct_of_monthly_avg": _builtin_amount_pct,
    "counterparty.is_new": _builtin_is_new,
    "counterparty.first_seen_days": _builtin_first_seen_days,
    "counterparty.confirmed_fraud": _builtin_confirmed_fraud,
    "counterparty.mins_since_beneficiary_add": _builtin_beneficiary_minutes,
}


__all__ = ["build_facts", "collect_required_facts"]
