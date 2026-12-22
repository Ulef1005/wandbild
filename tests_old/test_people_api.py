"""People over the API (#8 slices 1 and 2)."""
import pytest
from fastapi.testclient import TestClient

from wandbild import callers, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}


@pytest.fixture
def client():
    store.migrate()
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)  # the env admin becomes a caller row
        yield test


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def add(client, name="Mama", kind="adult", **extra):
    return client.post("/api/v1/people", json={"name": name, "kind": kind, **extra}, headers=ADMIN)


def live(name):
    return [row for row in callers.listing() if row["name"] == name and not row["revoked_at"]]


def test_create_read_change_and_remove_a_person(client):
    made = add(client, "Xaver", "child", colour="#AABBCC", birthday="2016-05-04")
    body = made.json()
    assert made.status_code == 201 and body["role"] == "none" and "token" not in body and body["colour"] == "#aabbcc"
    assert client.get(f"/api/v1/people/{body['id']}", headers=ADMIN).json()["birthday"] == "2016-05-04"
    changed = client.put(f"/api/v1/people/{body['id']}", json={"name": "Xaver M.", "colour": None}, headers=ADMIN).json()
    assert (changed["name"], changed["colour"], changed["kind"]) == ("Xaver M.", None, "child")
    assert client.delete(f"/api/v1/people/{body['id']}", headers=ADMIN).status_code == 200
    assert client.get(f"/api/v1/people/{body['id']}", headers=ADMIN).status_code == 404
    assert client.get("/api/v1/people", headers=ADMIN).json() == {"people": []}


def test_invalid_input_is_422(client):
    for body in ({"name": "", "kind": "adult"}, {"name": "x", "kind": "pet"}, {"name": "x", "kind": "adult", "colour": "red"},
                 {"name": "x", "kind": "adult", "birthday": "2031-01-01"}, {"name": "x", "kind": "adult", "birthday": "1.2.2000"},
                 {"name": "x", "kind": "adult", "role": "root"}, {"name": "x", "kind": "adult", "extra": 1}, {"kind": "adult"}):
        assert client.post("/api/v1/people", json=body, headers=ADMIN).status_code == 422, body


def test_a_new_person_with_role_admin_gets_a_token_once_that_signs_in(client):
    made = add(client, "Papa", role="admin").json()
    assert made["role"] == "admin" and made["token"]
    assert client.get("/api/v1/me", headers=bearer(made["token"])).json() == {"name": "Papa", "role": "admin", "person_id": made["id"]}
    assert "token" not in client.get(f"/api/v1/people/{made['id']}", headers=ADMIN).text


def test_role_none_revokes_and_family_mints_a_new_token(client):
    made = add(client, "Mama", role="family").json()
    changed = client.put(f"/api/v1/people/{made['id']}", json={"role": "none"}, headers=ADMIN).json()
    assert changed["role"] == "none" and "token" not in changed
    assert client.get("/api/v1/me", headers=bearer(made["token"])).status_code == 401
    again = client.put(f"/api/v1/people/{made['id']}", json={"role": "family"}, headers=ADMIN).json()
    assert again["role"] == "family" and again["token"] and again["token"] != made["token"]
    same = client.put(f"/api/v1/people/{made['id']}", json={"role": "family"}, headers=ADMIN).json()
    assert "token" not in same and len(live("Mama")) == 1


def test_family_may_read_but_every_write_is_403_and_no_token_401(client):
    family = add(client, "Mama", role="family").json()["token"]
    assert client.get("/api/v1/people", headers=bearer(family)).status_code == 200
    for call, url, body in ((client.post, "/api/v1/people", {"name": "x", "kind": "adult"}),
                            (client.put, "/api/v1/people/1", {"name": "x"}), (client.delete, "/api/v1/people/1", None)):
        kwargs = {"json": body} if body else {}
        assert call(url, headers=bearer(family), **kwargs).status_code == 403
        assert call(url, **kwargs).status_code == 401


