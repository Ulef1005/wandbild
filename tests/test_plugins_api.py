"""Plug-in routes (#25 slice 2): the list, the config plug-in's add, replace, delete and test, folder plug-ins refused,
Admin writes and Family reads, a secret by name only, and a PLUGIN_ secret that no manifest declares."""
import json

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, config_store, store
from wandbild.app import app
from wandbild.plugins import configured, http

ADMIN = {"Authorization": "Bearer test-token"}
KEY = "k3y-VALUE-77aa"
BODY = {"name": "Pollen", "url": "https://pollen.example.org/api?city=linz", "secret": "PLUGIN_POLLEN_KEY", "interval": 3600,
        "fields": [{"path": "daily.0.max", "key": "today"}, {"path": "daily.1.max", "key": "tomorrow"}]}


@pytest.fixture
def client(monkeypatch):
    for name in ("HA_URL", "HA_LONG_LIVED_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "PLUGIN_POLLEN_KEY"):
        monkeypatch.delenv(name, raising=False)
    real = configured.address_refused
    monkeypatch.setattr(configured, "address_refused", lambda host, resolve=True: real(host, resolve=False))  # no name lookup in a test
    store.migrate()
    with TestClient(app) as test:
        yield test


@pytest.fixture
def asked(monkeypatch):
    seen = {"calls": [], "answer": json.dumps({"daily": [{"max": 4}, {"max": 7.5}]})}

    def fake(url, **kwargs):
        seen["calls"].append((url, kwargs))
        if isinstance(seen["answer"], Exception):
            raise seen["answer"]
        return seen["answer"].encode()
    monkeypatch.setattr(http, "request", fake)
    return seen


def listed(client, headers=ADMIN):
    return {item["id"]: item for item in client.get("/api/v1/plugins", headers=headers).json()["plugins"]}


def add(client, **changes):
    return client.post("/api/v1/plugins", json={**BODY, **changes}, headers=ADMIN)


def test_the_list_has_the_folder_plugins_by_kind_and_no_art_source(client):
    found = listed(client)
    assert found["calendars"]["kind"] == "standard" and found["hallway"]["kind"] == "standard"
    assert "commons" not in found
    assert {"id", "name", "kind", "interval", "old_after", "configured", "fetched_at", "old", "idle", "busy_since", "last_error"} <= set(found["calendars"])


def test_a_config_plugin_is_added_listed_read_replaced_and_deleted(client):
    made = add(client)
    assert made.status_code == 201
    entry = made.json()
    assert entry["id"] == "pollen" and entry["kind"] == "config" and entry["interval"] == 3600 and entry["old_after"] == 7200
    assert entry["secret"] == "PLUGIN_POLLEN_KEY" and entry["fields"][0] == {"path": "daily.0.max", "key": "today"}
    assert listed(client)["pollen"]["kind"] == "config" and "url" not in listed(client)["pollen"]
    assert client.get("/api/v1/plugins/pollen", headers=ADMIN).json()["url"] == BODY["url"]
    assert store.config_plugin("pollen")["body"]["name"] == "Pollen"
    renamed = client.put("/api/v1/plugins/pollen", json={**BODY, "name": "Pollen count", "interval": None}, headers=ADMIN)
    assert renamed.status_code == 200 and renamed.json()["id"] == "pollen" and renamed.json()["name"] == "Pollen count"
    assert renamed.json()["interval"] is None and listed(client)["pollen"]["on_demand"] is True
    assert client.delete("/api/v1/plugins/pollen", headers=ADMIN).json() == {"id": "pollen", "deleted": True}
    assert "pollen" not in listed(client) and store.config_plugin("pollen") is None
    assert client.get("/api/v1/plugins/pollen", headers=ADMIN).status_code == 404


def test_a_clash_is_409_and_unknown_ids_are_404(client):
    assert add(client).status_code == 201
    assert add(client).status_code == 409
    assert add(client, name="Hallway").status_code == 409
    assert add(client, name="Calendars").status_code == 409
    assert client.put("/api/v1/plugins/nothing", json=BODY, headers=ADMIN).status_code == 404
    assert client.delete("/api/v1/plugins/nothing", headers=ADMIN).status_code == 404
    assert client.post("/api/v1/plugins/nothing/test", headers=ADMIN).status_code == 404


def test_a_folder_plugin_cannot_be_replaced_deleted_or_tested_with_a_body(client, asked):
    assert client.put("/api/v1/plugins/hallway", json=BODY, headers=ADMIN).status_code == 409
    assert client.delete("/api/v1/plugins/hallway", headers=ADMIN).status_code == 409
    assert client.post("/api/v1/plugins/hallway/test", json=BODY, headers=ADMIN).status_code == 422
    assert client.post("/api/v1/plugins/hallway/test?save=true", headers=ADMIN).status_code == 422
    assert asked["calls"] == []


def test_a_standard_plugin_is_test_fetched_with_its_stored_settings_and_nothing_is_saved(client, monkeypatch):
    monkeypatch.setattr(app.state.plugins.plugins["hallway"].module, "fetch", lambda settings, now: {"birthday": "Mia"})
    answer = client.post("/api/v1/plugins/hallway/test", headers=ADMIN)
    assert answer.status_code == 200 and answer.json() == {"ok": True, "error": None, "values": {"birthday": "Mia"}, "fetched_at": None}
    assert store.plugin("hallway") is None


def test_a_failing_standard_plugin_is_ok_false_and_its_secret_is_cut_out(client, monkeypatch):
    def fail(settings, now):
        raise RuntimeError(f"the server refused {KEY}")
    config_store.put_secret("HA_LONG_LIVED_TOKEN", KEY)
    monkeypatch.setattr(app.state.plugins.plugins["calendars"].module, "fetch", fail)
    answer = client.post("/api/v1/plugins/calendars/test", headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["ok"] is False and answer.json()["values"] is None
    assert KEY not in answer.text and "***" in answer.json()["error"]


def test_a_standard_plugin_without_its_settings_answers_ok_false_not_a_server_error(client):
    answer = client.post("/api/v1/plugins/hallway/test", headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["ok"] is False


def test_the_vault_plugin_and_an_art_source_are_not_test_fetched(client):
    assert client.post("/api/v1/plugins/vault/test", headers=ADMIN).status_code == 409
    assert client.post("/api/v1/plugins/commons/test", headers=ADMIN).status_code == 409
    assert client.post("/api/v1/plugins/hallway/test", headers={}).status_code == 401


@pytest.mark.parametrize("changes,text", [
    ({"url": "http://pollen.example.org/"}, "https only"),
    ({"url": "https://127.0.0.1/x"}, "refused"),
    ({"secret": "TELEGRAM_BOT_TOKEN"}, "PLUGIN_"),
    ({"fields": []}, "fields"),
    ({"name": ""}, "name"),
])
def test_a_body_that_does_not_pass_is_422_with_the_reason_and_nothing_is_stored(client, changes, text):
    refused = add(client, **changes)
    assert refused.status_code == 422 and text in refused.json()["detail"]
    assert store.config_plugins() == [] and "pollen" not in listed(client)


def test_admin_writes_family_reads_and_no_token_is_401(client):
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert add(client).status_code == 201
    assert client.get("/api/v1/plugins", headers=family).status_code == 200
    assert client.get("/api/v1/plugins/pollen", headers=family).status_code == 200
    for call, path, kwargs in ((client.post, "/api/v1/plugins", {"json": BODY}), (client.put, "/api/v1/plugins/pollen", {"json": BODY}),
                               (client.delete, "/api/v1/plugins/pollen", {}), (client.post, "/api/v1/plugins/pollen/test", {})):
        assert call(path, headers=family, **kwargs).status_code == 403
        assert call(path, **kwargs).status_code == 401
    assert client.get("/api/v1/plugins").status_code == 401
    assert "pollen" in listed(client)


def test_the_test_fetches_once_with_the_secret_in_a_header_and_saves_nothing(client, asked):
    assert add(client).status_code == 201
    config_store.put_secret("PLUGIN_POLLEN_KEY", KEY)
    answer = client.post("/api/v1/plugins/pollen/test", headers=ADMIN)
    assert answer.status_code == 200 and answer.json() == {"ok": True, "error": None, "values": {"today": 4, "tomorrow": 7.5}, "fetched_at": None}
    url, kwargs = asked["calls"][0]
    assert url == BODY["url"] and kwargs["headers"]["Authorization"] == f"Bearer {KEY}" and KEY not in url
    assert store.plugin("pollen") is None
    assert KEY not in answer.text


def test_a_failed_test_is_ok_false_with_the_error_and_the_secret_cut_out(client, asked):
    assert add(client).status_code == 201
    config_store.put_secret("PLUGIN_POLLEN_KEY", KEY)
    asked["answer"] = http.HTTPFailed(f"the server said no to {KEY}")
    answer = client.post("/api/v1/plugins/pollen/test", headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["ok"] is False and KEY not in answer.text and "***" in answer.json()["error"]


def test_a_test_with_no_secret_set_says_so(client, asked):
    assert add(client).status_code == 201
    answer = client.post("/api/v1/plugins/pollen/test", headers=ADMIN).json()
    assert answer["ok"] is False and "PLUGIN_POLLEN_KEY" in answer["error"] and asked["calls"] == []


def test_an_unsaved_definition_is_tested_without_being_stored_and_a_bad_one_is_422(client, asked):
    answer = client.post("/api/v1/plugins/new/test", json={**BODY, "secret": None}, headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["values"] == {"today": 4, "tomorrow": 7.5}
    assert store.config_plugins() == []
    assert client.post("/api/v1/plugins/new/test", json={**BODY, "url": "http://x.example.org"}, headers=ADMIN).status_code == 422
    assert client.post("/api/v1/plugins/new/test?save=true", json=BODY, headers=ADMIN).status_code == 422


def test_fetch_now_saves_the_values_as_a_normal_fetch_and_the_list_shows_them(client, asked):
    assert add(client, secret=None).status_code == 201
    answer = client.post("/api/v1/plugins/pollen/test?save=true", headers=ADMIN).json()
    assert answer["ok"] is True and answer["values"] == {"today": 4, "tomorrow": 7.5} and answer["fetched_at"]
    assert store.plugin("pollen")[0] == {"today": 4, "tomorrow": 7.5}
    entry = listed(client)["pollen"]
    assert entry["fetched_at"] and entry["old"] is False and entry["last_error"] is None
    asked["answer"] = http.HTTPFailed("down")
    failed = client.post("/api/v1/plugins/pollen/test?save=true", headers=ADMIN).json()
    assert failed["ok"] is False and "down" in failed["error"] and store.plugin("pollen")[0] == {"today": 4, "tomorrow": 7.5}
    assert "down" in listed(client)["pollen"]["last_error"]


def test_a_secret_never_shows_a_value_in_the_plugin_routes(client):
    config_store.put_secret("PLUGIN_POLLEN_KEY", KEY)
    assert add(client).status_code == 201
    for path in ("/api/v1/plugins", "/api/v1/plugins/pollen"):
        assert KEY not in client.get(path, headers=ADMIN).text


def test_a_plugin_secret_that_no_manifest_declares_can_be_put_and_is_listed_unused(client):
    assert client.put("/api/v1/secrets/PLUGIN_POLLEN_KEY", json={"value": KEY}, headers=ADMIN).json() == {
        "name": "PLUGIN_POLLEN_KEY", "state": "set", "used_by": []}
    found = {item["name"]: item for item in client.get("/api/v1/secrets", headers=ADMIN).json()["secrets"]}
    assert found["PLUGIN_POLLEN_KEY"] == {"name": "PLUGIN_POLLEN_KEY", "state": "set", "used_by": []}
    assert KEY not in client.get("/api/v1/secrets", headers=ADMIN).text
    assert client.delete("/api/v1/secrets/PLUGIN_POLLEN_KEY", headers=ADMIN).json()["state"] == "missing"
    assert "PLUGIN_POLLEN_KEY" not in {item["name"] for item in client.get("/api/v1/secrets", headers=ADMIN).json()["secrets"]}


def test_another_unknown_secret_name_is_still_404_and_the_prefix_alone_is_422(client):
    assert client.put("/api/v1/secrets/NOT_A_SECRET", json={"value": "x"}, headers=ADMIN).status_code == 404
    assert client.put("/api/v1/secrets/PLUGIN_", json={"value": "x"}, headers=ADMIN).status_code == 404
    assert client.put("/api/v1/secrets/PLUGIN_bad-name", json={"value": "x"}, headers=ADMIN).status_code in (404, 422)
    assert config_store.PLUGIN_PREFIX == configured.SECRET_PREFIX


def test_a_malformed_plugin_secret_name_is_404_on_every_verb_never_a_500(client):
    for name in ("PLUGIN_bad-name", "PLUGIN_a.b", "PLUGIN_" + "x" * 80):
        assert client.put(f"/api/v1/secrets/{name}", json={"value": "x"}, headers=ADMIN).status_code == 404
        assert client.delete(f"/api/v1/secrets/{name}", headers=ADMIN).status_code == 404


def test_a_second_create_of_the_same_id_is_409_in_the_store_too_and_delete_forgets_the_data(client, asked):
    assert add(client, secret=None).status_code == 201
    with pytest.raises(Exception):
        store.save_config_plugin("pollen", BODY, new=True)
    client.post("/api/v1/plugins/pollen/test?save=true", headers=ADMIN)
    assert store.plugin("pollen") is not None
    client.delete("/api/v1/plugins/pollen", headers=ADMIN)
    assert store.plugin("pollen") is None
    assert add(client, secret=None).status_code == 201 and listed(client)["pollen"]["fetched_at"] is None


def test_a_replace_forgets_what_the_old_definition_fetched(client, asked):
    assert add(client, secret=None).status_code == 201
    client.post("/api/v1/plugins/pollen/test?save=true", headers=ADMIN)
    assert store.plugin("pollen") is not None
    client.put("/api/v1/plugins/pollen", json={**BODY, "secret": None, "name": "Pollen 2"}, headers=ADMIN)
    assert store.plugin("pollen") is None


def test_a_stored_row_the_runner_skipped_can_still_be_deleted(client):
    store.save_config_plugin("ghost", {**BODY, "url": "http://not-https.example.org"})  # no longer passes the check: not loaded
    assert "ghost" not in listed(client)
    assert client.delete("/api/v1/plugins/ghost", headers=ADMIN).json() == {"id": "ghost", "deleted": True}
    assert store.config_plugin("ghost") is None


def test_a_huge_number_is_no_value_and_fetch_now_still_answers(client, asked):
    assert add(client, secret=None).status_code == 201
    asked["answer"] = '{"daily": [{"max": 1e999}, {"max": 2}]}'
    answer = client.post("/api/v1/plugins/pollen/test?save=true", headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["values"] == {"today": None, "tomorrow": 2}


def test_delete_is_409_while_a_plan_uses_the_plugin_naming_where_and_the_detail_lists_it(client):
    import json as _json
    assert add(client, secret=None).status_code == 201
    plan = {"screens": {"evening": {"kind": "screen", "template": "art-1-3-right-2col", "blocks": [[{"block": "plain", "plugin": "pollen"}], [{"block": "bin"}]]}}}
    with store.connect() as connection:
        connection.execute("INSERT INTO playlists(name, body) VALUES ('Main', ?)", (_json.dumps(plan),))
    refused = client.delete("/api/v1/plugins/pollen", headers=ADMIN)
    assert refused.status_code == 409 and "plan Main, screen evening" in refused.json()["detail"]
    assert store.config_plugin("pollen") is not None and "pollen" in listed(client)
    assert client.get("/api/v1/plugins/pollen", headers=ADMIN).json()["used_in"] == ["plan Main, screen evening"]
    with store.connect() as connection:
        connection.execute("DELETE FROM playlists WHERE name='Main'")
    assert client.get("/api/v1/plugins/pollen", headers=ADMIN).json()["used_in"] == []
    assert client.delete("/api/v1/plugins/pollen", headers=ADMIN).status_code == 200


def test_one_damaged_screen_does_not_hide_a_later_use_from_the_delete_guard(client):
    import json as _json
    assert add(client, secret=None).status_code == 201
    plan = {"screens": {"a": {"kind": "screen", "template": "art-1-3-right-2col", "blocks": 3},
                        "b": {"kind": "screen", "template": "art-1-3-right-2col", "blocks": [[{"block": "plain", "plugin": "pollen"}]]}}}
    with store.connect() as connection:
        connection.execute("INSERT INTO playlists(name, body) VALUES ('Main', ?)", (_json.dumps(plan),))
    refused = client.delete("/api/v1/plugins/pollen", headers=ADMIN)
    assert refused.status_code == 409 and "plan Main, screen b" in refused.json()["detail"]


def test_the_error_of_a_test_cuts_out_the_secrets_the_plan_names(client, monkeypatch):
    from wandbild.plugins import calendars
    config_store.put_secret("WANDBILD_CAL_SCHULE", KEY)
    monkeypatch.setattr(calendars, "config", lambda house=None: ([{"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}], (), ()))

    def fail(settings, now):
        raise RuntimeError(f"cannot read https://calendar.example.org/{KEY}.ics")
    monkeypatch.setattr(app.state.plugins.plugins["calendars"].module, "fetch", fail)
    answer = client.post("/api/v1/plugins/calendars/test", headers=ADMIN)
    assert answer.json()["ok"] is False and KEY not in answer.text and "***" in answer.json()["error"]


def test_a_plugin_that_exits_or_runs_already_answers_ok_false(client, monkeypatch):
    def leave(settings, now):
        raise SystemExit(1)
    monkeypatch.setattr(app.state.plugins.plugins["hallway"].module, "fetch", leave)
    answer = client.post("/api/v1/plugins/hallway/test", headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["ok"] is False and "exited" in answer.json()["error"]
    state = app.state.plugins._state["hallway"]
    assert state.busy_since is None
    state.busy_since = app.state.plugins.clock()
    busy = client.post("/api/v1/plugins/hallway/test", headers=ADMIN).json()
    assert busy["ok"] is False and "already running" in busy["error"]
