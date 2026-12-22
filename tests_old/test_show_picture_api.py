"""POST /api/v1/displays/{id}/show/picture: Show now with an uploaded picture (#84 slice 2c)."""
import io
import os
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from wandbild import callers, engine, playlist, store, upload
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
WHEN = datetime(2026, 12, 9, 6, 10, tzinfo=playlist.TZ)
NIGHT = datetime(2026, 12, 9, 22, 30, tzinfo=playlist.TZ)


@pytest.fixture
def client():
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()}})
    with TestClient(app) as test:
        app.state.engine = None
        yield test
    app.state.engine = None


def machine(now=WHEN):
    app.state.engine = made = engine.Engine(lambda tv: None, lambda slot, tv: None, clock=lambda: now,
                                            lookup=lambda at=None: None)
    return made


def display(client, resolution="1920x1080"):
    return client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": resolution,
                                                 "plan": "main"}, headers=ADMIN).json()["id"]


def png(size=(200, 100)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


def send(client, tv, data=None, query="", kind="image/png", headers=ADMIN):
    return client.post(f"/api/v1/displays/{tv}/show/picture{query}", content=png() if data is None else data,
                       headers={**headers, "Content-Type": kind})


def stored(tv):
    return next(row for row in store.tvs() if row["id"] == tv)


def test_a_picture_is_held_and_the_engine_is_woken(client):
    made = machine()
    tv = display(client)
    response = send(client, tv, query="?hold=30")
    assert response.status_code == 202 and response.json()["queued"] is True
    assert datetime.fromisoformat(response.json()["hold_until"]) == WHEN + timedelta(minutes=30)
    sha = stored(tv)["hold"].split('"')[3]
    assert stored(tv)["hold"] == '{"upload": "%s"}' % sha
    assert Image.open(upload.file_for(sha)).size == (1920, 1080)
    assert made._asked == {tv}


def test_without_hold_it_stays_until_the_slot_ends(client):
    machine()
    tv = display(client)
    until = datetime.fromisoformat(send(client, tv).json()["hold_until"])
    assert until == datetime.fromisoformat(playlist.showing(playlist.load_sample(), WHEN)["end"])


def test_a_jpeg_is_accepted(client):
    machine()
    tv = display(client)
    out = io.BytesIO()
    Image.new("RGB", (50, 50), (0, 0, 255)).save(out, "JPEG")
    assert send(client, tv, out.getvalue(), kind="image/jpeg").status_code == 202


def test_a_new_picture_replaces_the_hold(client):
    machine()
    tv = display(client)
    send(client, tv)
    first = stored(tv)["hold"]
    other = io.BytesIO()
    Image.new("RGB", (60, 60), (1, 200, 1)).save(other, "PNG")
    send(client, tv, other.getvalue())
    assert stored(tv)["hold"] != first


@pytest.mark.parametrize("query", ["?hold=0", "?hold=1441", "?hold=-5", "?hold=abc", "?hold=1.5", "?hold=%E2%91%A0", "?hold=999999999"])
def test_a_bad_hold_is_422_and_nothing_is_stored(client, query):
    machine()
    tv = display(client)
    assert send(client, tv, query=query).status_code == 422
    assert stored(tv)["hold"] is None


def test_tonight_is_accepted(client):
    machine()
    tv = display(client)
    assert send(client, tv, query="?hold=tonight").status_code == 202


def test_other_content_types_are_415(client):
    machine()
    tv = display(client)
    for kind in ("image/gif", "image/svg+xml", "text/html", "application/json", "application/octet-stream"):
        assert send(client, tv, kind=kind).status_code == 415
    assert client.post(f"/api/v1/displays/{tv}/show/picture", content=png(), headers=ADMIN).status_code in (415, 422)
    assert stored(tv)["hold"] is None


def test_a_gif_sent_as_png_is_415_by_its_bytes(client):
    machine()
    tv = display(client)
    assert send(client, tv, b"GIF89a" + b"\0" * 50).status_code == 415


def test_html_named_jpeg_is_refused(client):
    machine()
    tv = display(client)
    assert send(client, tv, b"<html><script>1</script></html>", kind="image/jpeg").status_code in (415, 422)
    assert stored(tv)["hold"] is None


def test_a_broken_picture_is_422(client):
    machine()
    tv = display(client)
    assert send(client, tv, b"\x89PNG\r\n\x1a\n" + b"junk" * 30).status_code == 422
    assert stored(tv)["hold"] is None


def test_over_20_mb_is_413_by_stream_and_by_declared_length(client, monkeypatch):
    machine()
    tv = display(client)
    big = b"\x89PNG\r\n\x1a\n" + b"\0" * upload.MAX_BYTES
    assert send(client, tv, big).status_code == 413
    monkeypatch.setattr(upload, "MAX_BYTES", 1000)
    assert send(client, tv, png() + b"\0" * 2000).status_code == 413
    assert stored(tv)["hold"] is None
    assert not list((upload.folder()).glob("upload-*"))


def test_an_off_slot_is_409_before_the_body_is_read(client):
    machine(NIGHT)
    tv = display(client)
    assert send(client, tv).status_code == 409
    assert stored(tv)["hold"] is None


def test_no_engine_is_503_a_missing_display_404_and_no_plan_409(client):
    tv = display(client)
    assert send(client, tv).status_code == 503
    machine()
    assert send(client, 999).status_code == 404
    other = client.post("/api/v1/displays", json={"name": "Bad", "adapter": "web", "resolution": "1920x1080"},
                        headers=ADMIN).json()["id"]
    assert send(client, other).status_code == 409


def test_a_display_without_a_usable_size_is_422(client):
    machine()
    tv = display(client)
    import sqlite3
    from contextlib import closing
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET resolution='wide' WHERE id=?", (tv,))
    assert send(client, tv).status_code == 422


def test_family_display_and_anonymous_callers_are_refused(client):
    machine()
    tv = display(client)
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert send(client, tv, headers=family).status_code == 403
    assert send(client, tv, headers={}).status_code == 401
    assert stored(tv)["hold"] is None
    assert not list(upload.folder().glob("upload-*"))


def test_the_answer_is_not_cached(client):
    machine()
    tv = display(client)
    assert send(client, tv).headers["cache-control"] == "no-store"


def test_a_chunked_body_is_stopped_at_the_limit(client, monkeypatch):
    machine()
    tv = display(client)
    monkeypatch.setattr(upload, "MAX_BYTES", 1000)

    def chunks():
        for _ in range(10):
            yield b"\x89PNG" + b"\0" * 396  # no Content-Length: chunked transfer

    response = client.post(f"/api/v1/displays/{tv}/show/picture", content=chunks(),
                           headers={**ADMIN, "Content-Type": "image/png"})
    assert response.status_code == 413 and stored(tv)["hold"] is None


def test_a_display_retired_meanwhile_is_404(client):
    machine()
    tv = display(client)
    client.delete(f"/api/v1/displays/{tv}", headers=ADMIN)
    assert send(client, tv).status_code == 404


def test_a_bad_size_is_refused_before_the_body_is_read(client, monkeypatch):
    machine()
    tv = display(client)
    from contextlib import closing
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET resolution='wide' WHERE id=?", (tv,))
    monkeypatch.setattr(upload, "make", lambda *a, **k: pytest.fail("the body was decoded"))
    assert send(client, tv).status_code == 422


def test_a_full_picture_folder_is_503(client, monkeypatch):
    machine()
    tv = display(client)

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(upload, "make", full)
    assert send(client, tv).status_code == 503 and stored(tv)["hold"] is None


def test_the_hold_starts_when_the_picture_is_ready(client, monkeypatch):
    made = machine()
    tv = display(client)
    real = upload.make

    def slow(*args, **kwargs):
        made.clock = lambda: WHEN + timedelta(minutes=5)  # reading and decoding took five minutes
        return real(*args, **kwargs)

    monkeypatch.setattr(upload, "make", slow)
    until = datetime.fromisoformat(send(client, tv, query="?hold=30").json()["hold_until"])
    assert until == WHEN + timedelta(minutes=35)
