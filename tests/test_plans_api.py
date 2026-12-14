"""GET and PUT /api/v1/plans/{name} and POST /api/v1/displays/{id}/plan/own (#12 slice 2)."""
import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, displaysetup, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
WEB = {"name": "Flur", "adapter": "web", "resolution": "1920x1080"}


def sample() -> dict:
    return json.loads(json.dumps(playlist.load_sample()))


@pytest.fixture
def client():
    store.migrate()
    store.seed({"playlists": {"main": sample()}})
    with TestClient(app) as test:
        yield test


def display(client, plan="main", **extra):
    made = client.post("/api/v1/displays", json={**WEB, "plan": plan, **extra}, headers=ADMIN)
    assert made.status_code == 201, made.text
    return made.json()


def plans() -> dict:
    with closing(store.connect()) as db:
        return {name: json.loads(body) for name, body in db.execute("SELECT name, body FROM playlists")}


def test_a_plan_is_read_by_name_and_an_unknown_one_is_404(client):
    assert client.get("/api/v1/plans/main", headers=ADMIN).json() == sample()
    assert client.get("/api/v1/plans/nobody", headers=ADMIN).status_code == 404


def test_a_put_creates_and_replaces_a_plan(client):
    body = sample()
    body["note"] = "mine"
    created = client.put("/api/v1/plans/Flur%20plan", json=body, headers=ADMIN)
    assert created.status_code == 200 and created.json() == body
    assert client.get("/api/v1/plans/Flur%20plan", headers=ADMIN).json()["note"] == "mine"
    body["note"] = "again"
    client.put("/api/v1/plans/Flur%20plan", json=body, headers=ADMIN)
    assert client.get("/api/v1/plans/Flur%20plan", headers=ADMIN).json()["note"] == "again"
    assert set(plans()) == {"main", "Flur plan"}


def test_a_put_on_a_plan_a_display_uses_changes_what_it_shows(client):
    made = display(client)
    body = sample()
    body["screens"]["art-mode"]["title"] = "Changed"
    assert client.put("/api/v1/plans/main", json=body, headers=ADMIN).status_code == 200
    assert client.get(f"/api/v1/displays/{made['id']}", headers=ADMIN).json()["plan"] == "main"
    assert store.get_plan("main")["screens"]["art-mode"]["title"] == "Changed"


@pytest.mark.parametrize("change", [
    lambda body: body.pop("slots"),
    lambda body: body["screens"]["tomorrow"].update(html="design/../etc/hosts", layout=None, template=None),
    lambda body: body["screens"].update({"x": {"kind": "screen", "title": "X", "sources": [], "picture": None,
                                                "html": "/etc/hosts"}}),
    lambda body: body["playlist"]["School day"].update(Early="no-such-screen")])
def test_a_plan_the_check_refuses_is_422_and_nothing_is_stored(client, change):
    body = sample()
    change(body)
    refused = client.put("/api/v1/plans/main", json=body, headers=ADMIN)
    assert refused.status_code == 422, refused.text
    assert store.get_plan("main") == sample()


def test_an_html_path_outside_design_is_422(client):
    body = sample()
    body["screens"]["school-morning"]["html"] = "wandbild/app.py"
    assert client.put("/api/v1/plans/new", json=body, headers=ADMIN).status_code == 422
    assert store.get_plan("new") is None


@pytest.mark.parametrize("name", [" x", "x ", "a" * 81, "a%0Ab"])
def test_a_bad_plan_name_is_422(client, name):
    assert client.put(f"/api/v1/plans/{name}", json=sample(), headers=ADMIN).status_code == 422
    assert client.get(f"/api/v1/plans/{name}", headers=ADMIN).status_code == 422


def test_a_body_that_is_not_an_object_is_422(client):
    for body in ([], "x", 3, None):
        assert client.put("/api/v1/plans/main", json=body, headers=ADMIN).status_code == 422


def test_family_reads_and_cannot_write_and_a_display_token_is_refused(client):
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    made = client.post("/api/v1/displays", json={**WEB, "plan": "main"}, headers=ADMIN).json()
    shown = {"Authorization": f"Bearer {made['token']}"}
    assert client.get("/api/v1/plans/main", headers=family).status_code == 200
    assert client.put("/api/v1/plans/main", json=sample(), headers=family).status_code == 403
    assert client.post(f"/api/v1/displays/{made['id']}/plan/own", headers=family).status_code == 403
    for headers in (shown, {}):
        assert client.get("/api/v1/plans/main", headers=headers).status_code in (401, 403)
        assert client.put("/api/v1/plans/main", json=sample(), headers=headers).status_code in (401, 403)
        assert client.post(f"/api/v1/displays/{made['id']}/plan/own", headers=headers).status_code in (401, 403)


