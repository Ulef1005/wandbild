"""Now, log and Try now of a display (#9 slice 3)."""
import threading
from contextlib import closing
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, engine, playlist, store
from wandbild.app import app
from wandbild.displays import web

ADMIN = {"Authorization": "Bearer test-token"}
WHEN = datetime(2026, 12, 9, 6, 10, tzinfo=playlist.TZ)


class FakeEngine:
    def __init__(self):
        self.woken = []

    def wake(self, tv_id):
        self.woken.append(tv_id)


@pytest.fixture
def client():
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()}})
    with TestClient(app) as test:
        app.state.engine = None
        yield test
    app.state.engine = None


def make(client, name="Flur"):
    return client.post("/api/v1/displays", json={"name": name, "adapter": "web", "resolution": "1920x1080",
                                                 "plan": "main"}, headers=ADMIN).json()


def row(tv_id, minute, result="ok", **extra):
    fields = {"tv_id": tv_id, "slot": "Early", "slot_start": WHEN.replace(minute=0), "day_type": "school",
              "at": WHEN.replace(minute=minute), "action": "check", "result": result, "screen_expected": "web-a",
              "tv_content_id": "web-a", "tv_state": "art"} | extra
    store.log(**fields)


def test_now_gives_the_status_and_the_newest_rows_slot_day_type_screen_and_reason(client):
    created = make(client)
    row(created["id"], 5)
    row(created["id"], 10, "failed", tv_content_id=None, reason="the picture did not arrive")
    answer = client.get(f"/api/v1/displays/{created['id']}/now", headers=ADMIN)
    body = answer.json()
    assert answer.status_code == 200
    assert (body["slot"], body["day_type"], body["screen_expected"]) == ("Early", "school", "web-a")
    assert body["reason"] == "the picture did not arrive" and body["name"] == "Flur" and "shown" in body


def test_now_of_a_display_without_a_log_gives_nulls_not_an_error(client):
    created = make(client)
    body = client.get(f"/api/v1/displays/{created['id']}/now", headers=ADMIN).json()
    assert body["shown"] == "never" and body["slot"] is None and body["day_type"] is None and body["reason"] is None


def test_log_is_newest_first_pages_back_and_bounds_its_limit(client):
    created = make(client)
    for minute in range(10, 20):
        row(created["id"], minute)
    first = client.get(f"/api/v1/displays/{created['id']}/log?limit=4", headers=ADMIN).json()
    assert [r["at"][14:16] for r in first["rows"]] == ["19", "18", "17", "16"] and first["next"] == first["rows"][-1]["id"]
    second = client.get(f"/api/v1/displays/{created['id']}/log?limit=4&before={first['next']}", headers=ADMIN).json()
    assert [r["at"][14:16] for r in second["rows"]] == ["15", "14", "13", "12"]
    last = client.get(f"/api/v1/displays/{created['id']}/log?limit=50&before={second['next']}", headers=ADMIN).json()
    assert len(last["rows"]) == 2 and last["next"] is None
    for bad in (0, 501):
        assert client.get(f"/api/v1/displays/{created['id']}/log?limit={bad}", headers=ADMIN).status_code == 422


def test_log_holds_only_this_displays_rows_and_every_field(client):
    one, two = make(client, "Flur"), make(client, "Kueche")
    row(one["id"], 5)
    row(two["id"], 6)
    rows = client.get(f"/api/v1/displays/{one['id']}/log", headers=ADMIN).json()["rows"]
    assert len(rows) == 1 and rows[0]["tv_id"] == one["id"]
    assert {"id", "at", "slot", "day_type", "action", "result", "reason", "screen_expected", "tv_state"} <= set(rows[0])


def test_unknown_and_retired_displays_have_no_now_log_or_check(client):
    created = make(client)
    client.delete(f"/api/v1/displays/{created['id']}", headers=ADMIN)
    for verb, path in (("get", "now"), ("get", "log"), ("post", "check")):
        for tv_id in (created["id"], 99):
            assert getattr(client, verb)(f"/api/v1/displays/{tv_id}/{path}", headers=ADMIN).status_code == 404


