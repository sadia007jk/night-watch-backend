from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from confest import TestCompiler, config, event, start, transfer


def test_member2_engine_is_wired_into_member3_service_by_default():
    compiled_rules = {
        "version": "compiled-test-rules",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [{
            "id": "AMOUNT-HOLD",
            "priority": 1,
            "enabled": True,
            "when": {"fact": "event.amount", "op": "gte", "value": 400},
            "then": {"decision": "HOLD", "reason": "CARD_TESTING"},
            "stop": True,
        }],
    }
    application = create_app(compiler=TestCompiler())
    with TestClient(application) as client:
        start(client, cfg=config(rules=compiled_rules))
        response = client.post("/decide", json=transfer(2, amount=500))

    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "HOLD"
    assert body["reason_codes"] == ["CARD_TESTING"]
    assert body["matched_rules"] == ["AMOUNT-HOLD"]
    assert body["balance_after"] == 500
    assert body["facts"] == {}
