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

from wandbild import config_store, connections, imports, store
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
