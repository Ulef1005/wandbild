"""POST/GET/PUT /api/v1/displays and the display token (#9 slice 1)."""
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, displaysetup, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
FRAME = {"name": "Wohnzimmer", "adapter": "frame-2022", "resolution": "3840x2160", "address": "192.0.2.10"}
WEB = {"name": "Flur", "adapter": "web", "resolution": "1920x1080"}


@pytest.fixture
def client():
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()}})
    with TestClient(app) as test:
        yield test


def post(client, body, headers=ADMIN):
    return client.post("/api/v1/displays", json=body, headers=headers)


def test_a_push_display_is_created_with_the_models_name_and_its_address(client):
    response = post(client, {**FRAME, "plan": "main"})
    assert response.status_code == 201
    body = response.json()
    assert body["adapter"] == "frame-2022" and body["model"] == "Samsung The Frame (2022)"
    assert body["address"] == "192.0.2.10" and body["plan"] == "main" and "token" not in body
    assert client.get(f"/api/v1/displays/{body['id']}", headers=ADMIN).json()["name"] == "Wohnzimmer"


@pytest.mark.parametrize("change, field", [
    ({"adapter": "nope"}, "adapter"),
    ({"resolution": "640x480"}, "resolution"),
    ({"address": None}, "address"),
    ({"address": "has space"}, "address"),
    ({"plan": "no-such-playlist"}, "plan"),
    ({"name": "  "}, "name"),
    ({"name": "x" * 61}, "name"),
])
def test_a_bad_field_is_a_422_naming_it(client, change, field):
    response = post(client, {**FRAME, **change})
    assert response.status_code == 422 and field in response.text


def test_unknown_fields_are_refused(client):
    assert post(client, {**FRAME, "role": "admin"}).status_code == 422


def test_a_pull_display_gets_web_name_and_its_token_once(client):
    body = post(client, WEB).json()
    assert body["address"] is None and body["model"] == "Web screen" and body["token"]
    with closing(store.connect()) as connection:
        address = connection.execute("SELECT address FROM tvs WHERE id=?", (body["id"],)).fetchone()[0]
    assert address == "web:Flur"
    found = callers.authenticate(body["token"])
    assert found.role == "display" and found.tv_id == body["id"]
    assert "token" not in client.get(f"/api/v1/displays/{body['id']}", headers=ADMIN).json()


def test_a_pull_display_takes_no_address(client):
    assert post(client, {**WEB, "address": "192.0.2.5"}).status_code == 422
    assert post(client, {**WEB, "address": ""}).status_code == 422


def test_a_padded_address_is_trimmed_and_an_inner_space_refused(client):
    assert post(client, {**FRAME, "address": " 192.0.2.10 "}).json()["address"] == "192.0.2.10"


def test_a_label_held_after_a_rename_is_not_given_twice(client):
    first = post(client, WEB).json()
    client.put(f"/api/v1/displays/{first['id']}", json={"name": "Gang"}, headers=ADMIN)
    assert post(client, WEB).status_code == 409


def test_the_token_answers_are_not_cached(client):
    created = post(client, WEB)
    assert created.headers["cache-control"] == "no-store"
    assert client.post(f"/api/v1/displays/{created.json()['id']}/token", headers=ADMIN).headers["cache-control"] == "no-store"


def test_a_huge_id_is_404_not_500(client):
    big = 10 ** 30
    assert client.get(f"/api/v1/displays/{big}", headers=ADMIN).status_code == 404
    assert client.put(f"/api/v1/displays/{big}", json={"name": "x"}, headers=ADMIN).status_code == 404
    assert client.post(f"/api/v1/displays/{big}/token", headers=ADMIN).status_code == 404


def test_a_failed_caller_leaves_no_display(client, monkeypatch):
    def boom(*args, **kwargs):
        raise ValueError("no caller")
    monkeypatch.setattr(callers, "add", boom)
    with pytest.raises(ValueError):
        displaysetup.create("Flur", "web", "1920x1080")
    assert store.tvs() == []


def test_a_second_display_of_the_same_name_is_409(client):
    assert post(client, FRAME).status_code == 201
    assert post(client, {**FRAME, "address": "192.0.2.11"}).status_code == 409


def test_edit_changes_name_resolution_and_plan_and_keeps_the_pull_address(client):
    created = post(client, WEB).json()
    path = f"/api/v1/displays/{created['id']}"
    changed = client.put(path, json={"name": "Gang", "resolution": "1280x720", "plan": "main"}, headers=ADMIN).json()
    assert (changed["name"], changed["resolution"], changed["plan"]) == ("Gang", "1280x720", "main")
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT address FROM tvs WHERE id=?", (created["id"],)).fetchone()[0] == "web:Flur"
    cleared = client.put(path, json={"plan": None}, headers=ADMIN).json()
    assert cleared["plan"] is None and cleared["name"] == "Gang"


@pytest.mark.parametrize("change", [{"resolution": "640x480"}, {"plan": "nope"}, {"name": ""}, {"adapter": "web"}])
def test_edit_refuses_a_bad_field(client, change):
    created = post(client, WEB).json()
    assert client.put(f"/api/v1/displays/{created['id']}", json=change, headers=ADMIN).status_code == 422


def test_edit_to_a_taken_name_is_409_and_a_missing_display_404(client):
    post(client, FRAME)
    other = post(client, WEB).json()
    assert client.put(f"/api/v1/displays/{other['id']}", json={"name": "Wohnzimmer"}, headers=ADMIN).status_code == 409
    assert client.put("/api/v1/displays/99", json={"name": "x"}, headers=ADMIN).status_code == 404
    assert client.get("/api/v1/displays/99", headers=ADMIN).status_code == 404


def test_remint_revokes_the_old_token(client):
    created = post(client, WEB).json()
    again = client.post(f"/api/v1/displays/{created['id']}/token", headers=ADMIN).json()["token"]
    assert again != created["token"]
    assert callers.authenticate(created["token"]) is None
    assert callers.authenticate(again).tv_id == created["id"]


def test_a_push_display_has_no_token_to_mint(client):
    created = post(client, FRAME).json()
    assert client.post(f"/api/v1/displays/{created['id']}/token", headers=ADMIN).status_code == 422
    assert client.post("/api/v1/displays/99/token", headers=ADMIN).status_code == 404


def test_only_an_admin_may_write(client):
    family = callers.add("mama", "family")
    display = post(client, WEB).json()["token"]
    for token, status in ((family, 403), (display, 403), ("wrong", 401)):
        headers = {"Authorization": f"Bearer {token}"}
        assert post(client, FRAME, headers).status_code == status
        assert client.put("/api/v1/displays/1", json={"name": "x"}, headers=headers).status_code == status
        assert client.post("/api/v1/displays/1/token", headers=headers).status_code == status
        assert client.get("/api/v1/displays/1", headers=headers).status_code == status
    assert post(client, FRAME, {}).status_code == 401


def test_a_pull_display_can_be_seeded(client):
    store.seed({"tvs": [{"name": "Kueche", "address": "web:Kueche", "model": "Web screen", "adapter": "web",
                         "resolution": "1920x1080", "playlist": "main"}]})
    created = post(client, {**WEB, "plan": "main"}).json()
    assert [tv["name"] for tv in store.tvs()] == ["Kueche", "Flur"] and created["id"] == 2
