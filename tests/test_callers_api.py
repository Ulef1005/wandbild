"""API access: callers over the API (#6 slice 1)."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}


@pytest.fixture
def client():
    store.migrate()
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)  # the APP_TOKEN_TEST admin becomes a caller row on first use
        yield test


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def make(client, name, role="family", **extra):
    return client.post("/api/v1/callers", json={"name": name, "role": role, **extra}, headers=ADMIN)


def test_post_returns_the_token_once_and_get_never_shows_it(client):
    made = make(client, "mama")
    body = made.json()
    assert made.status_code == 201 and made.headers["cache-control"] == "no-store"
    assert body["token"] and (body["name"], body["role"]) == ("mama", "family")
    assert client.get("/api/v1/me", headers=bearer(body["token"])).json()["role"] == "family"
    listing = client.get("/api/v1/callers", headers=ADMIN)
    assert listing.status_code == 200 and body["token"] not in listing.text
    assert all(set(row) == {"id", "name", "role", "person_id", "created_at", "last_used_at", "revoked_at"}
               for row in listing.json()["callers"])
    assert "mama" in [row["name"] for row in listing.json()["callers"]]


def test_family_and_display_callers_get_403_and_no_token_401(client):
    family = make(client, "mama").json()["token"]
    shown = client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080"}, headers=ADMIN).json()
    for headers, status in ((bearer(family), 403), (bearer(shown["token"]), 403), (None, 401)):
        assert client.get("/api/v1/callers", headers=headers).status_code == status
        assert client.post("/api/v1/callers", json={"name": "x", "role": "family"}, headers=headers).status_code == status
        assert client.delete("/api/v1/callers/1", headers=headers).status_code == status


def test_a_revoked_caller_gets_401_and_its_name_can_be_made_again(client):
    made = make(client, "mama").json()
    assert client.delete(f"/api/v1/callers/{made['id']}", headers=ADMIN).json()["revoked_at"]
    assert client.get("/api/v1/me", headers=bearer(made["token"])).status_code == 401
    assert client.delete(f"/api/v1/callers/{made['id']}", headers=ADMIN).status_code == 404
    again = make(client, "mama")
    assert again.status_code == 201 and again.json()["id"] != made["id"]


def test_a_live_name_is_409_without_regard_to_case_and_bad_input_is_422(client):
    make(client, "mama")
    assert make(client, "MAMA").status_code == 409
    for body in ({"name": "", "role": "family"}, {"name": "x" * 101, "role": "family"}, {"name": "x", "role": "display"},
                 {"name": "x", "role": "root"}, {"name": "x"}, {"name": "x", "role": "family", "extra": 1}):
        assert client.post("/api/v1/callers", json=body, headers=ADMIN).status_code == 422
    assert make(client, "kid", person_id=999).status_code == 409  # no such person
    for name in ("display-1", "Display-7", "bad\nname"):
        assert make(client, name).status_code == 422
    assert client.post("/api/v1/callers", content=b'{"name": "\\ud800", "role": "family"}',
                       headers={**ADMIN, "Content-Type": "application/json"}).status_code == 422


def test_the_last_live_admin_cannot_be_revoked_until_there_is_another(client):
    first = next(row for row in client.get("/api/v1/callers", headers=ADMIN).json()["callers"] if row["name"] == "test")
    assert client.delete(f"/api/v1/callers/{first['id']}", headers=ADMIN).status_code == 409
    second = make(client, "papa", "admin").json()
    assert client.delete(f"/api/v1/callers/{first['id']}", headers=bearer(second["token"])).status_code == 200
    assert client.get("/api/v1/me", headers=ADMIN).status_code == 401  # a revoked name stays revoked, also by env token
    assert client.delete(f"/api/v1/callers/{second['id']}", headers=bearer(second["token"])).status_code == 409  # papa is now the last



def test_a_display_caller_is_neither_listed_nor_deletable_here_and_does_not_count_as_admin(client):
    shown = client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080"}, headers=ADMIN).json()
    assert "display-%d" % shown["id"] not in [row["name"] for row in client.get("/api/v1/callers", headers=ADMIN).json()["callers"]]
    display_id = next(row["id"] for row in callers.listing() if row["tv_id"] == shown["id"])
    assert client.delete(f"/api/v1/callers/{display_id}", headers=ADMIN).status_code == 404
    assert callers.authenticate(shown["token"]) is not None  # still live


def test_a_store_error_on_revoke_is_503_not_404(client, monkeypatch):
    made = make(client, "mama").json()

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(callers, "revoke_person_caller", locked)
    assert client.delete(f"/api/v1/callers/{made['id']}", headers=ADMIN).status_code == 503


def test_a_huge_id_is_404(client):
    assert client.delete(f"/api/v1/callers/{10 ** 30}", headers=ADMIN).status_code == 404
    assert client.delete("/api/v1/callers/0", headers=ADMIN).status_code == 404
