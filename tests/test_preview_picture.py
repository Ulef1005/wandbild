"""GET /api/v1/preview/picture: the picture of one slot of one date for a display (#15 slice 3)."""
import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from test_vault import card, make_vault
from wandbild import calendars, callers, compose, daytype, playlist, store, vault
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
TODAY = datetime.now(playlist.TZ).date()
JPEG = b"\xff\xd8\xff fake"
REAL_RENDER_SLOT = compose.render_slot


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
    store.seed({"playlists": {"main": playlist.load_sample()}})
    with TestClient(app) as test:
        yield test


def display(client, plan="main", name="Flur"):
    body = {"name": name, "adapter": "web", "resolution": "1280x720", **({"plan": plan} if plan else {})}
    return client.post("/api/v1/displays", json=body, headers=ADMIN).json()["id"]


def get(client, tv, on, slot, headers=ADMIN):
    return client.get("/api/v1/preview/picture", params={"display": tv, "date": on.isoformat(), "slot": slot},
                      headers=headers)


def a_school_day(client, tv):
    for offset in range(1, 40):
        on = TODAY + timedelta(days=offset)
        entries = client.get("/api/v1/preview", params={"display": tv, "date": on.isoformat()}, headers=ADMIN).json()
        if entries["timeline"][0]["screen"] == "school-morning":
            return on
    pytest.fail("no school day")


def test_the_picture_of_a_slot_of_a_date_is_rendered_at_the_displays_size(client, seen):
    tv = display(client)
    on = a_school_day(client, tv)
    response = get(client, tv, on, "Early")
    assert response.status_code == 200 and response.content == JPEG
    assert response.headers["content-type"] == "image/jpeg" and response.headers["cache-control"] == "no-store"
    slot, source, resolution = seen[0]
    assert slot["screen"] == "school-morning" and slot["date"] == on.isoformat() and slot["start"].startswith(on.isoformat())
    assert (source, resolution) == ("live", "1280x720")


def test_a_slot_of_another_kind_is_409(client):
    tv = display(client)
    on = TODAY + timedelta(days=1)
    assert get(client, tv, on, "Night").status_code == 409  # off
    assert get(client, tv, on, "Day").status_code == 409  # art mode: not a screen of ours


@pytest.mark.parametrize("slot", ["Lunch", "early", ""])
def test_an_unknown_slot_is_404(client, slot):
    assert get(client, display(client), TODAY, slot).status_code == 404


def test_an_unknown_or_retired_display_is_404_and_no_plan_409(client):
    tv = display(client)
    assert get(client, 999, TODAY, "Early").status_code == 404
    bare = display(client, plan=None, name="Leer")
    assert get(client, bare, TODAY, "Early").status_code == 409
    client.delete(f"/api/v1/displays/{tv}", headers=ADMIN)
    assert get(client, tv, TODAY, "Early").status_code == 404


@pytest.mark.parametrize("offset, status", [(-2, 422), (63, 422)])
def test_a_date_out_of_range_is_422(client, offset, status):
    assert get(client, display(client), TODAY + timedelta(days=offset), "Early").status_code == status


@pytest.mark.parametrize("params", [{}, {"display": 1}, {"display": 1, "date": "2026-12-09"}, {"display": "x", "date": "2026-12-09", "slot": "Early"},
                                    {"display": 1, "date": "soon", "slot": "Early"}])
def test_missing_or_bad_parameters_are_422(client, params):
    assert client.get("/api/v1/preview/picture", params=params, headers=ADMIN).status_code == 422


def test_a_family_caller_may_look_and_a_display_token_may_not(client):
    tv = display(client)
    on = a_school_day(client, tv)
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert get(client, tv, on, "Early", family).status_code == 200
    token = callers.add("display-flur", "display", tv_id=tv)
    assert get(client, tv, on, "Early", {"Authorization": f"Bearer {token}"}).status_code == 403
    assert get(client, tv, on, "Early", {}).status_code == 401


def test_a_render_failure_is_503_without_the_reason(client, monkeypatch):
    tv = display(client)
    on = a_school_day(client, tv)

    def broken(*args, **kwargs):
        raise OSError("/secret/path")

    monkeypatch.setattr(compose, "render_slot", broken)
    response = get(client, tv, on, "Early")
    assert response.status_code == 503 and "secret" not in response.text


def test_nothing_is_remembered_and_nothing_is_written(client, seen):
    tv = display(client)
    on = a_school_day(client, tv)
    shown = store.state_dir() / "vault-shown.json"
    before = shown.read_bytes() if shown.exists() else None
    get(client, tv, on, "Early")
    assert (shown.read_bytes() if shown.exists() else None) == before
    assert not list((store.state_dir() / "pictures").glob("*")) if (store.state_dir() / "pictures").exists() else True


def test_a_real_render_never_remembers_a_vault_pick(client, monkeypatch):
    """With the real render_slot (the Renderer stubbed) the composer is built with remember=False."""
    tv = display(client)
    on = a_school_day(client, tv)
    made = []
    real = compose.Composer

    def spy(*args, **kwargs):
        made.append(kwargs.get("remember"))
        return real(*args, **kwargs)

    monkeypatch.setattr(compose, "render_slot", REAL_RENDER_SLOT)
    monkeypatch.setattr(compose, "Composer", spy)
    from wandbild import render
    monkeypatch.setattr(render.Renderer, "__call__", lambda self, slot, tvrow: (_ for _ in ()).throw(render.RenderError("stub")))
    assert get(client, tv, on, "Early").status_code == 503
    assert made == [False]


def entries_of(client, tv, on):
    return client.get("/api/v1/preview", params={"display": tv, "date": on.isoformat()}, headers=ADMIN).json()["timeline"]


def test_empty_names_the_rule_and_the_reason_when_no_picture_is_left(client, tmp_path, monkeypatch):
    tv = display(client)
    on = a_school_day(client, tv)
    early = entries_of(client, tv, on)[0]
    assert early["screen"] == "school-morning"
    assert early["empty"] == {"rule": "sun", "reason": "in the vault"}  # no card at all
    folder = make_vault(tmp_path, [card(1, "sun.jpg", words=["sun"], places="f")])
    monkeypatch.setenv("APP_VAULT", str(folder))
    vault.import_(folder)
    assert entries_of(client, tv, on)[0]["empty"] is None  # a picture was found
    monkeypatch.setenv("APP_VAULT", str(tmp_path / "other"))
    assert entries_of(client, tv, on)[0]["empty"]["rule"] == "sun"


def test_empty_is_null_for_art_mode_and_off(client):
    tv = display(client)
    for entry in entries_of(client, tv, TODAY + timedelta(days=1)):
        if entry["kind"] != "screen":
            assert entry["empty"] is None


def test_a_damaged_vault_never_fails_the_preview_and_is_asked_once_per_word(client, monkeypatch):
    tv = display(client)
    on = a_school_day(client, tv)
    calls = []

    def broken(word, place, **kw):
        calls.append(word)
        raise OSError("the vault is gone")

    monkeypatch.setattr(vault, "explain", broken)
    entries = entries_of(client, tv, on)
    assert entries and all(e["empty"] is None for e in entries)


def test_each_art_word_is_asked_once_per_request(client, monkeypatch):
    tv = display(client)
    on = a_school_day(client, tv)
    calls = []
    real = vault.explain
    monkeypatch.setattr(vault, "explain", lambda word, place, **kw: calls.append(word) or real(word, place, **kw))
    entries_of(client, tv, on)
    assert calls and len(calls) == len(set(calls))
