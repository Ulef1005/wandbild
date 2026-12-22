"""The import estimate and the month's spend and cap on the AI connection route (#285, #61 slice 2)."""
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
    connections.save_ai("openrouter", "m/one", None)
    return tmp_path


def status(pictures=None):
    with TestClient(app) as client:
        return client.get("/api/v1/connections/ai", params={} if pictures is None else {"pictures": pictures}, headers=ADMIN)


def test_the_estimate_is_the_count_times_the_price_of_one_picture(home):
    for index in range(4):
        ai.record(NOW, 100, 20, 0.05)
    found = status(30).json()
    assert found["estimate_per_picture_eur"] == 0.05 and found["estimate_eur"] == 1.5
    assert status(0).json()["estimate_eur"] == 0


def test_before_any_call_it_uses_the_floor_and_without_a_count_there_is_no_estimate(home):
    assert status(10).json()["estimate_eur"] == round(ai.FLOOR * 10, 4)
    assert status().json()["estimate_eur"] is None


def test_there_is_no_estimate_without_a_connection_or_on_device(home):
    connections.save_ai("on-device", "m", "http://127.0.0.1:1")
    assert status(5).json()["estimate_eur"] is None


def test_the_status_shows_this_months_spend_and_the_cap_together(home):
    ai.record(datetime.now(timezone.utc), 100, 20, 0.5)
    found = status(1).json()
    assert found["spent"]["eur"] == 0.5 and found["spent"]["pictures"] == 1
    assert found["limits"]["cap_eur"] == ai.DEFAULT_CAP


def test_a_bad_count_is_422(home):
    assert status(-1).status_code == 422 and status(1000000).status_code == 422
