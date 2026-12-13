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
REAL_RENDER_SLOT = compose.render_slot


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
    assert client.get(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, headers=family).status_code == 200  # a fixed time: after 22:00 the plan has no slot (409)
    token = client.post(f"/api/v1/displays/{made['id']}/token", headers=ADMIN)
    assert token.status_code in (200, 201), token.text
    shown = {"Authorization": f"Bearer {token.json()['token']}"}
    assert client.get(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, headers=shown).status_code == 403
    assert client.post(f"/api/v1/displays/{made['id']}/render", json=sample(), headers=shown).status_code == 403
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
    for key, value in (("layout", "tomorrow"), ("template", "../../x")):
        sneaky = sample()
        sneaky["screens"]["school-morning"] = {"kind": "screen", "title": "x", "sources": [], "picture": None,
                                               key: value}
        assert client.post(f"/api/v1/displays/{made['id']}/render", json=sneaky, headers=ADMIN).status_code == 422
    assert not seen


def test_an_unknown_display_is_404_before_the_draft_is_checked(client):
    assert client.post("/api/v1/displays/999/render", json={"nope": 1}, headers=ADMIN).status_code == 404


def test_a_big_draft_is_413(client):
    made = display(client)
    big = sample()
    big["note"] = "x" * (300 * 1024)
    assert client.post(f"/api/v1/displays/{made['id']}/render", json=big, headers=ADMIN).status_code == 413


def test_a_render_waiting_too_long_is_503(client, monkeypatch):
    made = display(client)
    monkeypatch.setattr(compose, "render_slot", REAL_RENDER_SLOT)  # the real one, with the lock taken
    monkeypatch.setattr(compose, "RENDER_WAIT", 0.05)
    with compose._preview_lock:
        busy = client.get(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, headers=ADMIN)
    assert busy.status_code == 503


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
    for word in ("art-mode", "off"):
        draft["playlist"]["School day"]["Early"] = word
        shown = client.post(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, json=draft, headers=ADMIN)
        assert shown.status_code == 409 and word in shown.json()["detail"]


def test_a_render_that_fails_is_503_without_the_reason(client, monkeypatch):
    made = display(client)

    def broken(*args, **kwargs):
        raise render.RenderError("secret path /Users/x")

    monkeypatch.setattr(compose, "render_slot", broken)
    failed = client.get(f"/api/v1/displays/{made['id']}/render", params={"at": AT}, headers=ADMIN)
    assert failed.status_code == 503 and "secret" not in failed.text