def test_an_own_copy_is_made_shown_and_a_repeat_returns_the_same_copy(client):
    first, second = display(client), display(client, name="Kueche")
    made = client.post(f"/api/v1/displays/{first['id']}/plan/own", headers=ADMIN)
    assert made.status_code == 201 and made.json()["plan"] == "Flur plan"
    assert store.get_plan("Flur plan") == sample() and store.get_plan("main") == sample()
    again = client.post(f"/api/v1/displays/{first['id']}/plan/own", headers=ADMIN)
    assert again.status_code == 200 and again.json() == made.json()
    assert set(plans()) == {"main", "Flur plan"}
    assert client.get(f"/api/v1/displays/{second['id']}", headers=ADMIN).json()["plan"] == "main"
    changed = sample()
    changed["note"] = "only Flur"
    client.put("/api/v1/plans/Flur%20plan", json=changed, headers=ADMIN)
    assert store.get_plan("main")["note"] == sample()["note"]  # the other display's plan is untouched


def test_an_own_copy_never_overwrites_another_plan_of_that_name(client):
    made = display(client)
    other = sample()
    other["note"] = "not yours"
    store.put_plan("Flur plan", other)
    refused = client.post(f"/api/v1/displays/{made['id']}/plan/own", headers=ADMIN)
    assert refused.status_code == 409 and "Flur plan" in refused.json()["detail"]
    assert store.get_plan("Flur plan")["note"] == "not yours"
    assert client.get(f"/api/v1/displays/{made['id']}", headers=ADMIN).json()["plan"] == "main"


def test_nan_in_a_plan_is_422_and_nothing_is_stored(client):
    raw = json.dumps(sample()).replace('"note"', '"x": NaN, "note"', 1)
    refused = client.put("/api/v1/plans/main", content=raw, headers={**ADMIN, "Content-Type": "application/json"})
    assert refused.status_code == 422 and store.get_plan("main") == sample()


def test_a_screen_kind_that_is_not_ours_is_422(client):
    body = sample()
    body["screens"]["art-mode"]["kind"] = "Screen"
    assert client.put("/api/v1/plans/main", json=body, headers=ADMIN).status_code == 422
    assert store.get_plan("main") == sample()


def test_a_display_name_that_cannot_be_a_plan_name_is_409(client):
    made = display(client, name="Kids/TV")
    refused = client.post(f"/api/v1/displays/{made['id']}/plan/own", headers=ADMIN)
    assert refused.status_code == 409 and "rename the display" in refused.json()["detail"]
    assert set(plans()) == {"main"}


def test_a_display_without_a_plan_or_retired_or_missing(client):
    gone = display(client, name="Weg")
    client.delete(f"/api/v1/displays/{gone['id']}", headers=ADMIN)
    assert client.post(f"/api/v1/displays/{gone['id']}/plan/own", headers=ADMIN).status_code == 409
    assert client.post("/api/v1/displays/999/plan/own", headers=ADMIN).status_code == 404
    assert set(plans()) == {"main"}


def test_templates_are_listed_with_their_shape_and_a_display_row_names_its_plan(client):
    found = client.get("/api/v1/templates", headers=ADMIN)
    assert found.status_code == 200 and found.headers["cache-control"] == "no-store"
    shapes = {item["id"]: item for item in found.json()["templates"]}
    assert shapes["art-1-3-right-2col"] == {"id": "art-1-3-right-2col", "name": "art-1-3-right-2col", "shipped": True,
                                            "art": "1/3", "side": "right", "columns": 2}
    assert shapes["art"]["art"] == "1" and shapes["art"]["columns"] == 0
    assert client.get("/api/v1/templates").status_code == 401
    first = display(client)
    rows = client.get("/api/v1/displays", headers=ADMIN).json()["displays"]
    assert [(row["id"], row["plan"]) for row in rows] == [(first["id"], "main")]


def bare_display(client, **extra):
    return client.post("/api/v1/displays", json={**WEB, **extra}, headers=ADMIN).json()


