"""Retire and restore a display (#9 slice 2): out of every reader, pictures and log stay, tokens stop, seed and restore
bring it back."""
import sqlite3
from contextlib import closing
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, engine, notice, playlist, store
from wandbild.app import app
from wandbild.displays import web

ADMIN = {"Authorization": "Bearer test-token"}
WHEN = datetime(2026, 12, 9, 6, 10, tzinfo=playlist.TZ)


@pytest.fixture
def client():
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample(), "other": playlist.load_sample()}})
    with TestClient(app) as test:
        yield test


def make(client, name, **extra):
    body = {"name": name, "adapter": "web", "resolution": "1920x1080", "plan": "main", **extra}
    return client.post("/api/v1/displays", json=body, headers=ADMIN).json()


def count(table, tv_id):
    with closing(store.connect()) as connection:
        return connection.execute(f"SELECT COUNT(*) FROM {table} WHERE tv_id=?", (tv_id,)).fetchone()[0]


def test_a_retired_display_is_absent_from_every_reader_and_keeps_its_pictures_and_log(client):
    first, second = make(client, "Flur"), make(client, "Kueche")
    store.record_picture(first["id"], "web-a", "x", "Early", "2026-12-09T06:00:00+01:00", "sha", "f", "2026-12-09T06:00:00+01:00")
    store.log(None, tv_id=first["id"], slot="Early", slot_start="2026-12-09T06:00:00+01:00", day_type="s",
              at="2026-12-09T06:00:00+01:00", action="select", result="ok", tv_content_id="web-a")
    retired = client.delete(f"/api/v1/displays/{first['id']}", headers=ADMIN)
    assert retired.status_code == 200 and retired.json()["retired_at"]
    assert [tv["id"] for tv in store.tvs()] == [second["id"]]
    assert [tv["id"] for tv in store.tv_names()] == [second["id"]]
    assert [item["id"] for item in client.get("/api/v1/displays", headers=ADMIN).json()["displays"]] == [second["id"]]
    assert count("pictures", first["id"]) == 1 and count("log", first["id"]) == 1


def test_the_preview_ignores_a_retired_display_even_with_the_lowest_id(client):
    first = make(client, "Flur", plan="other")
    make(client, "Kueche", plan="main")
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE playlists SET body=json_set(body, '$.marker', 'other') WHERE name='other'")
        connection.execute("UPDATE playlists SET body=json_set(body, '$.marker', 'main') WHERE name='main'")
    assert store.preview_playlist()["marker"] == "other"
    client.delete(f"/api/v1/displays/{first['id']}", headers=ADMIN)
    assert store.preview_playlist()["marker"] == "main"


def test_the_engine_drives_no_retired_display(client):
    first = make(client, "Flur")
    seen = []
    machine = engine.Engine(lambda row: seen.append(row["name"]) or web.Adapter(row), lambda slot, row: None,
                            clock=lambda: WHEN, lookup=lambda now=None, weekdays=None: None)
    client.delete(f"/api/v1/displays/{first['id']}", headers=ADMIN)
    machine.tick(WHEN)
    assert seen == []


def test_the_notice_leaves_a_retired_display_out(client):
    first = make(client, "Flur")
    assert "tv:1" not in notice.problems(WHEN, 60)
    client.delete(f"/api/v1/displays/{first['id']}", headers=ADMIN)
    assert not any(key.startswith("tv:") for key in notice.problems(WHEN, 60))


def test_the_callers_of_a_retired_display_get_401(client):
    created = make(client, "Flur")
    assert callers.authenticate(created["token"]) is not None
    client.delete(f"/api/v1/displays/{created['id']}", headers=ADMIN)
    assert callers.authenticate(created["token"]) is None
    assert client.get(f"/api/v1/displays/{created['id']}/picture?token={created['token']}").status_code == 401


def test_retire_twice_changes_nothing_and_an_unknown_id_is_404(client):
    created = make(client, "Flur")
    once = client.delete(f"/api/v1/displays/{created['id']}", headers=ADMIN).json()
    assert client.delete(f"/api/v1/displays/{created['id']}", headers=ADMIN).json()["retired_at"] == once["retired_at"]
    assert client.delete("/api/v1/displays/99", headers=ADMIN).status_code == 404


def test_a_new_display_with_a_retired_name_is_409_and_offers_restore(client):
    created = make(client, "Flur")
    client.delete(f"/api/v1/displays/{created['id']}", headers=ADMIN)
    answer = client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080"}, headers=ADMIN)
    assert answer.status_code == 409 and f"/api/v1/displays/{created['id']}/restore" in answer.json()["detail"]


def test_restore_brings_it_back_with_a_new_token_and_its_pictures(client):
    created = make(client, "Flur")
    store.record_picture(created["id"], "web-a", "x", "Early", "2026-12-09T06:00:00+01:00", "sha", "f", "2026-12-09T06:00:00+01:00")
    client.delete(f"/api/v1/displays/{created['id']}", headers=ADMIN)
    restored = client.post(f"/api/v1/displays/{created['id']}/restore", headers=ADMIN)
    body = restored.json()
    assert restored.status_code == 200 and body["retired_at"] is None and body["token"] != created["token"]
    assert restored.headers["cache-control"] == "no-store"
    assert callers.authenticate(created["token"]) is None and callers.authenticate(body["token"]).tv_id == created["id"]
    assert [tv["id"] for tv in store.tvs()] == [created["id"]] and count("pictures", created["id"]) == 1
    assert client.post(f"/api/v1/displays/{created['id']}/restore", headers=ADMIN).status_code == 409


def test_seed_with_a_retired_name_restores_it(client):
    created = make(client, "Flur")
    client.delete(f"/api/v1/displays/{created['id']}", headers=ADMIN)
    store.seed({"tvs": [{"name": "Flur", "address": "web:Flur", "model": "Web screen", "adapter": "web",
                         "resolution": "1920x1080", "playlist": "main"}]})
    assert [tv["id"] for tv in store.tvs()] == [created["id"]]


def test_a_retired_display_cannot_be_edited_or_given_a_token(client):
    created = make(client, "Flur")
    client.delete(f"/api/v1/displays/{created['id']}", headers=ADMIN)
    assert client.put(f"/api/v1/displays/{created['id']}", json={"name": "x"}, headers=ADMIN).status_code == 409
    assert client.post(f"/api/v1/displays/{created['id']}/token", headers=ADMIN).status_code == 409
    assert client.get(f"/api/v1/displays/{created['id']}", headers=ADMIN).json()["retired_at"]


def test_only_an_admin_may_retire_or_restore(client):
    created = make(client, "Flur")
    family = callers.add("mama", "family")
    for headers in ({"Authorization": f"Bearer {family}"}, {"Authorization": f"Bearer {created['token']}"}):
        assert client.delete(f"/api/v1/displays/{created['id']}", headers=headers).status_code == 403
        assert client.post(f"/api/v1/displays/{created['id']}/restore", headers=headers).status_code == 403
    assert client.delete(f"/api/v1/displays/{created['id']}").status_code == 401
