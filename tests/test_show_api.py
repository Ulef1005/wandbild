"""POST and DELETE /api/v1/displays/{id}/show: Show now (#84 slice 2)."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, config_store, engine, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
WHEN = datetime(2026, 12, 9, 6, 10, tzinfo=playlist.TZ)     # Wednesday, the school-morning screen until 07:30
NIGHT = datetime(2026, 12, 9, 22, 30, tzinfo=playlist.TZ)    # an off slot
INLINE = {"template": "art", "word": "sea"}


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


def display(client, plan="main"):
    return client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080",
                                                 "plan": plan}, headers=ADMIN).json()["id"]


def show(client, tv, body, headers=ADMIN):
    return client.post(f"/api/v1/displays/{tv}/show", json=body, headers=headers)


def stored(tv=1):
    return next(row for row in store.tvs() if row["id"] == tv)


def test_a_plan_screen_is_held_until_the_slot_ends_and_the_engine_is_woken(client):
    made = machine()
    tv = display(client)
    response = show(client, tv, {"screen": "tomorrow"})
    assert response.status_code == 202 and response.json()["queued"] is True
    until = datetime.fromisoformat(response.json()["hold_until"])
    assert until == datetime.fromisoformat(playlist.showing(playlist.load_sample(), WHEN)["end"])
    assert stored(tv)["hold"] == '{"screen": "tomorrow"}' and datetime.fromisoformat(stored(tv)["hold_until"]) == until
    assert made._asked == {tv}


@pytest.mark.parametrize("hold, minutes", [(1, 1), (90, 90), (1440, 1440)])
def test_hold_minutes(client, hold, minutes):
    machine()
    tv = display(client)
    response = show(client, tv, {"screen": "tomorrow", "hold": hold})
    assert datetime.fromisoformat(response.json()["hold_until"]) == WHEN + timedelta(minutes=minutes)


@pytest.mark.parametrize("hold", [0, 1441, -5, "later", True, 1.5])
def test_a_hold_out_of_range_is_422(client, hold):
    machine()
    tv = display(client)
    assert show(client, tv, {"screen": "tomorrow", "hold": hold}).status_code == 422
    assert stored(tv)["hold"] is None


def test_tonight_ends_at_the_quiet_window_or_the_next_off_slot_whichever_is_first(client):
    machine()
    tv = display(client)
    off = datetime.fromisoformat(show(client, tv, {"screen": "tomorrow", "hold": "tonight"}).json()["hold_until"])
    assert off.hour == 22 and off.date() == WHEN.date()  # the plan's off slot; nothing earlier
    config_store.put_setting("APP_QUIET_HOURS", "20:00-06:00")
    window = datetime.fromisoformat(show(client, tv, {"screen": "tomorrow", "hold": "tonight"}).json()["hold_until"])
    assert (window.hour, window.minute) == (20, 0)
    config_store.put_setting("APP_QUIET_HOURS", "23:30-06:00")  # after the off slot: the off slot is first
    again = datetime.fromisoformat(show(client, tv, {"screen": "tomorrow", "hold": "tonight"}).json()["hold_until"])
    assert again == off


def test_an_inline_screen_is_checked_as_a_plan_screen_is(client):
    machine()
    tv = display(client)
    assert show(client, tv, {"inline": INLINE}).status_code == 202
    assert stored(tv)["hold"] == '{"inline": {"blocks": null, "template": "art", "word": "sea"}}'
    for bad in ({"template": "nope", "word": "sea"}, {"template": "art", "word": "Not A Word"}, {"template": "art"},
                {"word": "sea"}, {"template": "art", "word": "sea", "x": 1}, "art"):
        assert show(client, tv, {"inline": bad}).status_code == 422, bad


@pytest.mark.parametrize("body", [{}, {"screen": "tomorrow", "inline": INLINE}, {"screen": "nope"}, {"screen": "art-mode"},
                                  {"screen": "off"}, {"screen": "tomorrow", "x": 1}, {"screen": 5}])
def test_a_body_that_names_no_one_screen_of_the_plan_is_422(client, body):
    machine()
    tv = display(client)
    assert show(client, tv, body).status_code == 422 and stored(tv)["hold"] is None


def test_an_off_slot_a_missing_plan_a_missing_display_and_an_engine_that_is_off(client):
    tv = display(client)
    assert show(client, tv, {"screen": "tomorrow"}).status_code == 503  # the engine is off
    machine(NIGHT)
    assert show(client, tv, {"screen": "tomorrow"}).status_code == 409
    machine()
    bare = client.post("/api/v1/displays", json={"name": "Kueche", "adapter": "web", "resolution": "1920x1080"},
                       headers=ADMIN).json()["id"]
    assert show(client, bare, {"screen": "tomorrow"}).status_code == 409
    assert show(client, 999, {"screen": "tomorrow"}).status_code == 404


def test_a_new_hold_replaces_the_old_and_delete_clears_it_and_wakes_the_engine(client):
    made = machine()
    tv = display(client)
    show(client, tv, {"screen": "tomorrow"})
    show(client, tv, {"screen": "school-morning", "hold": 30})
    assert stored(tv)["hold"] == '{"screen": "school-morning"}'
    made._asked.clear()
    response = client.delete(f"/api/v1/displays/{tv}/show", headers=ADMIN)
    assert response.status_code == 202 and stored(tv)["hold"] is None and stored(tv)["hold_until"] is None
    assert made._asked == {tv}
    assert client.delete(f"/api/v1/displays/{tv}/show", headers=ADMIN).status_code == 202  # nothing held: still 202
    app.state.engine = None
    assert client.delete(f"/api/v1/displays/{tv}/show", headers=ADMIN).status_code == 503
    assert client.delete("/api/v1/displays/999/show", headers=ADMIN).status_code == 404


def test_family_and_display_callers_are_refused(client):
    machine()
    tv = display(client)
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert show(client, tv, {"screen": "tomorrow"}, family).status_code == 403
    assert client.delete(f"/api/v1/displays/{tv}/show", headers=family).status_code == 403
    assert show(client, tv, {"screen": "tomorrow"}, {}).status_code == 401
    assert client.delete(f"/api/v1/displays/{tv}/show").status_code == 401
    assert stored(tv)["hold"] is None


def test_tonight_inside_a_running_window_ends_with_that_window(client):
    config_store.put_setting("APP_QUIET_HOURS", "20:00-21:50")
    early = datetime(2026, 12, 9, 20, 30, tzinfo=playlist.TZ)
    machine(early)
    tv = display(client)
    until = datetime.fromisoformat(show(client, tv, {"screen": "tomorrow", "hold": "tonight"}).json()["hold_until"])
    assert until == datetime(2026, 12, 9, 21, 50, tzinfo=playlist.TZ)  # the window's end, before the off slot at 22:00


def test_minutes_are_real_minutes_over_a_clock_change():
    at = datetime(2026, 3, 28, 21, 30, tzinfo=playlist.TZ)  # the clocks go forward at 02:00 the same night
    end = playlist.hold_end(playlist.load_sample(), at, 600)
    assert (end.hour, end.minute) == (8, 30)  # 10 real hours; wall-clock arithmetic would say 07:30


def test_a_display_retired_meanwhile_gets_no_hold(client):
    tv = display(client)
    client.delete(f"/api/v1/displays/{tv}", headers=ADMIN)
    assert store.set_hold(tv, {"screen": "tomorrow"}, WHEN + timedelta(hours=1)) is False
    machine()
    assert show(client, tv, {"screen": "tomorrow"}).status_code == 404
