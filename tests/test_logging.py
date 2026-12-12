"""One log line per write, naming the caller and holding neither the token nor the query (#3 slice 5)."""
import logging

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from wandbild import callers, store
from wandbild.app import app, caller, display_token, require_role


@pytest.fixture
def write_routes():
    @app.post("/api/v1/test-write", dependencies=[Depends(require_role("admin"))])
    def write():
        return {}

    @app.get("/api/v1/test-screen/{tv_id}", dependencies=[Depends(display_token)])
    def screen(tv_id: int):
        return {}

    for _ in range(2):  # a route added now sits behind the static mount at "/": move it in front
        app.router.routes.insert(0, app.router.routes.pop())
    yield
    app.router.routes[:] = [route for route in app.router.routes if "test-" not in getattr(route, "path", "")]
    app.openapi_schema = None


def text(caplog):
    return "\n".join(lines(caplog))


def lines(caplog):
    return [record.getMessage() for record in caplog.records if record.name == "wandbild.access"]


def test_a_write_is_logged_with_the_caller_and_without_token_or_query(write_routes, caplog):
    store.migrate()
    token = callers.add("ha", "admin")
    caplog.set_level(logging.INFO)
    with TestClient(app) as client:
        client.post("/api/v1/test-write", params={"token": token, "note": "private"}, headers={"Authorization": f"Bearer {token}"})
    assert lines(caplog) == ["POST /api/v1/test-write -> 200 by 'ha'"]
    assert token not in text(caplog) and "private" not in text(caplog)


def test_a_read_is_not_logged_but_a_refused_call_is(write_routes, caplog):
    store.migrate()
    family = callers.add("anna", "family")
    caplog.set_level(logging.INFO)
    with TestClient(app) as client:
        client.get("/api/v1/me", headers={"Authorization": f"Bearer {family}"})
        assert lines(caplog) == []
        client.post("/api/v1/test-write", headers={"Authorization": f"Bearer {family}"})
        client.get("/api/v1/me", headers={"Authorization": "Bearer wrong"})
    assert lines(caplog) == ["POST /api/v1/test-write -> 403 by 'anna'", "GET /api/v1/me -> 401 by nobody"]
    assert "wrong" not in text(caplog)


def test_a_display_token_in_the_query_never_reaches_the_log(write_routes, caplog):
    store.migrate()
    import sqlite3
    with sqlite3.connect(store.database_path()) as connection:
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('Living', 'a', 'm', 'x', 'r')")
    token = callers.add("living", "display", tv_id=1)
    caplog.set_level(logging.INFO)
    with TestClient(app) as client:
        assert client.get("/api/v1/test-screen/1", params={"token": token}).status_code == 200
        assert client.get("/api/v1/test-screen/1", params={"token": token + "x"}).status_code == 401
    assert lines(caplog) == ["GET /api/v1/test-screen/1 -> 401 by nobody"]
    assert token not in text(caplog)


def test_uvicorns_own_access_log_is_off():
    assert "access_log=False" in open("run.py", encoding="utf-8").read()


def test_the_write_logger_is_on_without_any_root_configuration():
    root = logging.getLogger()
    before = root.level
    root.setLevel(logging.WARNING)  # as in production, where nothing configures it
    try:
        assert logging.getLogger("wandbild.access").isEnabledFor(logging.INFO)
    finally:
        root.setLevel(before)
    assert "addHandler" in open("run.py", encoding="utf-8").read()


def test_a_write_that_raises_is_logged_as_a_500(write_routes, caplog):
    store.migrate()
    token = callers.add("ha", "admin")

    @app.post("/api/v1/test-boom", dependencies=[Depends(require_role("admin"))])
    def boom():
        raise RuntimeError("store exploded")

    app.router.routes.insert(0, app.router.routes.pop())
    caplog.set_level(logging.INFO)
    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.post("/api/v1/test-boom", headers={"Authorization": f"Bearer {token}"}).status_code == 500
    assert lines(caplog) == ["POST /api/v1/test-boom -> 500 by 'ha'"]
