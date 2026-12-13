"""GET /api/v1/displays/{id}/picture for a pull display's screen (#52 slice 2)."""
import logging

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, playlist, store
from wandbild.app import app
from wandbild.displays import web
from wandbild.logfilter import NoQuery

ADMIN = {"Authorization": "Bearer test-token"}


@pytest.fixture
def world(tmp_path):
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()},
                "tvs": [{"name": name, "address": f"web:{name}", "model": "Web screen", "adapter": "web",
                         "resolution": "1920x1080", "playlist": "main"} for name in ("Flur", "Kueche")]})
    web.forget()
    tokens = {1: callers.add("flur", "display", tv_id=1), 2: callers.add("kueche", "display", tv_id=2)}
    yield tokens
    web.forget()


def select(tmp_path, tv_id=1, content_id="web-a", data=b"JPEGDATA"):
    folder = store.state_dir() / "pictures"
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{content_id}.jpg"
    file.write_bytes(data)
    import hashlib
    store.record_picture(tv_id, content_id, "screen", "Early", "2026-12-09T06:00:00+01:00",
                         hashlib.sha256(data).hexdigest(), str(file), "2026-12-09T06:00:00+01:00")
    store.log(None, tv_id=tv_id, slot="Early", slot_start="2026-12-09T06:00:00+01:00", day_type="school",
              at="2026-12-09T06:00:00+01:00", action="select", result="ok", tv_content_id=content_id)
    return hashlib.sha256(data).hexdigest()


def get(client, tv_id, token=None, query="", **headers):
    auth = {"Authorization": f"Bearer {token}"} if token else {}
    return client.get(f"/api/v1/displays/{tv_id}/picture{query}", headers={**auth, **headers})


def test_404_before_the_first_select_is_not_cached_and_still_checks_in(world, tmp_path):
    with TestClient(app) as client:
        found = get(client, 1, world[1])
        assert found.status_code == 404 and found.headers["cache-control"] == "no-store"
    assert web._seen[1][1] is None  # the screen holds nothing yet, but it did ask


def test_every_if_none_match_line_counts(world, tmp_path):
    sha = select(tmp_path)
    with TestClient(app) as client:
        found = client.get("/api/v1/displays/1/picture", headers=[("authorization", f"Bearer {world[1]}"),
                                                                    ("if-none-match", '"stale"'),
                                                                    ("if-none-match", f'"{sha}"')])
        assert found.status_code == 304


def test_a_user_token_in_the_query_provisions_and_records_nothing(world, tmp_path, monkeypatch):
    monkeypatch.setenv("APP_TOKEN_NEWADMIN", "env-secret")
    select(tmp_path)
    with TestClient(app) as client:
        assert get(client, 1, None, "?token=env-secret").status_code == 401
        assert get(client, 1, None, "?token=test-token").status_code == 401
    assert all(row["name"] not in ("NEWADMIN", "TEST") for row in callers.listing())


def test_200_with_an_etag_then_304_with_an_empty_body(world, tmp_path):
    sha = select(tmp_path)
    with TestClient(app) as client:
        first = get(client, 1, world[1])
        assert first.status_code == 200 and first.content == b"JPEGDATA" and first.headers["etag"] == f'"{sha}"'
        assert first.headers["cache-control"] == "no-cache, private" and first.headers["referrer-policy"] == "no-referrer"
        second = get(client, 1, world[1], **{"If-None-Match": f'"{sha}"'})
        assert second.status_code == 304 and second.content == b""
        assert get(client, 1, world[1], **{"If-None-Match": '"other"'}).status_code == 200


def test_a_new_selected_picture_replaces_the_old_one(world, tmp_path):
    select(tmp_path, content_id="web-a", data=b"A")
    sha = select(tmp_path, content_id="web-b", data=b"B")
    with TestClient(app) as client:
        assert get(client, 1, world[1]).content == b"B" and get(client, 1, world[1]).headers["etag"] == f'"{sha}"'


def test_no_token_is_401_also_for_a_304_request(world, tmp_path):
    sha = select(tmp_path)
    with TestClient(app) as client:
        assert get(client, 1).status_code == 401
        assert get(client, 1, None, **{"If-None-Match": f'"{sha}"'}).status_code == 401
        assert get(client, 1, "wrong", **{"If-None-Match": f'"{sha}"'}).status_code == 401


def test_another_displays_token_is_403(world, tmp_path):
    select(tmp_path)
    with TestClient(app) as client:
        assert get(client, 1, world[2]).status_code == 403


def test_the_query_token_works_here_for_a_display_and_nowhere_else(world, tmp_path):
    select(tmp_path)
    with TestClient(app) as client:
        assert get(client, 1, None, f"?token={world[1]}").status_code == 200
        assert get(client, 1, None, "?token=test-token").status_code == 401  # a user's token never travels in an address
        for path in ("/api/v1/health", "/api/v1/displays", "/api/v1/me", "/api/v1/display-types"):
            assert client.get(f"{path}?token={world[1]}").status_code == 401, path
            assert client.get(f"{path}?token=test-token").status_code == 401, path


def test_a_display_fetch_is_its_check_in_and_a_user_fetch_is_not(world, tmp_path):
    select(tmp_path)
    with TestClient(app) as client:
        with web.Adapter({"id": 1}).session() as adapter:
            assert adapter.read().state.value == "unknown"
        assert get(client, 1, "test-token").status_code == 200  # a user caller: current picture, no check-in
        with web.Adapter({"id": 1}).session() as adapter:
            assert adapter.read().state.value == "unknown"
        assert get(client, 1, world[1], **{"If-None-Match": "*"}).status_code == 304
        with web.Adapter({"id": 1}).session() as adapter:
            assert adapter.read().state.value == "art" and adapter.read().content_id == "web-a"


def test_a_user_caller_still_gets_a_thumbnail_by_content_id(world, tmp_path):
    select(tmp_path)
    with TestClient(app) as client:
        found = client.get("/api/v1/displays/1/picture?content_id=web-a", headers=ADMIN)
        assert found.status_code == 200 and found.headers["cache-control"] == "private, max-age=3600"
        assert client.get("/api/v1/displays/1/picture?content_id=nope", headers=ADMIN).status_code == 404


def test_no_log_line_holds_the_query_or_the_token(world, tmp_path, caplog):
    select(tmp_path)
    caplog.set_level(logging.DEBUG)
    with TestClient(app) as client:
        get(client, 1, None, f"?token={world[1]}")
        get(client, 1, None, "?token=wrong")
        get(client, 2, None, f"?token={world[1]}")
    text = "\n".join(record.getMessage() for record in caplog.records if record.name.startswith(("wandbild", "uvicorn")))
    assert "token=" not in text and world[1] not in text


def test_the_filter_cuts_the_query_from_a_uvicorn_shaped_record():
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                               ("127.0.0.1:1", "GET", "/api/v1/displays/1/picture?token=secret", "1.1", 200), None)
    NoQuery().filter(record)
    assert "token" not in record.getMessage() and "/picture " in record.getMessage()
    plain = logging.LogRecord("wandbild.access", logging.INFO, "", 0, "GET /x?token=abc -> 200", None, None)
    NoQuery().filter(plain)
    assert plain.getMessage() == "GET /x -> 200"
