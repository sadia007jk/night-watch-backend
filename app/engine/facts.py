from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

from app.integration.interfaces import DecisionContext

# Only event paths explicitly published in Rule Language §2 are supported.
EVENT_FACT_PATHS: frozenset[str] = frozenset(
    {
        "event.type",
        "event.amount",
        "event.account_id",
        "event.customer.id",
        "event.customer.segment",
        "event.customer.age_band",
        "event.customer.account_age_days",
        "event.customer.last_active_days",
        "event.customer.avg_monthly_out",
        "event.customer.home_geo",
        "event.geo",
        "event.device_id",
        "event.rail",
        "event.memo",
        "event.counterparty.account_id",
        "event.counterparty.bank",
        "event.counterparty.name",
        "event.counterparty.first_seen",
        "event.agent_id",
        "event.card_id",
        "event.merchant.id",
        "event.merchant.category",
        "event.merchant.country",
        "event.entry_mode",
        "event.biller_category",
        "event.source",
        "event.source_country",
        "event.success",
        "event.old_device_id",
        "event.new_device_id",
        "event.method",
        "event.beneficiary.account_id",
        "event.beneficiary.bank",
        "event.beneficiary.name",
        "event.ref_seq",
        "event.verdict",
    }
)

BUILTIN_FACTS: frozenset[str] = frozenset(
    {
        "account.balance",
        "txn.hour",
        "txn.geo_is_home",
        "txn.amount_pct_of_monthly_avg",
        "counterparty.is_new",
        "counterparty.first_seen_days",
        "counterparty.confirmed_fraud",
        "counterparty.mins_since_beneficiary_add",
    }
)

MONEY_OUT_TYPES: frozenset[str] = frozenset(
    {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}
)


def get_path(data: Mapping[str, Any], dotted_path: str) -> Any:
    """Read an object-only dotted path. Missing and explicit null both return None."""
    current: Any = data
    for part in dotted_path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
        if current is None:
            return None
    return current


def event_fact(name: str, event: Mapping[str, Any]) -> Any:
    """Resolve a published event.<path> fact; unsupported paths are missing."""
    if name not in EVENT_FACT_PATHS:
        return None
    return get_path(event, name.removeprefix("event."))


def _timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed
    except ValueError:
        return None


def _money_out(event: Mapping[str, Any]) -> bool:
    return event.get("type") in MONEY_OUT_TYPES


def _first_seen_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def _latest_beneficiary_add(
    event: Mapping[str, Any], context: DecisionContext
) -> datetime | None:
    current_customer = get_path(event, "customer.id")
    payee_id = get_path(event, "counterparty.account_id")
    if current_customer is None or payee_id is None:
        return None

    source: Iterable[Mapping[str, Any]] = context.beneficiary_events or context.history
    candidates: list[datetime] = []
    current_ts = _timestamp(event.get("ts"))
    if current_ts is None:
        return None
    for past in source:
        if past.get("type") != "BENEFICIARY_ADD":
            continue
        if get_path(past, "customer.id") != current_customer:
            continue
        if get_path(past, "beneficiary.account_id") != payee_id:
            continue
        past_ts = _timestamp(past.get("ts"))
        if past_ts is not None and past_ts < current_ts:
            candidates.append(past_ts)
    return max(candidates) if candidates else None


def calculate_builtin_fact(
    name: str, event: Mapping[str, Any], context: DecisionContext
) -> Any:
    """Calculate one Rule Language §1.5 built-in fact (None means missing)."""
    if name not in BUILTIN_FACTS:
        return None

    event_type = event.get("type")
    if name == "account.balance":
        return context.available_balance if _money_out(event) else None

    if name == "txn.hour":
        if not _money_out(event):
            return None
        stamp = _timestamp(event.get("ts"))
        if stamp is None:
            return None
        return stamp.astimezone(ZoneInfo(context.timezone)).hour

    if name == "txn.geo_is_home":
        if not _money_out(event) or event.get("geo") is None:
            return None
        home_geo = get_path(event, "customer.home_geo")
        if home_geo is None:
            return None
        return event["geo"] == home_geo

    if name == "txn.amount_pct_of_monthly_avg":
        if not _money_out(event):
            return None
        amount = event.get("amount")
        average = get_path(event, "customer.avg_monthly_out")
        if not _is_integer(amount) or not _is_integer(average):
            return None
        return (amount * 100) // max(1, average)

    if event_type != "TRANSFER":
        return None

    if name == "counterparty.is_new":
        counterparty = event.get("counterparty")
        if not isinstance(counterparty, Mapping) or "first_seen" not in counterparty:
            return None
        return counterparty.get("first_seen") is None

    if name == "counterparty.first_seen_days":
        first_seen = _first_seen_date(get_path(event, "counterparty.first_seen"))
        stamp = _timestamp(event.get("ts"))
        if first_seen is None or stamp is None:
            return None
        local_date = stamp.astimezone(ZoneInfo(context.timezone)).date()
        return (local_date - first_seen).days

    if name == "counterparty.confirmed_fraud":
        payee_id = get_path(event, "counterparty.account_id")
        if payee_id is None:
            return None
        return payee_id in context.confirmed_fraudsters

    if name == "counterparty.mins_since_beneficiary_add":
        latest = _latest_beneficiary_add(event, context)
        stamp = _timestamp(event.get("ts"))
        if latest is None or stamp is None:
            return None
        return int((stamp - latest).total_seconds() // 60)

    return None


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
