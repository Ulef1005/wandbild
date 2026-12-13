"""The setup steps (#10 slice 1): each step on a fresh database, a seeded one and a pull-only install."""
import json
from datetime import datetime
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, config_store, connections, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
NOW = datetime(2026, 12, 13, 10, 0).astimezone().isoformat()


@pytest.fixture
def client(monkeypatch):
    for name in ("HA_URL", "HA_LONG_LIVED_TOKEN", "AI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    store.migrate()
    with TestClient(app) as test:
        yield test


def steps(client, headers=ADMIN):
    body = client.get("/api/v1/setup", headers=headers).json()
    return {step["id"]: step for step in body["steps"]}, body


def test_a_fresh_database_has_every_step_open_except_what_needs_nothing(client):
    found, body = steps(client)
    assert list(found) == ["plugins", "home-assistant", "ai", "display", "people", "pictures", "day-types"]
    assert found["display"] == {"id": "display", "title": "A display is ready", "done": False, "detail": "no display"}
    for key in ("home-assistant", "ai", "people", "pictures", "day-types"):
        assert found[key]["done"] is False, key
    assert body["total"] == 7 and body["done"] == sum(step["done"] for step in found.values())


def test_people_cards_and_tests_close_their_steps(client):
    client.post("/api/v1/people", json={"name": "Mama", "kind": "adult"}, headers=ADMIN)
    store.save_vault_cards([("1", {}, "aa", NOW, None), ("2", {}, "bb", NOW, NOW)])
    config_store.put_setting("HA_TEST_RESULT", json.dumps({"ok": True, "version": "1", "error": None, "at": NOW}))
    config_store.put_setting("AI_TEST_RESULT", json.dumps({"ok": False, "error": "NotAllowed", "at": NOW}))
    found, _ = steps(client)
    assert found["people"]["done"] and found["pictures"]["done"] and found["home-assistant"]["done"]
    assert found["ai"] == {"id": "ai", "title": "The AI provider answers", "done": False,
                           "detail": "the last test failed: NotAllowed"}


def test_a_retired_card_alone_does_not_count(client):
    store.save_vault_cards([("2", {}, "bb", NOW, NOW)])
    assert steps(client)[0]["pictures"]["done"] is False


def test_a_pull_only_install_is_ready_once_the_display_token_was_used(client):
    store.seed({"playlists": {"main": playlist.load_sample()}})
    made = client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080",
                                                 "plan": "main"}, headers=ADMIN).json()
    found, _ = steps(client)
    assert found["display"]["done"] is False and found["display"]["detail"] == "no display is paired or in use yet"
    client.get(f"/api/v1/displays/{made['id']}/picture", headers={"Authorization": f"Bearer {made['token']}"})  # any answer: the token was used
    assert steps(client)[0]["display"]["done"] is True


def test_a_display_without_a_plan_leaves_the_day_types_step_open(client, monkeypatch):
    store.seed({"playlists": {"main": playlist.load_sample()}})
    client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080", "plan": "main"},
                headers=ADMIN)
    runner = app.state.plugins
    monkeypatch.setattr(type(runner), "status_of", lambda self, plugin, now, row=False: {
        "configured": True, "fetched_at": NOW, "old": False, "failing": []})
    assert steps(client)[0]["day-types"]["done"] is True
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE playlists SET body='{}'")
    found, _ = steps(client)
    assert found["day-types"]["done"] is False and found["day-types"]["detail"] == "no display has a plan the app accepts"


def test_old_or_failing_calendars_leave_day_types_open(client, monkeypatch):
    store.seed({"playlists": {"main": playlist.load_sample()}})
    client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080", "plan": "main"},
                headers=ADMIN)
    runner = app.state.plugins
    for entry in ({"configured": True, "fetched_at": NOW, "old": True, "failing": []},
                  {"configured": True, "fetched_at": NOW, "old": False, "failing": [{"name": "x", "old": True}]},
                  {"configured": True, "fetched_at": None, "old": True, "failing": []}):
        monkeypatch.setattr(type(runner), "status_of", lambda self, plugin, now, row=False, entry=entry: entry)
        assert steps(client)[0]["day-types"]["detail"] == "no calendar was read lately"


def test_family_reads_and_a_display_token_or_none_is_refused(client):
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert client.get("/api/v1/setup", headers=family).status_code == 200
    assert client.get("/api/v1/setup").status_code == 401
    store.seed({"playlists": {"main": playlist.load_sample()}})
    made = client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080",
                                                 "plan": "main"}, headers=ADMIN).json()
    assert client.get("/api/v1/setup", headers={"Authorization": f"Bearer {made['token']}"}).status_code == 403


def test_no_value_reaches_the_answer(client):
    config_store.put_secret("HA_LONG_LIVED_TOKEN", "sentinel-value-x1")
    config_store.put_setting("HA_URL", "http://127.0.0.1:1")
    assert "sentinel-value-x1" not in client.get("/api/v1/setup", headers=ADMIN).text


def test_a_paired_push_display_is_ready(client, monkeypatch):
    store.seed({"playlists": {"main": playlist.load_sample()}})
    with closing(store.connect()) as connection, connection:
        connection.execute("INSERT INTO tvs(name, address, adapter, model, resolution, playlist_id) "
                           "SELECT 'Wohnzimmer', '192.0.2.9', 'frame_2022', 'LS03B', '3840x2160', id FROM playlists LIMIT 1")

    class Paired:
        def __init__(self, tv):
            self.tv = tv

        def paired(self):
            return self.tv["name"] == "Wohnzimmer" and Paired.answer
    Paired.answer = False
    monkeypatch.setattr("wandbild.setupstatus.displays.factory", Paired)
    assert steps(client)[0]["display"]["done"] is False
    Paired.answer = True
    assert steps(client)[0]["display"]["done"] is True


def test_the_real_calendar_status_call_works_and_reads_not_fresh_on_a_new_install(client):
    store.seed({"playlists": {"main": playlist.load_sample()}})
    client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080", "plan": "main"},
                headers=ADMIN)
    assert steps(client)[0]["day-types"]["detail"] == "no calendar was read lately"


def test_a_failing_part_counts_only_once_it_is_old(client, monkeypatch):
    store.seed({"playlists": {"main": playlist.load_sample()}})
    client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080", "plan": "main"},
                headers=ADMIN)
    runner = app.state.plugins
    for old, done in ((False, True), (True, False)):
        entry = {"configured": True, "fetched_at": NOW, "old": False, "failing": [{"name": "x", "old": old}]}
        monkeypatch.setattr(type(runner), "status_of", lambda self, plugin, now, row=False, entry=entry: entry)
        assert steps(client)[0]["day-types"]["done"] is done


def test_damaged_rows_and_odd_results_answer_503_or_open_not_500(client, monkeypatch):
    store.seed({"playlists": {"main": playlist.load_sample()}})
    client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080", "plan": "main"},
                headers=ADMIN)
    config_store.put_setting("HA_TEST_RESULT", "[1]")
    config_store.put_setting("AI_TEST_RESULT", json.dumps({"ok": False, "error": "x" * 200 + "\n secret"}))
    found, _ = steps(client)
    assert found["home-assistant"]["detail"] == "not tested yet" and found["ai"]["detail"] == "the last test failed: unknown"
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE playlists SET body='{'")
    assert client.get("/api/v1/setup", headers=ADMIN).status_code == 503


def test_open_people_and_pictures_say_what_is_missing(client):
    found, _ = steps(client)
    assert found["people"]["detail"] == "no person yet" and found["pictures"]["detail"] == "no picture card yet"
