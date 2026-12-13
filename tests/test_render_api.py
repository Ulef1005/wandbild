"""GET and POST /api/v1/displays/{id}/render: a picture of what a display shows, stored nowhere (#14 slice 4)."""
import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from wandbild import calendars, callers, compose, daytype, playlist, render, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
AT = "2026-12-09T06:10:00"  # a Wednesday morning: School day, slot Early
JPEG = b"\xff\xd8\xff fake"


def sample() -> dict:
    return json.loads(json.dumps(playlist.load_sample()))


@pytest.fixture(autouse=True)
def household(monkeypatch):
    monkeypatch.setattr(calendars, "children", lambda: daytype.CHILDREN)


@pytest.fixture
def seen(monkeypatch):
    calls = []

    def fake(slot, runner, source="live", resolution="1920x1080"):
        calls.append((slot, source, resolution))
        return JPEG

    monkeypatch.setattr(compose, "render_slot", fake)
    return calls


@pytest.fixture
def client(seen):
    store.migrate()
    store.seed({"playlists": {"main": sample()}})
    with TestClient(app) as test:
        yield test


def display(client, plan="main", name="Flur"):
    body = {"name": name, "adapter": "web", "resolution": "1280x720", **({"plan": plan} if plan else {})}
    made = client.post("/api/v1/displays", json=body, headers=ADMIN)
    assert made.status_code == 201, made.text
    return made.json()


def rows() -> tuple[int, int]:
    with closing(store.connect()) as connection:
        return (connection.execute("SELECT COUNT(*) FROM playlists").fetchone()[0],
                connection.execute("SELECT COUNT(*) FROM tvs").fetchone()[0])


def test_get_renders_the_screen_the_plan_shows_at_that_time(client, seen):
    made = display(client)
    got = client.get(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, headers=ADMIN)
    assert got.status_code == 200 and got.content == JPEG and got.headers["content-type"] == "image/jpeg"
    assert got.headers["cache-control"] == "no-store"
    slot, source, resolution = seen[0]
    assert slot["screen"] == "school-morning" and source == "live" and resolution == "1280x720"


def test_a_family_caller_may_read_but_a_display_may_not(client):
    made = display(client)
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert client.get(f"/api/v1/displays/{made['id']}/render", headers=family).status_code == 200
    token = client.post(f"/api/v1/displays/{made['id']}/token", headers=ADMIN)
    shown = {"Authorization": f"Bearer {token.json()['token']}"} if token.status_code in (200, 201) else None
    if shown:
        assert client.get(f"/api/v1/displays/{made['id']}/render", headers=shown).status_code == 403
    assert client.get(f"/api/v1/displays/{made['id']}/render").status_code == 401


def test_post_renders_a_draft_and_stores_nothing(client, seen):
    made = display(client)
    draft = sample()
    draft["screens"]["school-morning"]["title"] = "Draft"
    before = rows()
    got = client.post(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, json=draft, headers=ADMIN)
    assert got.status_code == 200 and got.content == JPEG
    assert rows() == before and store.get_plan("main") == sample()


def test_family_post_is_403(client):
    made = display(client)
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert client.post(f"/api/v1/displays/{made['id']}/render", json=sample(), headers=family).status_code == 403


def test_a_draft_the_plan_check_refuses_is_422_and_renders_nothing(client, seen):
    made = display(client)
    bad = sample()
    bad["screens"]["school-morning"]["html"] = "/etc/hosts"
    before = rows()
    refused = client.post(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, json=bad, headers=ADMIN)
    assert refused.status_code == 422 and not seen and rows() == before
    outside = sample()
    outside["screens"]["school-morning"]["html"] = "design/../README.md"
    assert client.post(f"/api/v1/displays/{made['id']}/render", json=outside, headers=ADMIN).status_code == 422


def test_unknown_retired_or_planless_display(client):
    assert client.get("/api/v1/displays/999/render", headers=ADMIN).status_code == 404
    made = display(client)
    bare = display(client, plan=None, name="Leer")
    assert client.get(f"/api/v1/displays/{bare['id']}/render", headers=ADMIN).status_code == 409
    client.delete(f"/api/v1/displays/{made['id']}", headers=ADMIN)
    assert client.get(f"/api/v1/displays/{made['id']}/render", headers=ADMIN).status_code == 404
    assert client.post(f"/api/v1/displays/{made['id']}/render", json=sample(), headers=ADMIN).status_code == 404


def test_art_mode_and_off_have_no_picture_of_ours(client):
    made = display(client)
    draft = sample()
    draft["playlist"]["School day"]["Early"] = "art-mode"
    shown = client.post(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, json=draft, headers=ADMIN)
    assert shown.status_code == 409 and "art-mode" in shown.json()["detail"]


def test_a_render_that_fails_is_503_without_the_reason(client, monkeypatch):
    made = display(client)

    def broken(*args, **kwargs):
        raise render.RenderError("secret path /Users/x")

    monkeypatch.setattr(compose, "render_slot", broken)
    failed = client.get(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, headers=ADMIN)
    assert failed.status_code == 503 and "secret" not in failed.text
