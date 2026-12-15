"""The re-tag routes (#472 slice 3): preview, start, stop. The worker is stubbed; the run is tested in test_retag.py."""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from wandbild import config_store, connections, imports, retag, store
from wandbild.app import app
from test_imports import Provider, jpeg

ADMIN = {"Authorization": "Bearer test-token"}
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone(timedelta(hours=1)))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    (tmp_path / "state").mkdir()
    monkeypatch.setattr(imports, "kick", lambda **_: None)
    store.migrate()
    connections.save_ai("openrouter", "m/one", None)
    config_store.put_secret(connections.AI_KEY, "sk-secret-key")
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def a_card():
    job = imports.begin("upload", now=NOW)
    imports.stage(job, "a.jpg", jpeg())
    return imports.run(job, transport=Provider(words=["rain"], family="ok"), now=NOW)["items"][0]["card_id"]


def test_no_baseline_means_no_new_tags_and_the_owner_picks(client):
    a_card()
    found = client.get("/api/v1/retag/preview", headers=ADMIN).json()
    assert found["tags"] == [] and found["new"] == [] and found["since"] is None and found["pictures"] == 1
    assert found["provider"] == "openrouter" and found["leaves_house"] is True and found["mode"] == "add" and found["running"] is None
    assert found["estimate_eur"] > 0 and found["cap_eur"] > 0
    assert client.post("/api/v1/retag", json={}, headers=ADMIN).status_code == 422


def test_preview_names_the_tags_asked_and_refuses_an_unknown_one(client):
    a_card()
    assert client.get("/api/v1/retag/preview?tags=snow,sea", headers=ADMIN).json()["tags"] == ["snow", "sea"]
    assert client.get("/api/v1/retag/preview?tags=nope", headers=ADMIN).status_code == 422


def test_on_device_costs_nothing_and_leaves_nothing(client):
    a_card()
    connections.save_ai("on-device", "m", "http://127.0.0.1:9")
    found = client.get("/api/v1/retag/preview?tags=snow", headers=ADMIN).json()
    assert found["leaves_house"] is False and found["estimate_eur"] == 0.0


def test_start_queues_one_item_per_picture_and_a_second_start_is_refused(client):
    card = a_card()
    answer = client.post("/api/v1/retag", json={"tags": ["snow"]}, headers=ADMIN)
    body = answer.json()
    assert answer.status_code == 202 and body["source"] == "retag" and body["state"] == "queued"
    assert [item["card_id"] for item in body["items"]] == [card]
    assert client.post("/api/v1/retag", json={"tags": ["snow"]}, headers=ADMIN).status_code == 409
    assert client.get("/api/v1/retag/preview?tags=snow", headers=ADMIN).json()["running"] == body["id"]
    assert all(item["source"] != "retag" for item in client.get("/api/v1/imports", headers=ADMIN).json()["imports"])


def test_start_refuses_unknown_tags_and_pictures_and_extra_fields(client):
    a_card()
    assert client.post("/api/v1/retag", json={"tags": ["nope"]}, headers=ADMIN).status_code == 422
    assert client.post("/api/v1/retag", json={"tags": ["snow"], "card_ids": ["zz"]}, headers=ADMIN).status_code == 422
    assert client.post("/api/v1/retag", json={"tags": ["snow"], "mode": "replace"}, headers=ADMIN).status_code == 422


def test_stop_pauses_with_its_reason_and_resume_queues_again(client):
    a_card()
    job = client.post("/api/v1/retag", json={"tags": ["snow"]}, headers=ADMIN).json()["id"]
    stopped = client.post(f"/api/v1/imports/{job}/stop", headers=ADMIN)
    assert stopped.status_code == 200 and stopped.json()["pause_reason"] == "stopped"
    assert client.post(f"/api/v1/imports/{job}/stop", headers=ADMIN).status_code == 409
    assert client.post(f"/api/v1/imports/{job}/resume", headers=ADMIN).status_code == 202
    assert client.post("/api/v1/imports/9999/stop", headers=ADMIN).status_code == 404


def test_stop_is_for_a_re_tag_only(client):
    other = client.post("/api/v1/imports?name=a.jpg", content=jpeg(), headers={**ADMIN, "Content-Type": "image/jpeg"}).json()["id"]
    assert client.post(f"/api/v1/imports/{other}/stop", headers=ADMIN).status_code == 409


