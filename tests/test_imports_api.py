"""The import routes (#282, #18 slice 3): upload a picture or a zip, read the progress. The worker is stubbed here;
the job itself is tested in test_imports.py."""
import io
import json
import zipfile
from contextlib import closing
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from wandbild import ai, config_store, connections, imports, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}


def jpeg(colour=(200, 30, 30)):
    out = io.BytesIO()
    Image.new("RGB", (60, 40), colour).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    (tmp_path / "state").mkdir()
    monkeypatch.setattr(imports, "kick", lambda **_: None)  # no worker thread, no provider call
    store.migrate()
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def test_a_picture_becomes_a_queued_import_with_one_item(client):
    answer = client.post("/api/v1/imports?name=Rain.jpg", content=jpeg(), headers={**ADMIN, "Content-Type": "image/jpeg"})
    assert answer.status_code == 202 and answer.headers["cache-control"] == "no-store"
    body = answer.json()
    assert body["state"] == "queued" and body["source"] == "upload" and body["counts"]["waiting"] == 1
    assert [item["name"] for item in body["items"]] == ["Rain.jpg"]
    assert client.get(f"/api/v1/imports/{body['id']}", headers=ADMIN).json() == body


def test_a_zip_is_read_by_its_content_whatever_the_header_says(client):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("a.jpg", jpeg())
        archive.writestr("notes.txt", b"hi")
        archive.writestr("b.jpg", jpeg((1, 2, 3)))
    answer = client.post("/api/v1/imports?name=pack.zip", content=out.getvalue(), headers={**ADMIN, "Content-Type": "text/plain"})
    body = answer.json()
    assert answer.status_code == 202 and body["source"] == "zip" and body["counts"]["waiting"] == 2


def test_a_file_that_is_not_a_picture_is_an_item_with_an_error_not_a_refused_upload(client):
    answer = client.post("/api/v1/imports?name=x.pdf", content=b"%PDF-1.4 nothing", headers=ADMIN)
    body = answer.json()
    assert answer.status_code == 202 and body["counts"]["failed"] == 1 and body["items"][0]["error"]


def test_an_empty_body_and_an_unknown_import_are_refused(client):
    assert client.post("/api/v1/imports", content=b"", headers=ADMIN).status_code == 422
    assert client.get("/api/v1/imports/999", headers=ADMIN).status_code == 404


def test_a_body_over_the_cap_is_413(client, monkeypatch):
    from wandbild import app as module
    monkeypatch.setattr(module, "IMPORT_BYTES", 100)
    assert client.post("/api/v1/imports", content=b"x" * 101, headers=ADMIN).status_code == 413
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT COUNT(*) FROM imports").fetchone()[0] == 0


def test_only_an_admin_may_import_or_read_an_import(client):
    assert client.post("/api/v1/imports", content=jpeg()).status_code in (401, 403)
    assert client.get("/api/v1/imports/1").status_code in (401, 403)


def test_a_refused_zip_leaves_no_import_behind(client, monkeypatch):
    monkeypatch.setattr(imports, "MAX_ENTRIES", 1)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("a.jpg", jpeg())
        archive.writestr("b.jpg", jpeg((1, 2, 3)))
    assert client.post("/api/v1/imports", content=out.getvalue(), headers=ADMIN).status_code == 422
    with closing(store.connect()) as connection:
        assert connection.execute("SELECT COUNT(*) FROM imports").fetchone()[0] == 0


