"""The Home Assistant connection (#7 slice 4): saved address, test against a stub on 127.0.0.1, result kept."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, config_store, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
TOKEN = "-".join(["ha", "test", "value", "one"])


class Stub(BaseHTTPRequestHandler):
    mode = "ok"

    def do_GET(self):
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            self.send_response(401)
            self.end_headers()
            return
        if Stub.mode == "weird":
            body = json.dumps({"version": "2026\n12"}).encode()
        elif Stub.mode == "html":
            body = b"<html>not json</html>"
        elif Stub.mode == "500":
            self.send_response(500)
            self.end_headers()
            return
        else:
            body = json.dumps({"version": "2026.12.1", "location_name": "Home"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def stub():
    Stub.mode = "ok"
    server = HTTPServer(("127.0.0.1", 0), Stub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(monkeypatch):
    for name in ("HA_URL", "HA_LONG_LIVED_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    store.migrate()
    with TestClient(app) as test:
        yield test


def setup(client, url, token=TOKEN):
    assert client.put("/api/v1/connections/ha", json={"url": url}, headers=ADMIN).status_code == 200
    if token:
        assert client.put("/api/v1/secrets/HA_LONG_LIVED_TOKEN", json={"value": token}, headers=ADMIN).status_code == 200


def test_the_test_returns_the_stubs_version_and_keeps_the_result(client, stub):
    setup(client, stub + "/")
    result = client.post("/api/v1/connections/ha/test", headers=ADMIN).json()
    assert result["ok"] is True and result["version"] == "2026.12.1" and result["error"] is None
    shown = client.get("/api/v1/connections/ha", headers=ADMIN)
    assert shown.json() == {"url": stub, "token": "set", "last_test": result} and TOKEN not in shown.text


def test_a_stub_401_is_not_allowed_and_no_answer_is_offline(client, stub):
    setup(client, stub, token="wrong-token")
    assert client.post("/api/v1/connections/ha/test", headers=ADMIN).json()["error"] == "NotAllowed"
    setup(client, "http://127.0.0.1:1")
    result = client.post("/api/v1/connections/ha/test", headers=ADMIN).json()
    assert result["ok"] is False and result["error"] == "Offline" and result["version"] is None
    assert client.get("/api/v1/connections/ha", headers=ADMIN).json()["last_test"]["error"] == "Offline"


def test_other_answers_are_sorted_into_kinds(client, stub):
    setup(client, stub)
    Stub.mode = "html"
    assert client.post("/api/v1/connections/ha/test", headers=ADMIN).json()["error"] == "BadAnswer"
    Stub.mode = "500"
    assert client.post("/api/v1/connections/ha/test", headers=ADMIN).json()["error"] == "ServerError"


def test_without_address_or_token_the_test_says_not_set(client):
    assert client.post("/api/v1/connections/ha/test", headers=ADMIN).json()["error"] == "NotSet"
    assert client.get("/api/v1/connections/ha", headers=ADMIN).json()["last_test"]["ok"] is False


def test_the_address_set_by_the_route_reaches_the_calendar_plug_in(client, stub):
    from wandbild.plugins import calendars
    setup(client, stub)
    assert calendars.ready({"kind": "ha", "name": "x", "entity": "calendar.x"})


@pytest.mark.parametrize("url", ["", "ftp://x", "http://", "http://user:pw@host", "http://h/?k=v", "http://h/#f", "x" * 400,
                                 "http://h:99999", "http://h?", "http://h#", "http://h ost", "http://h:0"])
def test_bad_addresses_are_422(client, url):
    assert client.put("/api/v1/connections/ha", json={"url": url}, headers=ADMIN).status_code == 422


def test_family_reads_but_writes_and_tests_are_403(client):
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert client.get("/api/v1/connections/ha", headers=family).status_code == 200
    assert client.put("/api/v1/connections/ha", json={"url": "http://x"}, headers=family).status_code == 403
    assert client.post("/api/v1/connections/ha/test", headers=family).status_code == 403
    for call, kwargs in ((client.put, {"json": {"url": "http://x"}}), (client.post, {}), (client.get, {})):
        url = "/api/v1/connections/ha" + ("/test" if call == client.post else "")
        assert call(url, **kwargs).status_code == 401
    assert config_store.get("HA_URL") is None


def test_the_token_is_in_no_answer_and_no_log(client, stub, caplog):
    setup(client, stub)
    texts = [client.post("/api/v1/connections/ha/test", headers=ADMIN).text, client.get("/api/v1/connections/ha", headers=ADMIN).text,
             client.get("/api/v1/secrets", headers=ADMIN).text]
    assert all(TOKEN not in text for text in texts) and TOKEN not in caplog.text


def test_a_redirect_is_not_followed_and_the_token_goes_nowhere_else(client):
    seen = []

    class Target(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/")
            self.end_headers()

        def log_message(self, *args):
            pass
    target, redirect = HTTPServer(("127.0.0.1", 0), Target), HTTPServer(("127.0.0.1", 0), Redirect)
    for server in (target, redirect):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        setup(client, f"http://127.0.0.1:{redirect.server_port}")
        assert client.post("/api/v1/connections/ha/test", headers=ADMIN).json()["error"] == "HTTPFailed"
        assert seen == []
    finally:
        for server in (target, redirect):
            server.shutdown()
            server.server_close()


def test_a_remote_version_with_odd_text_is_a_bad_answer_not_a_422(client, stub):
    setup(client, stub)
    Stub.mode = "weird"
    result = client.post("/api/v1/connections/ha/test", headers=ADMIN)
    assert result.status_code == 200 and result.json()["error"] == "BadAnswer"


def test_a_new_address_clears_the_old_result_and_a_lost_key_is_503_for_the_test(client, stub):
    setup(client, stub)
    assert client.post("/api/v1/connections/ha/test", headers=ADMIN).json()["ok"] is True
    client.put("/api/v1/connections/ha", json={"url": stub + "/"}, headers=ADMIN)  # the same address: kept
    assert client.get("/api/v1/connections/ha", headers=ADMIN).json()["last_test"]["ok"] is True
    client.put("/api/v1/connections/ha", json={"url": "http://127.0.0.1:2"}, headers=ADMIN)
    assert client.get("/api/v1/connections/ha", headers=ADMIN).json()["last_test"] is None
    config_store.key_path().write_bytes(b"A" * 43 + b"=")
    assert client.post("/api/v1/connections/ha/test", headers=ADMIN).status_code == 503
    assert client.get("/api/v1/connections/ha", headers=ADMIN).json()["token"] == "unreadable"
