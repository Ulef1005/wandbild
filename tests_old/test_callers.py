"""Callers: a token per caller, kept as a hash, revocable; roles; a display's own token (#3 slice 2)."""
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from wandbild import callers, store
from wandbild.app import app, display_token, require_role

ME = "/api/v1/me"


def header(token):
    return {"Authorization": f"Bearer {token}"}


def rows(isolated_db, where="1=1"):
    with sqlite3.connect(isolated_db) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(f"SELECT * FROM callers WHERE {where} ORDER BY id").fetchall()


def make_tv(isolated_db, name="Living"):
    with sqlite3.connect(isolated_db) as connection:
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES (?, 'a', 'm', 'x', 'r')", (name,))


def test_valid_token_gets_200_and_unknown_or_missing_401(isolated_db):
    store.migrate()
    token = callers.add("ha", "family")
    with TestClient(app) as client:
        response = client.get(ME, headers=header(token))
        assert response.status_code == 200
        assert response.json() == {"name": "ha", "role": "family", "person_id": None}
        assert client.get(ME, headers=header("wrong")).status_code == 401
        assert client.get(ME).status_code == 401


def test_the_token_is_stored_only_as_a_hash(isolated_db):
    store.migrate()
    token = callers.add("ha", "family")
    row = rows(isolated_db)[0]
    assert row["token_sha256"] == callers.hash_token(token) and token not in tuple(row)


def test_revoked_caller_gets_401_on_its_next_call(isolated_db):
    store.migrate()
    token = callers.add("ha", "admin")
    with TestClient(app) as client:
        assert client.get(ME, headers=header(token)).status_code == 200
        assert callers.revoke("ha") == 1
        assert client.get(ME, headers=header(token)).status_code == 401
    assert callers.revoke("ha") == 0


def test_an_env_token_becomes_an_admin_caller_on_first_use(isolated_db):
    with TestClient(app) as client:  # the app migrates at start
        response = client.get(ME, headers=header("test-token"))
        assert response.json() == {"name": "test", "role": "admin", "person_id": None}
    assert [row["name"] for row in rows(isolated_db)] == ["test"]
    with TestClient(app) as client:
        assert client.get(ME, headers=header("test-token")).status_code == 200
    assert len(rows(isolated_db)) == 1


def test_a_revoked_env_caller_stays_revoked(isolated_db):
    with TestClient(app) as client:
        assert client.get(ME, headers=header("test-token")).status_code == 200
        callers.revoke("test")
        assert client.get(ME, headers=header("test-token")).status_code == 401
    assert len(rows(isolated_db)) == 1  # no new caller was made from the variable


def test_an_env_name_that_has_a_caller_does_not_take_a_second_token(isolated_db, monkeypatch):
    store.migrate()
    callers.add("test", "family")
    with TestClient(app) as client:
        assert client.get(ME, headers=header("test-token")).status_code == 401


def test_last_used_is_written_at_most_once_a_minute(isolated_db, monkeypatch):
    store.migrate()
    token = callers.add("ha", "admin")
    start = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
    clock = [start]
    monkeypatch.setattr(callers, "now", lambda: clock[0])
    with TestClient(app) as client:
        client.get(ME, headers=header(token))
        first = rows(isolated_db)[0]["last_used_at"]
        assert first == start.isoformat()
        clock[0] = start + timedelta(seconds=59)
        client.get(ME, headers=header(token))
        assert rows(isolated_db)[0]["last_used_at"] == first
        clock[0] = start + timedelta(seconds=61)
        client.get(ME, headers=header(token))
        assert rows(isolated_db)[0]["last_used_at"] == clock[0].isoformat()


def test_a_display_caller_gets_403_on_me(isolated_db):
    store.migrate()
    make_tv(isolated_db)
    token = callers.add("living", "display", tv_id=1)
    with TestClient(app) as client:
        assert client.get(ME, headers=header(token)).status_code == 403


