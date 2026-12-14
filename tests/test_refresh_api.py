"""GET/PUT /api/v1/refresh and a display's own refresh (#293, #60 slice 2)."""
import pytest
from fastapi.testclient import TestClient

from wandbild import callers, displaysetup, playlist, store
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


def test_the_house_rate_is_24_until_set_and_a_saved_one_is_read_back(client, monkeypatch):
    monkeypatch.delenv("APP_REFRESH", raising=False)
    assert client.get("/api/v1/refresh", headers=ADMIN).json() == {"refresh": 24}
    put = client.put("/api/v1/refresh", json={"refresh": 3}, headers=ADMIN)
    assert put.status_code == 200 and put.json() == {"refresh": 3}
    assert client.get("/api/v1/refresh", headers=ADMIN).json() == {"refresh": 3}
    assert client.put("/api/v1/refresh", json={"refresh": None}, headers=ADMIN).json() == {"refresh": 24}


@pytest.mark.parametrize("value", [0, 2, 5, 12, 48, -1, "x", 1.5])
def test_a_rate_that_is_none_of_the_four_is_422_and_changes_nothing(client, monkeypatch, value):
    monkeypatch.delenv("APP_REFRESH", raising=False)
    client.put("/api/v1/refresh", json={"refresh": 6}, headers=ADMIN)
    assert client.put("/api/v1/refresh", json={"refresh": value}, headers=ADMIN).status_code == 422
    assert client.get("/api/v1/refresh", headers=ADMIN).json() == {"refresh": 6}


def test_the_body_names_the_key_and_nothing_else(client):
    assert client.put("/api/v1/refresh", json={}, headers=ADMIN).status_code == 422
    assert client.put("/api/v1/refresh", json={"refresh": 1, "x": 1}, headers=ADMIN).status_code == 422


def test_family_reads_and_cannot_write_and_nobody_without_a_token_does_either(client, family):
    assert client.get("/api/v1/refresh", headers=family).status_code == 200
    assert client.put("/api/v1/refresh", json={"refresh": 1}, headers=family).status_code == 403
    assert client.get("/api/v1/refresh").status_code == 401 and client.put("/api/v1/refresh", json={"refresh": 1}).status_code == 401


def test_a_display_has_its_own_rate_and_null_returns_it_to_the_house(client):
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    assert shown["refresh"] is None
    put = client.put(f"/api/v1/displays/{shown['id']}", json={"refresh": 1}, headers=ADMIN)
    assert put.status_code == 200 and put.json()["refresh"] == 1
    assert client.get(f"/api/v1/displays/{shown['id']}", headers=ADMIN).json()["refresh"] == 1
    other = client.put(f"/api/v1/displays/{shown['id']}", json={"name": "Flur 2"}, headers=ADMIN).json()
    assert other["refresh"] == 1  # a key not named stays
    assert client.put(f"/api/v1/displays/{shown['id']}", json={"refresh": None}, headers=ADMIN).json()["refresh"] is None


@pytest.mark.parametrize("value", [5, 0, 12, "3", True])
def test_a_display_rate_of_5_is_422(client, value):
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    response = client.put(f"/api/v1/displays/{shown['id']}", json={"refresh": value}, headers=ADMIN)
    assert response.status_code == 422
    assert client.get(f"/api/v1/displays/{shown['id']}", headers=ADMIN).json()["refresh"] is None


def test_family_cannot_set_a_display_rate(client, family):
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    assert client.put(f"/api/v1/displays/{shown['id']}", json={"refresh": 3}, headers=family).status_code == 403
