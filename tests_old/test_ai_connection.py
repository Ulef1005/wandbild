"""The AI connection (#7 slice 5): provider, model, key, test against a stub on 127.0.0.1."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, config_store, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
KEY = "-".join(["ai", "test", "value", "two"])


class Stub(BaseHTTPRequestHandler):
    seen: list = []

    def do_GET(self):
        Stub.seen.append((self.path, {key.lower(): value for key, value in self.headers.items()}))
        sent = self.headers.get("x-api-key") or self.headers.get("Authorization", "").removeprefix("Bearer ")
        if self.path.startswith("/v1/models") and sent == KEY:
            body = json.dumps({"data": [{"id": "model-a"}, {"id": "model-b"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(401 if self.path.startswith("/v1/models") else 404)
            self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def stub():
    Stub.seen = []
    server = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def client(monkeypatch):
    for name in ("AI_PROVIDER", "AI_MODEL", "AI_BASE_URL", "AI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    store.migrate()
    with TestClient(app) as test:
        yield test


def configure(client, provider, model, base, key=KEY):
    put = client.put("/api/v1/connections/ai", json={"provider": provider, "model": model, "base_url": base}, headers=ADMIN)
    assert put.status_code == 200, put.text
    if key:
        assert client.put("/api/v1/secrets/AI_API_KEY", json={"value": key}, headers=ADMIN).status_code == 200


def test_anthropic_style_test_sends_the_key_header_and_finds_the_model(client, stub):
    configure(client, "anthropic", "model-a", stub)
    result = client.post("/api/v1/connections/ai/test", headers=ADMIN).json()
    assert result["ok"] is True and result["model_listed"] is True and result["error"] is None
    assert Stub.seen[0][0].startswith("/v1/models") and Stub.seen[0][1]["x-api-key"] == KEY
    shown = client.get("/api/v1/connections/ai", headers=ADMIN)
    assert shown.json()["last_test"] == result and shown.json()["key"] == "set" and KEY not in shown.text


def test_openrouter_style_uses_a_bearer_and_a_missing_model_is_flagged(client, stub):
    configure(client, "openrouter", "model-z", stub)
    result = client.post("/api/v1/connections/ai/test", headers=ADMIN).json()
    assert result["ok"] is True and result["model_listed"] is False
    assert Stub.seen[0][1]["authorization"] == f"Bearer {KEY}"


def test_a_refused_key_is_not_allowed_and_a_dead_address_is_offline(client, stub):
    configure(client, "openrouter", "model-a", stub, key="wrong")
    assert client.post("/api/v1/connections/ai/test", headers=ADMIN).json()["error"] == "NotAllowed"
    configure(client, "openrouter", "model-a", "http://127.0.0.1:1")
    assert client.post("/api/v1/connections/ai/test", headers=ADMIN).json()["error"] == "Offline"


def test_on_device_needs_an_address_but_no_key(client, stub):
    bad = client.put("/api/v1/connections/ai", json={"provider": "on-device", "model": "m"}, headers=ADMIN)
    assert bad.status_code == 422
    assert client.post("/api/v1/connections/ai/test", headers=ADMIN).json()["error"] == "NotSet"
    configure(client, "on-device", "model-a", stub, key=None)
    assert client.post("/api/v1/connections/ai/test", headers=ADMIN).json()["error"] == "NotAllowed"  # the stub wants a key


def test_on_device_never_sends_a_saved_hosted_key(client, stub):
    configure(client, "openrouter", "model-a", stub)  # a hosted key is saved
    configure(client, "on-device", "model-a", stub, key=None)
    client.post("/api/v1/connections/ai/test", headers=ADMIN)
    assert KEY not in json.dumps(Stub.seen[-1]) and "authorization" not in Stub.seen[-1][1]


def test_saving_the_same_settings_keeps_the_result_and_a_change_clears_it(client, stub):
    configure(client, "anthropic", "model-a", stub)
    client.post("/api/v1/connections/ai/test", headers=ADMIN)
    same = {"provider": "anthropic", "model": "model-a", "base_url": stub}
    assert client.put("/api/v1/connections/ai", json=same, headers=ADMIN).json()["last_test"] is not None
    changed = client.put("/api/v1/connections/ai", json={**same, "model": "model-b"}, headers=ADMIN).json()
    assert changed["last_test"] is None and changed["model"] == "model-b"
    cleared = client.put("/api/v1/connections/ai", json={"provider": "anthropic", "model": "model-b"}, headers=ADMIN).json()
    assert cleared["base_url"] is None


def test_an_unused_lost_key_does_not_block_the_on_device_test(client, stub):
    config_store.put_secret("AI_API_KEY", KEY)
    config_store.key_path().write_bytes(b"A" * 43 + b"=")
    configure(client, "on-device", "model-a", stub, key=None)
    assert client.post("/api/v1/connections/ai/test", headers=ADMIN).status_code == 200


def test_not_set_without_a_key_for_a_hosted_provider(client, stub):
    configure(client, "anthropic", "model-a", stub, key=None)
    assert client.post("/api/v1/connections/ai/test", headers=ADMIN).json()["error"] == "NotSet"
    listing = {item["name"]: item for item in client.get("/api/v1/secrets", headers=ADMIN).json()["secrets"]}
    assert listing["AI_API_KEY"]["used_by"] == [{"plugin": "tagging", "stopped": True}]


@pytest.mark.parametrize("body", [{"provider": "x", "model": "m"}, {"provider": "anthropic", "model": ""},
                                  {"provider": "anthropic", "model": "a b"}, {"provider": "anthropic", "model": "m", "base_url": "ftp://x"},
                                  {"provider": "anthropic", "model": "m", "extra": 1}, {"provider": "anthropic"}])
def test_bad_input_is_422(client, body):
    assert client.put("/api/v1/connections/ai", json=body, headers=ADMIN).status_code == 422


def test_family_reads_and_cannot_write_and_no_token_is_401(client):
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert client.get("/api/v1/connections/ai", headers=family).status_code == 200
    body = {"provider": "anthropic", "model": "m"}
    assert client.put("/api/v1/connections/ai", json=body, headers=family).status_code == 403
    assert client.post("/api/v1/connections/ai/test", headers=family).status_code == 403
    assert client.get("/api/v1/connections/ai").status_code == 401 and client.put("/api/v1/connections/ai", json=body).status_code == 401
