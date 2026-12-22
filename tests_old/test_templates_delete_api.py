"""DELETE /api/v1/templates/{id} (#13 slice 3)."""
import copy
import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, displaysetup, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
TWO = {"art": "1/2", "side": "left", "columns": 2}
BLOCKS_TWO = [[{"block": "tomorrow"}], [{"block": "bin"}]]


@pytest.fixture
def client():
    store.migrate()
    with TestClient(app) as test:
        yield test


def make(client, name="Mine"):
    return client.post("/api/v1/templates", json={"name": name, "body": TWO}, headers=ADMIN).json()["id"]


def plan_using(template_id):
    body = copy.deepcopy(playlist.load_sample())
    body["screens"]["mine-screen"] = {"kind": "screen", "title": "Mine", "sources": [], "picture": None,
                                      "template": template_id, "word": "sun", "blocks": BLOCKS_TWO}
    body["playlist"]["School day"]["Day"] = "mine-screen"
    return body


def stored(name):
    with closing(store.connect()) as db:
        return json.loads(db.execute("SELECT body FROM playlists WHERE name = ?", (name,)).fetchone()[0])


def test_a_template_nobody_uses_is_deleted_and_is_gone(client):
    template_id = make(client)
    deleted = client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN)
    assert deleted.status_code == 200 and deleted.headers["cache-control"] == "no-store"
    assert deleted.json() == {"id": template_id, "used_by": []}
    assert client.get(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 404
    assert template_id not in {item["id"] for item in client.get("/api/v1/templates", headers=ADMIN).json()["templates"]}
    assert client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 404


def test_a_screen_that_used_it_shows_the_whole_art_with_its_word(client):
    template_id = make(client)
    other = make(client, "Other")
    store.put_plan("Hall", plan_using(template_id))
    store.put_plan("Spare", plan_using(other))
    displaysetup.create("Flur", "web", "1920x1080", None, "Hall")
    deleted = client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN).json()
    assert deleted["used_by"] == [{"plan": "Hall", "screen": "mine-screen",
                                   "slots": [{"day_type": "School day", "slot": "Day"}], "displays": ["Flur"]}]
    screen = stored("Hall")["screens"]["mine-screen"]
    assert screen["template"] == "art" and screen["word"] == "sun" and "blocks" not in screen
    assert stored("Spare")["screens"]["mine-screen"]["template"] == other  # another template is left alone
    assert stored("Hall")["playlist"] == plan_using(template_id)["playlist"]


def test_a_shipped_template_cannot_be_deleted_and_an_unknown_id_is_404(client):
    shipped = client.delete("/api/v1/templates/art-2-3-left", headers=ADMIN)
    assert shipped.status_code == 409 and "shipped" in shipped.json()["detail"]
    assert client.get("/api/v1/templates/art-2-3-left", headers=ADMIN).status_code == 200
    for template_id in ("my-99", "nothing", "my-" + "9" * 30):
        assert client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 404


def test_family_and_a_caller_without_a_token_cannot_delete(client):
    template_id = make(client)
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert client.delete(f"/api/v1/templates/{template_id}", headers=family).status_code == 403
    assert client.delete(f"/api/v1/templates/{template_id}").status_code == 401
    assert client.get(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 200


def test_a_rewrite_that_fails_the_plan_check_changes_nothing(client, monkeypatch):
    template_id = make(client)
    store.put_plan("Hall", plan_using(template_id))
    real = store.check_playlist

    def refuse_art(body, connection=None):
        if any(isinstance(s, dict) and s.get("template") == "art" for s in body["screens"].values()):
            raise ValueError("refused")
        return real(body, connection)

    monkeypatch.setattr(store, "check_playlist", refuse_art)
    refused = client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN)
    assert refused.status_code == 409 and refused.json()["detail"]["used_by"][0]["plan"] == "Hall"
    assert client.get(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 200
    assert stored("Hall")["screens"]["mine-screen"]["template"] == template_id


def test_a_template_in_two_plans_is_rewritten_in_both_or_in_neither(client, monkeypatch):
    template_id = make(client)
    store.put_plan("A", plan_using(template_id))
    store.put_plan("B", plan_using(template_id))
    real = store.check_playlist
    seen = []

    def second_fails(body, connection=None):
        if any(isinstance(s, dict) and s.get("template") == "art" for s in body["screens"].values()):
            seen.append(1)
            if len(seen) == 2:
                raise ValueError("refused")
        return real(body, connection)

    monkeypatch.setattr(store, "check_playlist", second_fails)
    assert client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 409
    assert stored("A")["screens"]["mine-screen"]["template"] == template_id
    assert stored("B")["screens"]["mine-screen"]["template"] == template_id
    assert client.get(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 200


def test_a_deleted_number_is_not_given_again(client):
    first = make(client)
    client.delete(f"/api/v1/templates/{first}", headers=ADMIN)
    assert make(client) != first


def test_a_plan_with_an_extra_key_in_its_playlist_is_still_found_and_rewritten(client):
    template_id = make(client)
    body = plan_using(template_id)
    body["playlist"]["Notes"] = "keep the tree up"
    store.put_plan("Hall", body)
    deleted = client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN).json()
    assert [use["plan"] for use in deleted["used_by"]] == ["Hall"]
    assert stored("Hall")["screens"]["mine-screen"]["template"] == "art"


def test_a_plan_that_was_already_broken_does_not_stop_the_delete_but_is_rewritten(client):
    template_id = make(client)
    store.put_plan("Hall", plan_using(template_id))
    with closing(store.connect()) as db, db:
        body = stored("Hall")
        body["screens"]["other"] = {"kind": "screen", "title": "Gone", "sources": [], "picture": None,
                                    "template": "no-such-template", "word": "sun", "blocks": []}
        db.execute("UPDATE playlists SET body = ? WHERE name = 'Hall'", (json.dumps(body),))
    assert client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 200
    assert stored("Hall")["screens"]["mine-screen"]["template"] == "art"


def test_a_plan_that_names_the_id_and_cannot_be_read_stops_the_delete(client):
    template_id = make(client)
    with closing(store.connect()) as db, db:
        db.execute("INSERT INTO playlists(name, body) VALUES ('Torn', ?)", (f'{{"screens": {{"a": {{"template": "{template_id}"',))
    refused = client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN)
    assert refused.status_code == 409 and refused.json()["detail"]["used_by"][0]["plan"] == "Torn"
    assert client.get(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 200


def test_a_template_with_a_damaged_body_can_still_be_deleted(client):
    template_id = make(client)
    with closing(store.connect()) as db, db:
        db.execute("UPDATE templates SET body = 'not json' WHERE id = ?", (int(template_id[3:]),))
    assert client.delete(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 200
