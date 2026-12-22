"""GET/PUT /api/v1/quiet-hours and a display's own quiet_hours (#83 slice 3)."""
import pytest
from fastapi.testclient import TestClient

from wandbild import callers, config_store, displaysetup, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
WEB = {"name": "Flur", "adapter": "web", "resolution": "1920x1080"}


@pytest.fixture
def client():
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()}})
    with TestClient(app) as test:
        yield test


@pytest.fixture
def family(client):
    return {"Authorization": f"Bearer {callers.add('mama', 'family')}"}


def test_no_window_is_null_and_a_saved_one_is_read_back(client, monkeypatch):
    monkeypatch.delenv("APP_QUIET_HOURS", raising=False)
    assert client.get("/api/v1/quiet-hours", headers=ADMIN).json() == {"quiet_hours": None}
    put = client.put("/api/v1/quiet-hours", json={"quiet_hours": "22:00-06:00"}, headers=ADMIN)
    assert put.status_code == 200 and put.json() == {"quiet_hours": "22:00-06:00"}
    assert client.get("/api/v1/quiet-hours", headers=ADMIN).json() == {"quiet_hours": "22:00-06:00"}
    assert config_store.get("APP_QUIET_HOURS") == "22:00-06:00"
    cleared = client.put("/api/v1/quiet-hours", json={"quiet_hours": None}, headers=ADMIN)
    assert cleared.status_code == 200 and cleared.json() == {"quiet_hours": None}


@pytest.mark.parametrize("text", ["25:00-06:00", "22:00-22:00", "22:00", "", " 22:00-06:00", "22:00-24:00", 2200])
def test_a_text_that_is_no_window_is_422_and_changes_nothing(client, monkeypatch, text):
    monkeypatch.delenv("APP_QUIET_HOURS", raising=False)
    client.put("/api/v1/quiet-hours", json={"quiet_hours": "21:00-07:00"}, headers=ADMIN)
    response = client.put("/api/v1/quiet-hours", json={"quiet_hours": text}, headers=ADMIN)
    assert response.status_code == 422
    assert client.get("/api/v1/quiet-hours", headers=ADMIN).json() == {"quiet_hours": "21:00-07:00"}


def test_the_body_must_name_the_key_and_nothing_else(client):
    assert client.put("/api/v1/quiet-hours", json={}, headers=ADMIN).status_code == 422
    assert client.put("/api/v1/quiet-hours", json={"quiet_hours": None, "x": 1}, headers=ADMIN).status_code == 422


def test_a_setting_written_any_other_way_is_checked_too():
    store.migrate()
    with pytest.raises(config_store.ConfigError):
        config_store.put_setting("APP_QUIET_HOURS", "bad")
    with pytest.raises(config_store.ConfigError):
        config_store.apply_settings({"APP_QUIET_HOURS": "22:00-22:00"})
    config_store.apply_settings({"APP_QUIET_HOURS": "22:00-06:00"})


def test_nobody_without_a_token_reads_or_writes(client):
    assert client.get("/api/v1/quiet-hours").status_code == 401
    assert client.put("/api/v1/quiet-hours", json={"quiet_hours": None}).status_code == 401


def test_a_display_gets_its_own_window_and_null_clears_it(client):
    made = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    url = f"/api/v1/displays/{made['id']}"
    assert client.get(url, headers=ADMIN).json()["quiet_hours"] is None
    put = client.put(url, json={"quiet_hours": "20:00-07:30"}, headers=ADMIN)
    assert put.status_code == 200 and put.json()["quiet_hours"] == "20:00-07:30"
    assert client.get(url, headers=ADMIN).json()["quiet_hours"] == "20:00-07:30"
    assert client.put(url, json={"name": "Flur 2"}, headers=ADMIN).json()["quiet_hours"] == "20:00-07:30"  # untouched
    assert client.put(url, json={"quiet_hours": None}, headers=ADMIN).json()["quiet_hours"] is None


@pytest.mark.parametrize("text", ["25:00-06:00", "22:00-22:00", "nonsense", 5])
def test_a_bad_display_window_is_422(client, text):
    made = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    response = client.put(f"/api/v1/displays/{made['id']}", json={"quiet_hours": text}, headers=ADMIN)
    assert response.status_code == 422
    assert displaysetup.get(made["id"])["quiet_hours"] is None


def test_family_reads_and_cannot_write(client, family, monkeypatch):
    monkeypatch.delenv("APP_QUIET_HOURS", raising=False)
    assert client.get("/api/v1/quiet-hours", headers=family).status_code == 200
    assert client.put("/api/v1/quiet-hours", json={"quiet_hours": "22:00-06:00"}, headers=family).status_code == 403
    made = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    assert client.put(f"/api/v1/displays/{made['id']}", json={"quiet_hours": "22:00-06:00"}, headers=family).status_code == 403
