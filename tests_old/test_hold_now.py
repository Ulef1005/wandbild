"""GET /api/v1/displays/{id}/now: the hold and the hold options (#84 slice 5, #310)."""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, engine, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
WHEN = datetime(2026, 12, 9, 6, 10, tzinfo=playlist.TZ)     # Wednesday, the school-morning screen until 07:30
NIGHT = datetime(2026, 12, 9, 22, 30, tzinfo=playlist.TZ)    # an off slot


@pytest.fixture
def client():
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()}})
    with TestClient(app) as test:
        app.state.engine = None
        yield test
    app.state.engine = None


def machine(now=WHEN):
    app.state.engine = made = engine.Engine(lambda tv: None, lambda slot, tv: None, clock=lambda: now,
                                            lookup=lambda at=None: None)
    return made


def display(client, plan="main", name="Flur"):
    body = {"name": name, "adapter": "web", "resolution": "1920x1080", **({"plan": plan} if plan else {})}
    return client.post("/api/v1/displays", json=body, headers=ADMIN).json()["id"]


def now(client, tv, headers=ADMIN):
    return client.get(f"/api/v1/displays/{tv}/now", headers=headers)


def set_hold(tv, hold, until):
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET hold=?, hold_until=? WHERE id=?", (json.dumps(hold) if hold else None, until, tv))


def test_no_hold_answers_null_and_the_options_are_there(client):
    machine()
    answer = now(client, display(client)).json()
    assert answer["hold"] is None
    end = playlist.showing(playlist.load_sample(), WHEN, None)["end"]
    assert datetime.fromisoformat(answer["hold_options"]["slot_end"]) == datetime.fromisoformat(end)


def test_a_screen_hold_and_a_picture_hold_give_until_and_kind(client):
    machine()
    tv = display(client)
    until = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    set_hold(tv, {"screen": "tomorrow"}, until)
    held = now(client, tv).json()["hold"]
    assert held["kind"] == "screen" and datetime.fromisoformat(held["until"]) == datetime.fromisoformat(until)
    set_hold(tv, {"upload": "a" * 64}, until)
    assert now(client, tv).json()["hold"]["kind"] == "picture"
    set_hold(tv, {"inline": {"template": "art", "word": "sea"}}, until)
    assert now(client, tv).json()["hold"]["kind"] == "screen"


def _card(card_id, title):
    return {"id": card_id, "title": title, "words": ["rain"], "also": [], "family": "ok", "places": "w", "focus": [0.5, 0.5],
            "trim": [0, 0, 0, 0], "file": f"{card_id}.jpg", "private": False, "w": 8, "h": 6}


def test_a_held_vault_picture_names_its_card_and_an_upload_does_not(client):
    """#361: hold.kind stays `picture` (old clients stay right); hold.card says it is a vault card, with its title or null."""
    machine()
    tv = display(client)
    until = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    store.save_vault_cards([("titled", _card("titled", "Evening Snow at Kambara"), "a" * 64, "2026-12-14T00:00:00+01:00", None),
                            ("bare", _card("bare", "  "), "b" * 64, "2026-12-14T00:00:00+01:00", None)])
    set_hold(tv, {"card": "titled"}, until)
    held = now(client, tv).json()["hold"]
    assert held["kind"] == "picture" and held["card"] == {"title": "Evening Snow at Kambara"}
    set_hold(tv, {"card": "bare"}, until)
    assert now(client, tv).json()["hold"]["card"] == {"title": None}
    set_hold(tv, {"card": "gone"}, until)
    assert now(client, tv).json()["hold"]["card"] == {"title": None}
    set_hold(tv, {"upload": "a" * 64}, until)
    assert "card" not in now(client, tv).json()["hold"]
    set_hold(tv, {"screen": "tomorrow"}, until)
    assert "card" not in now(client, tv).json()["hold"]


def test_an_expired_hold_gives_null(client):
    machine()
    tv = display(client)
    set_hold(tv, {"screen": "tomorrow"}, (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat())
    assert now(client, tv).json()["hold"] is None


def test_the_options_equal_what_show_computes(client):
    made = machine()
    tv = display(client)
    options = now(client, tv).json()["hold_options"]
    ends = client.post(f"/api/v1/displays/{tv}/show", json={"screen": "tomorrow"}, headers=ADMIN).json()["hold_until"]
    tonight = client.post(f"/api/v1/displays/{tv}/show", json={"screen": "tomorrow", "hold": "tonight"}, headers=ADMIN).json()["hold_until"]
    assert datetime.fromisoformat(options["slot_end"]) == datetime.fromisoformat(ends)
    assert datetime.fromisoformat(options["tonight"]) == datetime.fromisoformat(tonight)
    assert made is app.state.engine


def test_a_quiet_window_decides_tonight(client):
    machine()
    tv = display(client)
    client.put(f"/api/v1/displays/{tv}", json={"quiet_hours": "20:00-05:00"}, headers=ADMIN)
    assert now(client, tv).json()["hold_options"]["tonight"].startswith("2026-12-09T20:00")


def test_an_off_slot_a_display_without_a_plan_and_a_retired_display(client):
    machine(NIGHT)
    tv = display(client)
    assert now(client, tv).json()["hold_options"] == {"slot_end": None, "tonight": None}
    bare = display(client, plan=None, name="Leer")
    answer = now(client, bare).json()
    assert answer["hold"] is None and answer["hold_options"] == {"slot_end": None, "tonight": None}
    client.delete(f"/api/v1/displays/{tv}", headers=ADMIN)
    assert now(client, tv).status_code == 404


def test_family_may_read_and_a_display_token_is_not_this_route(client):
    machine()
    tv = display(client)
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert now(client, tv, family).status_code == 200 and "hold_options" in now(client, tv, family).json()
    assert now(client, tv, {}).status_code == 401


def test_reading_writes_nothing(client):
    machine()
    tv = display(client)
    set_hold(tv, {"screen": "tomorrow"}, (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())
    before = store.tvs()
    for _ in range(2):
        now(client, tv)
    assert store.tvs() == before