def test_the_marker_moves_only_for_a_run_over_the_whole_vault(client):
    a_card()
    with closing(store.connect()) as connection, connection:
        topic = connection.execute("SELECT id FROM topics LIMIT 1").fetchone()[0]
        newest = connection.execute("SELECT MAX(id) FROM tags").fetchone()[0]
    config_store.put_setting(config_store.RETAG_LAST, json.dumps({"tag_id": newest, "at": NOW.isoformat()}))
    from wandbild import tags as tag_module
    tag_module.add_tag("sunrise", topic)
    tag_module.add_tag("sunset", topic)
    assert client.get("/api/v1/retag/preview", headers=ADMIN).json()["new"] == ["sunrise", "sunset"]
    job = client.post("/api/v1/retag", json={"tags": ["sunrise"]}, headers=ADMIN).json()["id"]
    assert json.loads((imports._home(job) / retag.PARAMS).read_text())["marker"] is None  # sunset stays new
    client.post(f"/api/v1/imports/{job}/stop", headers=ADMIN)
    imports._set(job, "done", None, None, NOW)
    full = client.post("/api/v1/retag", json={"tags": ["sunrise", "sunset"]}, headers=ADMIN).json()["id"]
    assert json.loads((imports._home(full) / retag.PARAMS).read_text())["marker"] == retag.all_tags()[-1]["id"]


def test_an_empty_tags_query_is_no_tags_and_long_items_are_refused(client):
    a_card()
    assert client.get("/api/v1/retag/preview?tags=", headers=ADMIN).json()["tags"] == []
    assert client.post("/api/v1/retag", json={"tags": ["x" * 31]}, headers=ADMIN).status_code == 422
    assert client.post("/api/v1/retag", json={"tags": ["snow"], "card_ids": ["y" * 201]}, headers=ADMIN).status_code == 422
    assert client.get("/api/v1/retag/preview?tags=" + ",".join(f"t{n}" for n in range(501)), headers=ADMIN).status_code == 422


def test_the_default_start_asks_about_the_new_tags_and_a_finished_run_moves_the_marker(client):
    a_card()
    from wandbild import tags as tag_module
    first = client.post("/api/v1/retag", json={"tags": ["snow"]}, headers=ADMIN).json()["id"]  # no baseline: the owner picks
    imports.run(first, transport=Provider(words=["snow"]), now=NOW)
    newest = retag.all_tags()[-1]["id"]
    assert retag.last() == newest  # the first whole-vault run sets the baseline
    with closing(store.connect()) as connection:
        topic = connection.execute("SELECT id FROM topics LIMIT 1").fetchone()[0]
    tag_module.add_tag("sunrise", topic)
    assert client.get("/api/v1/retag/preview", headers=ADMIN).json()["new"] == ["sunrise"]
    second = client.post("/api/v1/retag", json={}, headers=ADMIN).json()["id"]
    imports.run(second, transport=Provider(words=["sunrise"]), now=NOW)
    assert retag.last() == retag.all_tags()[-1]["id"] and retag.new_tags() == []


def test_a_re_tags_status_says_what_it_asked_and_added(client):
    a_card()
    job = client.post("/api/v1/retag", json={"tags": ["snow", "sea"]}, headers=ADMIN).json()["id"]
    imports.run(job, transport=Provider(words=["snow"]), now=NOW)
    body = client.get(f"/api/v1/imports/{job}", headers=ADMIN).json()
    assert body["state"] == "done" and body["retag"] == {"tags": ["snow", "sea"], "mode": "add", "added": {"snow": 1}}
    other = client.post("/api/v1/imports?name=a.jpg", content=jpeg(), headers={**ADMIN, "Content-Type": "image/jpeg"}).json()["id"]
    assert "retag" not in client.get(f"/api/v1/imports/{other}", headers=ADMIN).json()


def test_the_mode_is_read_and_saved_with_the_ai_limits(client):
    assert client.get("/api/v1/connections/ai", headers=ADMIN).json()["retag_mode"] == "add"
    saved = client.put("/api/v1/connections/ai/limits", json={"retag_mode": "replace"}, headers=ADMIN)
    assert saved.status_code == 200 and saved.json()["retag_mode"] == "replace"
    assert client.get("/api/v1/retag/preview", headers=ADMIN).json()["mode"] == "replace"
    assert client.put("/api/v1/connections/ai/limits", json={"retag_mode": "both"}, headers=ADMIN).status_code == 422
    assert client.put("/api/v1/connections/ai/limits", json={"retag_mode": None}, headers=ADMIN).json()["retag_mode"] == "add"
    assert client.put("/api/v1/connections/ai/limits", json={"cap_eur": 7}, headers=ADMIN).json()["retag_mode"] == "add"
