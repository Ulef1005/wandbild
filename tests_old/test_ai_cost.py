"""The price of tagging one picture on the AI connection's status (#284, #61 slice 1)."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from wandbild import ai, connections, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()
    return tmp_path


def test_before_any_call_the_price_is_the_estimate(home):
    connections.save_ai("openrouter", "m/one", None)
    assert connections.ai_status()["cost_per_picture"] == {"eur": ai.FLOOR, "basis": "estimate", "calls": 0}


def test_after_calls_it_is_the_average_of_the_last_twenty(home):
    connections.save_ai("openrouter", "m/one", None)
    for index in range(25):
        ai.record(NOW, 100, 20, 1.0 if index < 5 else 0.10)  # the first five fall out of the window
    found = connections.ai_status()["cost_per_picture"]
    assert found == {"eur": 0.10, "basis": "average", "calls": 20}


def test_on_device_costs_nothing(home):
    connections.save_ai("on-device", "local", "http://127.0.0.1:11434")
    ai.record(NOW, 1, 1, 0.5)
    assert connections.ai_status()["cost_per_picture"] == {"eur": 0.0, "basis": "on-device", "calls": 0}


def test_the_route_carries_it_for_admin_and_family(home):
    connections.save_ai("anthropic", "claude-x", None)
    with TestClient(app) as client:
        found = client.get("/api/v1/connections/ai", headers=ADMIN).json()
    assert found["cost_per_picture"]["basis"] == "estimate" and found["cost_per_picture"]["eur"] == ai.FLOOR


def test_the_status_has_the_estimate_and_what_the_month_has_spent(home):
    connections.save_ai("openrouter", "m/one", None)
    assert connections.ai_status()["estimate_per_picture_eur"] == ai.FLOOR
    ai.record(datetime.now(timezone.utc), 10, 5, 0.25)
    ai.record(datetime.now(timezone.utc), 10, 5, 0.5)
    spent = ai.spent_this_month()
    assert spent["eur"] == 0.75 and spent["pictures"] == 2 and len(spent["month"]) == 7
    assert connections.ai_status()["spent"] == spent
    connections.save_ai("on-device", "m", "http://127.0.0.1:1")
    assert connections.ai_status()["estimate_per_picture_eur"] is None
