from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings
from app.main import create_app

FIXTURE_CANDIDATES = [
    Path(__file__).parent / "fixtures" / "Night_Watch_Night_0.json",
    Path(__file__).parents[1] / "Night_Watch_Night_0.json",
]


@pytest.mark.asyncio
async def test_night_zero_http_responses_match_supplied_fixture():
    fixture_path = next((path for path in FIXTURE_CANDIDATES if path.exists()), None)
    if fixture_path is None:
        pytest.skip("Night_Watch_Night_0.json was not supplied")

    settings = Settings.from_env()
    if not settings.rule_compiler:
        pytest.skip("Night 0 requires Member 1's real compiler via NIGHTWATCH_RULE_COMPILER")

    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    assert fixture.get("night") == "P-03"
    deliveries = fixture.get("deliveries")
    assert isinstance(deliveries, list) and deliveries

    app = create_app(settings=settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://night-watch") as client:
        index = 0
        while index < len(deliveries):
            wave = deliveries[index].get("wave", "seq")
            end = index + 1
            while end < len(deliveries) and deliveries[end].get("wave", "seq") == wave:
                end += 1
            group = deliveries[index:end]

            if wave == "seq" or len(group) == 1:
                results = [await client.post("/decide", json=item["event"]) for item in group]
            else:
                # The fixture's wave field identifies deliveries that the
                # grader releases together (including out-of-order waves).
                results = await asyncio.gather(*[
                    client.post("/decide", json=item["event"]) for item in group
                ])

            for expected, actual in zip(group, results, strict=True):
                assert actual.status_code == expected["status"], expected["event"]
                actual_body = actual.json()
                expected_body = expected["body"]
                # The specification explicitly says explanation is unscored.
                actual_body.pop("explanation", None)
                expected_body = dict(expected_body)
                expected_body.pop("explanation", None)
                assert actual_body == expected_body, expected["event"]
            index = end