def test_the_last_admin_cannot_be_demoted_or_removed(client):
    papa = add(client, "Papa", role="admin").json()
    assert callers.revoke("test") == 1  # papa is now the only live Admin
    papa_header = bearer(papa["token"])
    assert client.put(f"/api/v1/people/{papa['id']}", json={"role": "family"}, headers=papa_header).status_code == 409
    assert client.put(f"/api/v1/people/{papa['id']}", json={"role": "none"}, headers=papa_header).status_code == 409
    assert client.delete(f"/api/v1/people/{papa['id']}", headers=papa_header).status_code == 409
    assert client.get("/api/v1/me", headers=papa_header).status_code == 200  # nothing changed
    mama = add_as(client, papa_header, "Mama", "admin")
    assert client.delete(f"/api/v1/people/{papa['id']}", headers=bearer(mama["token"])).status_code == 200


def add_as(client, headers, name, role):
    return client.post("/api/v1/people", json={"name": name, "kind": "adult", "role": role}, headers=headers).json()


def test_removing_a_person_revokes_their_callers_and_clears_person_id(client):
    add(client, "Papa", role="admin")
    mama = add(client, "Mama", role="family").json()
    client.delete(f"/api/v1/people/{mama['id']}", headers=ADMIN)
    assert client.get("/api/v1/me", headers=bearer(mama["token"])).status_code == 401
    row = next(row for row in callers.listing() if row["name"] == "Mama")
    assert row["person_id"] is None and row["revoked_at"]


def test_a_caller_name_already_live_is_409_and_nothing_is_written(client):
    callers.add("mama", "family")
    assert add(client, "Mama", role="family").status_code == 409
    assert client.get("/api/v1/people", headers=ADMIN).json() == {"people": []}  # the person rolled back with the caller


def test_unknown_and_huge_ids_are_404(client):
    for call in (client.get, client.put, client.delete):
        kwargs = {"json": {"name": "x"}} if call == client.put else {}
        for person_id in (99, 10 ** 30):
            assert call(f"/api/v1/people/{person_id}", headers=ADMIN, **kwargs).status_code == 404


def test_the_people_list_never_shows_a_token(client):
    add(client, "Mama", role="family")
    assert "token" not in client.get("/api/v1/people", headers=ADMIN).text


def test_a_person_with_two_admin_callers_cannot_orphan_the_household(client):
    papa = add(client, "Papa", role="admin").json()
    assert callers.revoke("test") == 1
    papa_header = bearer(papa["token"])
    second = client.post("/api/v1/callers", json={"name": "Papa2", "role": "admin", "person_id": papa["id"]}, headers=papa_header)
    assert second.status_code == 201
    assert client.put(f"/api/v1/people/{papa['id']}", json={"role": "family"}, headers=papa_header).status_code == 409
    assert client.delete(f"/api/v1/people/{papa['id']}", headers=papa_header).status_code == 409
    assert client.get("/api/v1/me", headers=papa_header).status_code == 200


def test_a_newer_family_caller_does_not_hide_the_admin(client):
    papa = add(client, "Papa", role="admin").json()
    assert callers.revoke("test") == 1
    papa_header = bearer(papa["token"])
    client.post("/api/v1/callers", json={"name": "Papa-fam", "role": "family", "person_id": papa["id"]}, headers=papa_header)
    assert client.get(f"/api/v1/people/{papa['id']}", headers=papa_header).json()["role"] == "admin"
    assert client.delete(f"/api/v1/people/{papa['id']}", headers=papa_header).status_code == 409


def test_reserved_and_unencodable_names_are_422(client):
    for name in ("display-1", "Display-9"):
        assert add(client, name, role="family").status_code == 422
    raw = b'{"name": "\\ud800", "kind": "adult"}'
    assert client.post("/api/v1/people", content=raw, headers={**ADMIN, "Content-Type": "application/json"}).status_code == 422