def test_a_display_with_no_plan_starts_its_own_from_a_named_plan(client):
    bare = bare_display(client)
    made = client.post(f"/api/v1/displays/{bare['id']}/plan/own", json={"from": "main"}, headers=ADMIN)
    assert made.status_code == 201 and made.json()["plan"] == f"{bare['name']} plan"
    assert store.get_plan(f"{bare['name']} plan") == sample() and set(plans()) == {"main", f"{bare['name']} plan"}
    again = client.post(f"/api/v1/displays/{bare['id']}/plan/own", json={"from": "main"}, headers=ADMIN)
    assert again.status_code == 200 and again.json() == made.json() and len(plans()) == 2


def test_a_display_with_no_plan_and_no_from_starts_from_the_starter_plan_while_another_plan_exists(client):
    bare = bare_display(client)
    for body in ({"from": "nope"}, {"from": 5}):
        assert client.post(f"/api/v1/displays/{bare['id']}/plan/own", json=body, headers=ADMIN).status_code == 422, body
    assert set(plans()) == {"main"}
    for body in (None, {}):
        other = bare_display(client, name=f"Zimmer {len(plans())}")
        made = client.post(f"/api/v1/displays/{other['id']}/plan/own", json=body, headers=ADMIN) if body is not None \
            else client.post(f"/api/v1/displays/{other['id']}/plan/own", headers=ADMIN)
        assert made.status_code == 201, body
        assert store.get_plan(f"{other['name']} plan") == playlist.load_sample()
    for odd in ({"x": 1}, {"source": "main"}, {"from": "main", "source": "main"}):
        assert client.post(f"/api/v1/displays/{bare['id']}/plan/own", json=odd, headers=ADMIN).status_code == 422, odd
    lone = client.post(f"/api/v1/displays/{bare['id']}/plan/own", content=b'{"from": "\\ud800"}',
                       headers={**ADMIN, "Content-Type": "application/json"})
    assert lone.status_code == 422


def test_with_no_plan_anywhere_the_starter_plan_is_copied(client):
    bare = bare_display(client)
    with closing(store.connect()) as connection, connection:
        connection.execute("DELETE FROM playlists")
    made = client.post(f"/api/v1/displays/{bare['id']}/plan/own", headers=ADMIN)
    assert made.status_code == 201 and made.json()["plan"] == f"{bare['name']} plan"
    assert store.get_plan(f"{bare['name']} plan") == playlist.load_sample()


def test_a_name_clash_on_a_start_from_is_409_and_overwrites_nothing(client):
    bare = bare_display(client)
    other = sample()
    other["note"] = "not yours"
    store.put_plan(f"{bare['name']} plan", other)
    refused = client.post(f"/api/v1/displays/{bare['id']}/plan/own", json={"from": "main"}, headers=ADMIN)
    assert refused.status_code == 409 and store.get_plan(f"{bare['name']} plan")["note"] == "not yours"
    assert client.get(f"/api/v1/displays/{bare['id']}", headers=ADMIN).json()["plan"] is None


def test_a_display_with_a_plan_ignores_from_and_family_cannot_start_a_plan(client):
    first = display(client)
    made = client.post(f"/api/v1/displays/{first['id']}/plan/own", json={"from": "nope"}, headers=ADMIN)
    assert made.status_code == 201 and made.json()["plan"] == "Flur plan"
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    bare = bare_display(client, name="Bad")
    assert client.post(f"/api/v1/displays/{bare['id']}/plan/own", json={"from": "main"}, headers=family).status_code == 403


def test_a_template_screens_word_must_be_a_tag_of_the_house(client):
    body = sample()
    template_screens = [name for name, screen in body["screens"].items() if screen.get("template")]
    assert template_screens
    body["screens"][template_screens[0]]["word"] = "nosuchtag"
    refused = client.put("/api/v1/plans/main", json=body, headers=ADMIN)
    assert refused.status_code == 422 and template_screens[0] in refused.text and "nosuchtag" in refused.text
    assert plans()["main"] == sample()
    other = next(tag for tag in " ".join(store.tag_groups().values()).split() if tag != body["screens"][template_screens[0]].get("word"))
    body["screens"][template_screens[0]]["word"] = other  # a tag that is not the sample's own word
    assert client.put("/api/v1/plans/main", json=body, headers=ADMIN).status_code == 200
    body["screens"]["off-screen"] = {"kind": "off", "title": "TV off", "sources": [], "picture": None, "template": "art"}  # not a template screen: its word is not asked
    assert "is not a tag" not in client.put("/api/v1/plans/main", json=body, headers=ADMIN).text
