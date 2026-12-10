import pytest
from fastapi.testclient import TestClient

class TestCompiler:
    def compile_ruleset(self, ruleset):
        # Pass-through compiler for tests
        return ruleset

def config(**kwargs):
    base = {
        "night_start": "2026-12-10T22:30:00+06:00",
        "night_end": "2026-12-11T04:00:00+06:00",
        "hold_capacity_per_hour": 5,
        "gap_timeout_ms": 1500,
        "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 1000}],
        "rules": {"default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []}
    }
    base.update(kwargs)
    return base

def event(event_type="TRANSFER", **kwargs):
    base = {
        "session_id": "S-1", "seq": 2, "type": event_type,
        "ts": "2026-12-10T22:35:00+06:00", "received_at": "2026-12-10T22:35:01+06:00",
        "customer": {"id": "C-1", "segment": "SALARIED", "age_band": "26-35",
                     "account_age_days": 1000, "last_active_days": 1,
                     "avg_monthly_out": 20000, "home_geo": "Rajshahi"},
        "account_id": "A-1", "amount": 100,
        "device_id": "D-1", "geo": "Rajshahi", "rail": "NPSB",
        "counterparty": {"account_id": "X-1", "bank": "Other", "name": "Payee", "first_seen": None}
    }
    base.update(kwargs)
    return base

def start(client, cfg=None):
    if cfg is None:
        cfg = config()
    ev = event(event_type="SESSION_START", seq=1, config=cfg)
    return client.post("/decide", json=ev)

def transfer(seq=2, **kwargs):
    return event(event_type="TRANSFER", seq=seq, **kwargs)