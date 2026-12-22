"""Secrets over the API (#7 slice 3): states and users, write-only, admin writes."""
import pytest
from fastapi.testclient import TestClient

from wandbild import callers, config_store, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
SENTINEL = "s3ntinel-VALUE-9f2c"


@pytest.fixture
def client(monkeypatch):
    for name in ("HA_URL", "HA_LONG_LIVED_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(name, raising=False)
    store.migrate()
    with TestClient(app) as test:
        yield test


def by_name(client, headers=ADMIN):
    return {item["name"]: item for item in client.get("/api/v1/secrets", headers=headers).json()["secrets"]}


def test_the_list_has_state_and_users_never_a_value(client):
    config_store.put_secret("TELEGRAM_BOT_TOKEN", SENTINEL)
    found = by_name(client)
    assert found["TELEGRAM_BOT_TOKEN"] == {"name": "TELEGRAM_BOT_TOKEN", "state": "set",
                                           "used_by": [{"plugin": "notice", "stopped": False}]}
    assert found["HA_LONG_LIVED_TOKEN"]["state"] == "missing"
    assert {"plugin": "calendars", "stopped": True} in found["HA_LONG_LIVED_TOKEN"]["used_by"]
    assert SENTINEL not in client.get("/api/v1/secrets", headers=ADMIN).text


def test_removing_the_ha_token_stops_the_calendars_and_setting_it_clears(client):
    config_store.put_setting("HA_URL", "http://127.0.0.1:1")
    assert client.put("/api/v1/secrets/HA_LONG_LIVED_TOKEN", json={"value": SENTINEL}, headers=ADMIN).status_code == 200
    assert {"plugin": "calendars", "stopped": False} in by_name(client)["HA_LONG_LIVED_TOKEN"]["used_by"]
    removed = client.delete("/api/v1/secrets/HA_LONG_LIVED_TOKEN", headers=ADMIN).json()
    assert removed["state"] == "missing" and {"plugin": "calendars", "stopped": True} in removed["used_by"]
    put = client.put("/api/v1/secrets/HA_LONG_LIVED_TOKEN", json={"value": SENTINEL}, headers=ADMIN)
    assert put.json()["state"] == "set" and SENTINEL not in put.text


def test_family_reads_but_every_write_is_403_and_no_token_401(client):
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert client.get("/api/v1/secrets", headers=family).status_code == 200
    for call, kwargs in ((client.put, {"json": {"value": "x"}}), (client.delete, {})):
        assert call("/api/v1/secrets/HA_LONG_LIVED_TOKEN", headers=family, **kwargs).status_code == 403
        assert call("/api/v1/secrets/HA_LONG_LIVED_TOKEN", **kwargs).status_code == 401
    assert client.get("/api/v1/secrets").status_code == 401
    assert config_store.state("HA_LONG_LIVED_TOKEN") == "missing"


def test_unknown_names_and_bad_values(client):
    assert client.put("/api/v1/secrets/NOT_A_SECRET", json={"value": "x"}, headers=ADMIN).status_code == 404
    assert client.delete("/api/v1/secrets/NOT_A_SECRET", headers=ADMIN).status_code == 404
    for body in ({"value": ""}, {"value": "a\nb"}, {"value": "x" * 5000}, {"value": "x", "extra": 1}, {}):
        assert client.put("/api/v1/secrets/HA_LONG_LIVED_TOKEN", json=body, headers=ADMIN).status_code == 422
    assert config_store.state("HA_LONG_LIVED_TOKEN") == "missing"


def test_a_lost_key_file_is_503_not_nothing_set(client):
    config_store.put_secret("HA_LONG_LIVED_TOKEN", SENTINEL)
    config_store.key_path().write_bytes(b"A" * 43 + b"=")
    assert client.get("/api/v1/secrets", headers=ADMIN).status_code == 503
    put = client.put("/api/v1/secrets/HA_LONG_LIVED_TOKEN", json={"value": "new"}, headers=ADMIN)
    assert put.status_code == 200 and put.json()["state"] == "set"  # saving again under the key now in place heals it
    assert client.get("/api/v1/secrets", headers=ADMIN).status_code == 200


def test_a_broken_plugin_does_not_break_the_list(client, monkeypatch):
    plugin = app.state.plugins.plugins["calendars"]
    monkeypatch.setattr(type(plugin), "configured", lambda self: 1 / 0)
    found = by_name(client)
    assert {"plugin": "calendars", "stopped": True} in found["HA_LONG_LIVED_TOKEN"]["used_by"]


def test_a_value_in_the_environment_counts_as_set(client, monkeypatch):
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", SENTINEL)
    assert by_name(client)["HA_LONG_LIVED_TOKEN"]["state"] == "set"
    assert SENTINEL not in client.get("/api/v1/secrets", headers=ADMIN).text