def test_try_now_wakes_the_engine_for_that_display_and_answers_202(client):
    created = make(client)
    app.state.engine = fake = FakeEngine()
    answer = client.post(f"/api/v1/displays/{created['id']}/check", headers=ADMIN)
    assert answer.status_code == 202 and answer.json() == {"queued": True} and fake.woken == [created["id"]]


def test_try_now_with_the_engine_off_is_503(client):
    created = make(client)
    assert client.post(f"/api/v1/displays/{created['id']}/check", headers=ADMIN).status_code == 503


def test_family_may_try_now_and_read_but_nothing_else_and_a_display_token_nothing(client):
    created = make(client)
    app.state.engine = FakeEngine()
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    display = {"Authorization": f"Bearer {created['token']}"}
    assert client.post(f"/api/v1/displays/{created['id']}/check", headers=family).status_code == 202
    assert client.get(f"/api/v1/displays/{created['id']}/now", headers=family).status_code == 200
    assert client.post("/api/v1/displays", json={"name": "x", "adapter": "web", "resolution": "1920x1080"},
                       headers=family).status_code == 403
    assert client.put(f"/api/v1/displays/{created['id']}", json={"name": "x"}, headers=family).status_code == 403
    assert client.delete(f"/api/v1/displays/{created['id']}", headers=family).status_code == 403
    assert client.post(f"/api/v1/displays/{created['id']}/token", headers=family).status_code == 403
    for path, verb in (("check", "post"), ("now", "get"), ("log", "get")):
        assert getattr(client, verb)(f"/api/v1/displays/{created['id']}/{path}", headers=display).status_code == 403
        assert getattr(client, verb)(f"/api/v1/displays/{created['id']}/{path}").status_code == 401


def test_the_engine_wake_runs_one_pass_for_that_display_only_and_forgets_its_give_up(client):
    one, two = make(client, "Flur"), make(client, "Kueche")
    passes = []
    machine = engine.Engine(lambda tv: web.Adapter(tv), lambda slot, tv: None, clock=lambda: WHEN,
                            lookup=lambda now=None, weekdays=None: None)
    machine._attempt = lambda tv, now: passes.append(tv["id"]) or (None, {})
    machine._gave_up[one["id"]] = "slot"
    machine._failing[one["id"]] = {"start": "x", "first": WHEN, "tries": 3, "next_at": None}
    machine.tick(WHEN, only={one["id"]})
    assert passes == [one["id"]] and one["id"] not in machine._gave_up and one["id"] not in machine._failing
    machine.tick(WHEN)
    assert passes[1:] == [one["id"], two["id"]]


def test_wake_ends_the_loops_wait_and_stop_does_too():
    store.migrate()
    machine = engine.Engine(lambda tv: None, lambda slot, tv: None)
    machine.interval = 3600.0
    seen = []
    ticked = threading.Event()
    machine.tick = lambda now, only=None: (seen.append(only), ticked.set())
    machine.start()
    assert ticked.wait(5)
    ticked.clear()
    machine.wake(7)
    assert ticked.wait(5) and seen[-1] == {7}
    machine.stop()
    assert not machine._thread.is_alive()


def test_try_now_after_a_give_up_starts_a_new_run_instead_of_staying_silent(client):
    created = make(client)
    store.log(tv_id=created["id"], slot="Early", slot_start=WHEN.replace(minute=0), day_type="school", at=WHEN,
              action="give-up", result="failed", reason="no right screen")
    machine = engine.Engine(lambda tv: web.Adapter(tv), lambda slot, tv: None, clock=lambda: WHEN,
                            lookup=lambda now=None, weekdays=None: None)
    machine._attempt = lambda tv, now: (
        "failed", {"slot": "Early", "slot_start": WHEN.replace(minute=0).isoformat(), "tv_id": tv["id"],
                   "day_type": "school"})
    machine.tick(WHEN, only={created["id"]})
    assert created["id"] in machine._failing


def test_log_before_out_of_range_is_422_not_500(client):
    created = make(client)
    for value in (2 ** 63, -1):
        assert client.get(f"/api/v1/displays/{created['id']}/log?before={value}", headers=ADMIN).status_code == 422


def test_now_leaves_out_the_notices_result(client):
    created = make(client)
    row(created["id"], 5)
    assert "result" not in client.get(f"/api/v1/displays/{created['id']}/now", headers=ADMIN).json()
