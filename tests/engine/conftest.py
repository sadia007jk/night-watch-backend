from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.integration.interfaces import DecisionContext


@pytest.fixture
def stamp():
    def _stamp(minutes: int = 0, seconds: int = 0) -> str:
        value = datetime(2026, 12, 10, 22, 0, 0) + timedelta(minutes=minutes, seconds=seconds)
        return value.strftime("%Y-%m-%dT%H:%M:%S+06:00")
    return _stamp


@pytest.fixture
def context():
    return DecisionContext(
        available_balance=8750,
        history=(),
        confirmed_fraudsters=frozenset(),
        beneficiary_events=(),
        account_customer_ids={"A-1": "C-1", "A-2": "C-2"},
        timezone="Asia/Dhaka",
    )


def event_base(*, event_type="TRANSFER", ts="2026-12-10T22:00:00+06:00", **extra):
    value = {
        "session_id": "S-1", "seq": 10, "type": event_type,
        "ts": ts, "received_at": ts,
        "customer": {"id": "C-1", "segment": "SALARIED", "age_band": "26-35",
                     "account_age_days": 1000, "last_active_days": 2,
                     "avg_monthly_out": 20000, "home_geo": "Rajshahi"},
        "account_id": "A-1", "amount": 500, "device_id": "D-1",
        "geo": "Rajshahi", "rail": "NPSB",
        "counterparty": {"account_id": "X-1", "bank": "Other Bank", "name": "Payee", "first_seen": None},
        "memo": "test memo", "card_id": "CARD-1",
        "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"},
        "entry_mode": "ONLINE", "biller_category": "ELECTRICITY",
        "source": "Employer", "source_country": "SA", "success": True,
        "old_device_id": "D-OLD", "new_device_id": "D-NEW", "method": "SMS_OTP",
        "agent_id": "AG-1", "beneficiary": {"account_id": "X-1", "bank": "Other Bank", "name": "Payee"},
        "ref_seq": 4, "verdict": "LEGIT",
    }
    value.update(extra)
    return value
