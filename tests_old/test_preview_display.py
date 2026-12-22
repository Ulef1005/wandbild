"""GET /api/v1/preview?display={id}: each display's own plan (#12 slice 3)."""
import json

import pytest
from fastapi.testclient import TestClient

from wandbild import calendars, daytype, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
AT = "2026-12-09T06:10:00"  # a Wednesday morning: School day, slot Early


@pytest.fixture(autouse=True)
def household(monkeypatch):
    monkeypatch.setattr(calendars, "children", lambda: daytype.CHILDREN)


@pytest.fixture
def client():
    store.migrate()
    other = json.loads(json.dumps(playlist.load_sample()))
    other["playlist"]["School day"]["Early"] = "tomorrow"  # a different screen at the same hour
    store.seed({"playlists": {"main": playlist.load_sample(), "other": other}})
    with TestClient(app) as test:
        yield test


def make(client, name, plan="main"):
    body = {"name": name, "adapter": "web", "resolution": "1920x1080", **({"plan": plan} if plan else {})}
    return client.post("/api/v1/displays", json=body, headers=ADMIN).json()


def now_screen(client, **query):
    body = client.get("/api/v1/preview", params={"hours": 3, "at": AT, **query}, headers=ADMIN)
    assert body.status_code == 200, body.text
    return body.json()["timeline"][0]["screen"], body.json()["sample"]


def test_two_displays_show_two_timelines(client):
    first, second = make(client, "Flur"), make(client, "Kueche", plan="other")
    assert now_screen(client, display=first["id"]) == ("school-morning", False)
    assert now_screen(client, display=second["id"]) == ("tomorrow", False)


def test_without_display_it_is_the_first_displays_plan_as_before(client):
    make(client, "Flur")
    make(client, "Kueche", plan="other")
    assert now_screen(client) == ("school-morning", False)


def test_an_unknown_or_retired_display_is_404(client):
    made = make(client, "Flur")
    assert client.get("/api/v1/preview", params={"display": 999}, headers=ADMIN).status_code == 404
    client.delete(f"/api/v1/displays/{made['id']}", headers=ADMIN)
    assert client.get("/api/v1/preview", params={"display": made["id"]}, headers=ADMIN).status_code == 404


def test_a_display_without_a_plan_shows_the_sample(client):
    bare = make(client, "Leer", plan=None)
    assert now_screen(client, display=bare["id"])[1] is True


def test_a_bad_display_is_422_and_the_days_take_no_display(client):
    assert client.get("/api/v1/preview", params={"display": "x"}, headers=ADMIN).status_code == 422
    first = client.get("/api/v1/daytypes?days=2&at=2026-12-09T06:10:00", headers=ADMIN).json()
    assert client.get("/api/v1/daytypes?days=2&at=2026-12-09T06:10:00&display=1", headers=ADMIN).json() == first
