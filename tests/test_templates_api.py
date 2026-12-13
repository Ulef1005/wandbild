"""GET and POST /api/v1/templates, GET and PUT /api/v1/templates/{id} (#13 slice 2)."""
import copy
import json
from contextlib import closing
from datetime import date

import pytest
from fastapi.testclient import TestClient

from wandbild import blocks, callers, compose, displaysetup, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
TWO = {"art": "1/2", "side": "left", "columns": 2}
ONE = {"art": "1/2", "side": "left", "columns": 1}
BLOCKS_TWO = [[{"block": "tomorrow"}], [{"block": "bin"}]]


@pytest.fixture
def client():
    store.migrate()
    with TestClient(app) as test:
        yield test


@pytest.fixture
def family():
    return {"Authorization": f"Bearer {callers.add('mama', 'family')}"}


def make(client, name="Mine", body=None):
    return client.post("/api/v1/templates", json={"name": name, "body": TWO if body is None else body}, headers=ADMIN)


def plan_using(template_id, blocks_=BLOCKS_TWO):
    body = copy.deepcopy(playlist.load_sample())
    body["screens"]["mine-screen"] = {"kind": "screen", "title": "Mine", "sources": [], "picture": None,
                                      "template": template_id, "word": "sun", "blocks": blocks_}
    body["playlist"]["School day"]["Day"] = "mine-screen"
    return body


def test_a_saved_template_is_created_listed_read_and_gets_a_my_id(client):
    made = make(client)
    assert made.status_code == 201 and made.headers["cache-control"] == "no-store"
    created = made.json()
    assert created["id"].startswith("my-") and created["name"] == "Mine" and created["shipped"] is False
    assert created["body"] == TWO and created["used_by"] == [] and created["created_at"] == created["updated_at"]
    listed = {item["id"]: item for item in client.get("/api/v1/templates", headers=ADMIN).json()["templates"]}
    assert listed[created["id"]] == {"id": created["id"], "name": "Mine", "shipped": False, "art": "1/2", "side": "left",
                                     "columns": 2}
    assert listed["art"]["shipped"] is True and listed["art"]["name"] == "art"
    assert list(listed)[-1] == created["id"]  # the saved ones come after the shipped ones
    assert client.get(f"/api/v1/templates/{created['id']}", headers=ADMIN).json() == created


def test_a_shipped_template_is_read_with_its_body_and_where_it_is_used(client):
    shipped = client.get("/api/v1/templates/art-2-3-left", headers=ADMIN).json()
    assert shipped == {"id": "art-2-3-left", "name": "art-2-3-left", "shipped": True,
                       "body": {"art": "2/3", "side": "left", "columns": 1}, "used_by": []}


def test_family_reads_and_cannot_write(client, family):
    created = make(client).json()
    assert client.get("/api/v1/templates", headers=family).status_code == 200
    assert client.get(f"/api/v1/templates/{created['id']}", headers=family).status_code == 200
    assert client.post("/api/v1/templates", json={"name": "X", "body": TWO}, headers=family).status_code == 403
    assert client.put(f"/api/v1/templates/{created['id']}", json={"name": "X", "body": TWO}, headers=family).status_code == 403
    assert client.post("/api/v1/templates", json={"name": "X", "body": TWO}).status_code == 401


@pytest.mark.parametrize("body", [{"art": "3/4", "side": "left", "columns": 2}, {"area": "hallway"},
                                  {"art": "1/2", "side": "left"}, {"art": "1/2", "side": "up", "columns": 1}, {}])
def test_a_body_the_template_check_refuses_is_422(client, body):
    assert make(client, body=body).status_code == 422
    created = make(client, "Ok", ONE).json()
    assert client.put(f"/api/v1/templates/{created['id']}", json={"name": "Ok", "body": body}, headers=ADMIN).status_code == 422


@pytest.mark.parametrize("payload", [{"name": "", "body": ONE}, {"name": "x" * 61, "body": ONE}, {"name": "  ", "body": ONE},
                                     {"name": "A", "body": ONE, "extra": 1}, {"name": "A"}, {"body": ONE},
                                     {"name": "A", "body": "art"}])
def test_a_wrong_name_or_shape_of_request_is_422(client, payload):
    assert client.post("/api/v1/templates", json=payload, headers=ADMIN).status_code == 422


def test_a_duplicate_name_is_422_whatever_its_case_and_a_rename_may_keep_its_own(client):
    first = make(client, "Mine").json()
    assert make(client, "mine").status_code == 422
    other = make(client, "Other", ONE).json()
    assert client.put(f"/api/v1/templates/{other['id']}", json={"name": "MINE", "body": ONE}, headers=ADMIN).status_code == 422
    kept = client.put(f"/api/v1/templates/{first['id']}", json={"name": "mine", "body": TWO}, headers=ADMIN)
    assert kept.status_code == 200 and kept.json()["name"] == "mine"


def test_unknown_ids_are_404_and_a_shipped_template_cannot_be_changed(client):
    for template_id in ("my-99", "nothing", "my-" + "9" * 30, "My-1"):
        assert client.get(f"/api/v1/templates/{template_id}", headers=ADMIN).status_code == 404
        assert client.put(f"/api/v1/templates/{template_id}", json={"name": "X", "body": ONE}, headers=ADMIN).status_code in (404, 409)
    assert client.put("/api/v1/templates/my-99", json={"name": "X", "body": ONE}, headers=ADMIN).status_code == 404
    shipped = client.put("/api/v1/templates/art-2-3-left", json={"name": "X", "body": ONE}, headers=ADMIN)
    assert shipped.status_code == 409 and "shipped" in shipped.json()["detail"]