def test_the_worker_runs_every_queued_import_once_and_ends(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()
    connections.save_ai("openrouter", "m/one", None)
    config_store.put_secret(connections.AI_KEY, "sk-secret-key")
    seen = []

    def reply(url, headers, body):
        seen.append(body)
        text = json.dumps({"words": ["rain"], "family": "ok"})
        return json.dumps({"choices": [{"message": {"content": text}}], "usage": {"cost": 0.01}}).encode()
    first, second = imports.begin("upload"), imports.begin("upload")
    imports.stage(first, "a.jpg", jpeg())
    imports.stage(second, "b.jpg", jpeg((9, 9, 9)))
    imports.kick(transport=reply, now=datetime(2026, 12, 14, 12, tzinfo=timezone.utc))
    imports._worker.join(timeout=60)
    assert len(seen) == 2 and imports.status(first)["state"] == "done" and imports.status(second)["state"] == "done"
    assert imports._worker is None


def test_an_import_still_being_staged_is_left_alone_by_the_worker_and_swept_at_boot(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()
    job = imports.begin("upload", staging=True)
    imports.stage(job, "a.jpg", jpeg())
    seen = []
    imports.kick(transport=lambda *a: seen.append(a))
    imports._worker and imports._worker.join(timeout=30)
    assert not seen and imports.status(job)["state"] == "paused" and imports.status(job)["pause_reason"] == "staging"
    imports.sweep_staging()
    assert imports.status(job) is None and not (tmp_path / "state" / "imports" / str(job)).exists()


def test_a_huge_import_id_is_404_not_500(client):
    assert client.get("/api/v1/imports/9223372036854775808", headers=ADMIN).status_code == 404


def test_a_crash_in_the_job_fails_that_import_and_removes_its_files(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()
    job = imports.begin("upload")
    imports.stage(job, "a.jpg", jpeg())

    def boom(*args, **kwargs):
        raise RuntimeError("store went away")
    monkeypatch.setattr(imports, "run", boom)
    imports.kick()
    imports._worker and imports._worker.join(timeout=30)
    found = imports.status(job)
    assert found["state"] == "failed" and found["counts"]["failed"] == 1 and not (tmp_path / "state" / "imports" / str(job)).exists()


@pytest.fixture
def home_db(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()


def _paused(reason, stamp="2026-12-14T12:00:00+01:00"):
    job = imports.begin("upload")
    imports.stage(job, "a.jpg", jpeg((job, 1, 1)))
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE imports SET state = 'paused', pause_reason = ?, updated_at = ? WHERE id = ?", (reason, stamp, job))
    return job


def test_resume_queues_a_paused_import_and_refuses_the_others(client):
    paused = _paused("key")
    answer = client.post(f"/api/v1/imports/{paused}/resume", headers=ADMIN)
    assert answer.status_code == 202 and answer.json()["state"] == "queued" and answer.json()["pause_reason"] is None
    assert client.post(f"/api/v1/imports/{paused}/resume", headers=ADMIN).status_code == 409  # queued now
    done = imports.begin("upload")
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE imports SET state = 'done' WHERE id = ?", (done,))
    assert client.post(f"/api/v1/imports/{done}/resume", headers=ADMIN).status_code == 409
    staging = imports.begin("upload", staging=True)
    assert client.post(f"/api/v1/imports/{staging}/resume", headers=ADMIN).status_code == 409
    assert client.post("/api/v1/imports/999/resume", headers=ADMIN).status_code == 404
    assert client.post("/api/v1/imports/9223372036854775808/resume", headers=ADMIN).status_code == 404
    assert client.post(f"/api/v1/imports/{paused}/resume").status_code in (401, 403)


def test_resume_after_the_cap_is_raised_finishes_and_while_it_holds_pauses_again(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()
    connections.save_ai("openrouter", "m/one", None)
    config_store.put_secret(connections.AI_KEY, "sk-secret-key")
    now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
    ai.record(now, 1, 1, 4.99)  # 4.99 of 5 spent: the next call would pass the cap
    seen = []

    def reply(url, headers, body):
        seen.append(body)
        text = json.dumps({"words": ["rain"], "family": "ok"})
        return json.dumps({"choices": [{"message": {"content": text}}], "usage": {"cost": 0.01}}).encode()
    job = imports.begin("upload")
    imports.stage(job, "a.jpg", jpeg())
    assert imports.run(job, transport=reply, now=now)["pause_reason"] == "cap"
    imports.resume(job, now=now)
    assert imports.run(job, transport=reply, now=now)["pause_reason"] == "cap" and not seen  # the cause still holds
    connections.save_limits({"cap_eur": 20})
    imports.resume(job, now=now)
    assert imports.run(job, transport=reply, now=now)["state"] == "done" and len(seen) == 1


def test_the_cap_pause_ends_by_itself_in_the_next_month_and_no_other_pause_does(home_db):
    capped, keyed = _paused("cap", "2026-11-30T23:00:00+01:00"), _paused("key", "2026-11-30T23:00:00+01:00")
    same_month = _paused("cap", "2026-12-02T10:00:00+01:00")
    assert imports.resume_capped(now=datetime(2026, 12, 14, 12, tzinfo=timezone.utc)) == 1
    assert imports.status(capped)["state"] == "queued" and imports.status(keyed)["state"] == "paused"
    assert imports.status(same_month)["state"] == "paused"


def test_cap_and_prices_are_read_and_set_by_name(client):
    first = client.get("/api/v1/connections/ai", headers=ADMIN).json()["limits"]
    assert first == {"cap_eur": 5.0, "price_in_eur": None, "price_out_eur": None}
    answer = client.put("/api/v1/connections/ai/limits", json={"cap_eur": 12, "price_in_eur": 3, "price_out_eur": 15.5}, headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["limits"] == {"cap_eur": 12.0, "price_in_eur": 3.0, "price_out_eur": 15.5}
    answer = client.put("/api/v1/connections/ai/limits", json={"price_in_eur": None}, headers=ADMIN)
    assert answer.json()["limits"] == {"cap_eur": 12.0, "price_in_eur": None, "price_out_eur": 15.5}  # only what was sent changes
    assert client.put("/api/v1/connections/ai/limits", json={"cap_eur": -1}, headers=ADMIN).status_code == 422
    assert client.put("/api/v1/connections/ai/limits", json={"price_out_eur": 1e9}, headers=ADMIN).status_code == 422
    assert client.put("/api/v1/connections/ai/limits", json={"cap": 1}, headers=ADMIN).status_code == 422
    assert client.put("/api/v1/connections/ai/limits", json={"cap_eur": 1}).status_code in (401, 403)


def test_a_cap_pause_a_click_already_took_is_not_queued_again_by_the_watch(home_db):
    job = _paused("cap", "2026-11-30T23:00:00+01:00")
    imports.resume(job)
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE imports SET state = 'paused', pause_reason = 'key' WHERE id = ?", (job,))  # the worker paused it anew
    assert imports.resume_capped(now=datetime(2026, 12, 14, 12, tzinfo=timezone.utc)) == 0
    assert imports.status(job)["pause_reason"] == "key"
    with pytest.raises(imports.NotPaused):
        imports.resume(imports.begin("upload"))  # queued, not paused


def test_a_price_in_the_environment_that_is_not_a_number_does_not_break_the_status(client, monkeypatch):
    monkeypatch.setenv("AI_PRICE_IN_EUR", "nan")
    monkeypatch.setenv("AI_PRICE_OUT_EUR", "-5")
    answer = client.get("/api/v1/connections/ai", headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["limits"]["price_in_eur"] is None and answer.json()["limits"]["price_out_eur"] is None


def test_the_list_has_the_last_twenty_newest_first_without_one_still_being_put_in(client):
    first = client.post("/api/v1/imports?name=a.jpg", content=jpeg(), headers=ADMIN).json()["id"]
    staging = imports.begin("upload", staging=True)
    for number in range(2, 25):
        client.post("/api/v1/imports?name=b.jpg", content=jpeg((number, 9, 9)), headers=ADMIN)
    listed = client.get("/api/v1/imports", headers=ADMIN).json()["imports"]
    ids = [row["id"] for row in listed]
    assert len(ids) == 20 and ids == sorted(ids, reverse=True) and first not in ids and staging not in ids
    assert set(listed[0]) == {"id", "source", "state", "pause_reason", "created_at", "updated_at", "counts", "total"}
    assert listed[0]["total"] == 1 and listed[0]["counts"]["waiting"] == 1


def test_only_an_admin_lists_imports(client):
    assert client.get("/api/v1/imports").status_code == 401


def test_a_kind_is_stored_for_the_import_and_a_bad_kind_is_422_and_leaves_nothing(client):
    bad = client.post("/api/v1/imports?name=a.jpg&kind=painting", content=jpeg(), headers=ADMIN)
    assert bad.status_code == 422 and client.get("/api/v1/imports", headers=ADMIN).json()["imports"] == []
    good = client.post("/api/v1/imports?name=a.jpg&kind=poster", content=jpeg(), headers=ADMIN)
    assert good.status_code == 202 and imports._kind(good.json()["id"], None) == "poster"
    assert good.json()["with_mat"] == 0 and good.json()["to_review"] == 0