def test_display_token_accepts_only_its_own_display_as_bearer_or_query(isolated_db):
    store.migrate()
    make_tv(isolated_db, "Living")
    make_tv(isolated_db, "Kitchen")
    one, two = callers.add("living", "display", tv_id=1), callers.add("kitchen", "display", tv_id=2)
    admin = callers.add("boss", "admin")
    probe = FastAPI()

    @probe.get("/screen/{tv_id}", dependencies=[Depends(display_token)])
    def screen(tv_id: int):
        return {"tv": tv_id}

    with TestClient(probe) as client:
        assert client.get("/screen/1", headers=header(one)).status_code == 200
        assert client.get("/screen/1", params={"token": one}).status_code == 200
        assert client.get("/screen/1", headers=header(two)).status_code == 401
        assert client.get("/screen/1", params={"token": two}).status_code == 401
        assert client.get("/screen/1", headers=header(admin)).status_code == 401
        assert client.get("/screen/1").status_code == 401
        callers.revoke("living")
        assert client.get("/screen/1", headers=header(one)).status_code == 401


def test_require_role_lets_only_the_named_roles_through(isolated_db):
    store.migrate()
    probe = FastAPI()

    @probe.post("/write", dependencies=[Depends(require_role("admin"))])
    def write():
        return {}

    @probe.get("/read", dependencies=[Depends(require_role("admin", "family"))])
    def read():
        return {}

    admin, family = callers.add("boss", "admin"), callers.add("anna", "family")
    with TestClient(probe) as client:
        assert client.post("/write", headers=header(admin)).status_code == 200
        assert client.post("/write", headers=header(family)).status_code == 403
        assert client.get("/read", headers=header(family)).status_code == 200
        assert client.post("/write").status_code == 401


def test_the_cli_adds_lists_and_revokes_callers(isolated_db, capsys):
    assert store.main(["caller", "add", "ha", "--role", "family"]) == 0
    token = capsys.readouterr().out.strip()
    assert callers.authenticate(token).name == "ha"
    assert store.main(["caller", "list"]) == 0
    listing = capsys.readouterr().out
    assert "ha" in listing and token not in listing
    assert store.main(["caller", "add", "ha"]) == 1  # a live name is taken
    assert store.main(["caller", "revoke", "ha"]) == 0
    assert store.main(["caller", "revoke", "ha"]) == 1
    assert callers.authenticate(token) is None


def test_caller_names_are_compared_without_regard_to_case(isolated_db):
    store.migrate()
    callers.add("Ha", "family")
    try:
        callers.add("ha", "family")
    except ValueError:
        pass
    else:
        raise AssertionError("a second live caller named ha")
    assert callers.revoke("HA") == 1


def test_an_env_name_matches_a_caller_of_another_case(isolated_db, monkeypatch):
    store.migrate()
    monkeypatch.setenv("APP_TOKEN_Phone", "phone-token")
    callers.add("phone", "family")
    with TestClient(app) as client:
        assert client.get(ME, headers=header("phone-token")).status_code == 401
    assert len(rows(isolated_db)) == 1


def test_a_store_that_cannot_be_written_still_authenticates(isolated_db, monkeypatch):
    store.migrate()
    token = callers.add("ha", "admin")

    def refuse(*args, **kwargs):
        raise sqlite3.OperationalError("attempt to write a readonly database")

    monkeypatch.setattr(callers, "_touch", refuse)
    with TestClient(app) as client:
        assert client.get(ME, headers=header(token)).status_code == 200


def test_a_store_that_cannot_be_read_answers_503_not_500(isolated_db, monkeypatch):
    def broken(token, path=None, display_only=False):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(callers, "authenticate", broken)
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get(ME, headers=header("x")).status_code == 503


def test_the_cli_refuses_a_display_without_a_tv_and_a_tv_on_another_role(isolated_db, capsys):
    assert store.main(["caller", "add", "d", "--role", "display"]) == 1
    assert "needs --tv" in capsys.readouterr().err
    assert store.main(["caller", "add", "a", "--role", "family", "--tv", "1"]) == 1
    assert rows(isolated_db) == []