def test_used_by_lists_the_plan_screen_slots_and_displays(client):
    created = make(client).json()
    store.put_plan("Hall", plan_using(created["id"]))
    displaysetup.create("Flur", "web", "1920x1080", None, "Hall")
    used = client.get(f"/api/v1/templates/{created['id']}", headers=ADMIN).json()["used_by"]
    assert used == [{"plan": "Hall", "screen": "mine-screen", "slots": [{"day_type": "School day", "slot": "Day"}],
                     "displays": ["Flur"]}]


def test_a_put_that_keeps_every_user_valid_is_200_and_the_next_render_shows_it(client, tmp_path):
    created = make(client, "Mine", {"art": "1/2", "side": "left", "columns": 2}).json()
    store.put_plan("Hall", plan_using(created["id"]))
    composer = compose.Composer(lambda name: blocks.Part(None), state=tmp_path / "state", folder=tmp_path / "none")
    before = composer.template_page(created["id"], BLOCKS_TWO, "sun", "mine-screen", date(2026, 12, 9))
    changed = client.put(f"/api/v1/templates/{created['id']}", json={"name": "Mine", "body": {**TWO, "side": "right"}},
                         headers=ADMIN)
    assert changed.status_code == 200 and changed.json()["body"]["side"] == "right"
    assert changed.json()["updated_at"] >= created["updated_at"]
    after = composer.template_page(created["id"], BLOCKS_TWO, "sun", "mine-screen", date(2026, 12, 9))
    assert after != before and "side-right" in after.read_text() and "side-left" in before.read_text()
    # the renderer keys its picture on the page's bytes (render.py), so a new page is a new picture, never the cached one


def test_a_put_that_would_break_a_plan_is_409_with_used_by_and_changes_nothing(client):
    created = make(client).json()
    store.put_plan("Hall", plan_using(created["id"]))
    refused = client.put(f"/api/v1/templates/{created['id']}", json={"name": "Renamed", "body": ONE}, headers=ADMIN)
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert [use["plan"] for use in detail["used_by"]] == ["Hall"] and "no longer resolve" in detail["message"]
    assert client.get(f"/api/v1/templates/{created['id']}", headers=ADMIN).json()["body"] == TWO
    assert client.get(f"/api/v1/templates/{created['id']}", headers=ADMIN).json()["name"] == "Mine"


def test_a_plan_that_was_already_broken_for_another_reason_does_not_stop_a_put(client):
    created = make(client).json()
    broken = plan_using(created["id"])
    store.put_plan("Hall", broken)
    with closing(store.connect()) as db, db:  # now it fails for a reason of its own
        stored = json.loads(db.execute("SELECT body FROM playlists WHERE name='Hall'").fetchone()[0])
        stored["screens"]["mine-screen"]["word"] = "NOT A WORD"
        db.execute("UPDATE playlists SET body=? WHERE name='Hall'", (json.dumps(stored),))
    assert client.put(f"/api/v1/templates/{created['id']}", json={"name": "Mine", "body": ONE}, headers=ADMIN).status_code == 200


def test_a_plan_no_display_uses_is_checked_too(client):
    created = make(client).json()
    store.put_plan("Spare", plan_using(created["id"]))
    assert client.put(f"/api/v1/templates/{created['id']}", json={"name": "Mine", "body": ONE}, headers=ADMIN).status_code == 409


def test_a_database_that_cannot_be_read_is_503(client, monkeypatch):
    def broken(*args, **kwargs):
        raise store.sqlite3.OperationalError("disk I/O error")
    monkeypatch.setattr(store, "saved_templates", broken)
    assert client.get("/api/v1/templates", headers=ADMIN).status_code == 503


def test_a_shipped_template_refuses_a_bad_body_with_422_before_the_409(client):
    bad = client.put("/api/v1/templates/art-2-3-left", json={"name": "X", "body": {"area": "hallway"}}, headers=ADMIN)
    assert bad.status_code == 422
    assert client.put("/api/v1/templates/art-2-3-left", json={"name": "X", "body": {"art": "3/4", "side": "left", "columns": 2}},
                      headers=ADMIN).status_code == 422


def test_the_name_is_unique_for_more_than_ascii_case(client):
    assert make(client, "Äste").status_code == 201
    assert make(client, "äste").status_code == 422


def test_a_saved_template_may_share_a_shipped_name_and_is_still_told_apart(client):
    made = make(client, "art").json()
    listed = client.get("/api/v1/templates", headers=ADMIN).json()["templates"]
    assert [(item["id"], item["shipped"]) for item in listed if item["name"] == "art"] == [("art", True), (made["id"], False)]


def test_a_damaged_row_is_503_everywhere_and_a_saved_id_needs_no_template_folder(client):
    created = make(client).json()
    with closing(store.connect()) as db, db:
        db.execute("UPDATE templates SET body = 'not json' WHERE id = ?", (int(created["id"][3:]),))
    assert client.get(f"/api/v1/templates/{created['id']}", headers=ADMIN).status_code == 503
    assert client.put(f"/api/v1/templates/{created['id']}", json={"name": "Mine", "body": ONE}, headers=ADMIN).status_code == 503


def test_the_answer_of_a_put_is_the_row_that_was_written(client):
    created = make(client).json()
    store.put_plan("Hall", plan_using(created["id"]))
    changed = client.put(f"/api/v1/templates/{created['id']}", json={"name": "Mine2", "body": {**TWO, "side": "right"}},
                         headers=ADMIN).json()
    assert changed["name"] == "Mine2" and changed["body"]["side"] == "right" and changed["used_by"][0]["plan"] == "Hall"
