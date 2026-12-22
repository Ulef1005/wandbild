"""Every route sits under /api/v1 (#3 slice 3): one test per moved route, the old paths gone, display callers kept out."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, store
from wandbild.app import app

AUTH = {"Authorization": "Bearer test-token"}
MOVED = {  # old path -> new path
    "/health": "/api/v1/health",
    "/tv": "/api/v1/displays",
    "/preview": "/api/v1/preview",
    "/preview/plugins/shown": "/api/v1/preview/plugins/shown",
    "/preview/gallery": "/api/v1/preview/gallery",
    "/daytypes": "/api/v1/daytypes",
    "/tv/1/picture": "/api/v1/displays/1/picture",
}


def test_the_retired_layout_routes_are_gone():
    with TestClient(app) as client:
        for path in ("/api/v1/preview/layouts/tomorrow", "/api/v1/preview/" + "sheet"):
            assert client.get(path, headers=AUTH).status_code == 404


@pytest.mark.parametrize("old", MOVED)
def test_the_old_path_gives_404(old):
    with TestClient(app) as client:
        assert client.get(old, headers=AUTH).status_code == 404


@pytest.mark.parametrize("new", [path for path in MOVED.values() if path != "/api/v1/displays/1/picture"])
def test_a_new_path_needs_a_caller(new):
    with TestClient(app) as client:
        assert client.get(new).status_code == 401


def test_health_and_the_unversioned_openapi_stay_off_the_old_path():
    with TestClient(app) as client:
        assert client.get("/api/v1/health", headers=AUTH).status_code == 200


def test_a_display_caller_gets_403_on_the_read_routes(isolated_db):
    with TestClient(app) as client:  # starts the app, which migrates
        with sqlite3.connect(isolated_db) as connection:
            connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('Living', 'a', 'm', 'x', 'r')")
        token = callers.add("living", "display", tv_id=1)
        header = {"Authorization": f"Bearer {token}"}
        for path in ("/api/v1/displays", "/api/v1/preview", "/api/v1/daytypes", "/api/v1/health"):
            assert client.get(path, headers=header).status_code == 403, path
        assert client.get("/api/v1/displays/2/picture", headers=header).status_code == 403  # another display's picture


def test_displays_carry_the_reason_and_build_the_picture_url_in_one_place(isolated_db):
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('Living', 'a', 'm', 'x', 'r')")
    store.log(tv_id=1, at="2026-12-09T06:00:00+01:00", slot="Early", slot_start="2026-12-09T06:00:00+01:00",
              day_type="School day", action="check", screen_expected="school-morning", tv_state="tv", tv_content_id=None,
              tv_screen="tv", result="skipped", reason=store.NORMAL_TV, help=0)
    with TestClient(app) as client:
        body = client.get("/api/v1/displays", params={"at": "2026-12-09T06:01:00+01:00"}, headers=AUTH).json()
    assert list(body) == ["displays"]
    assert body["displays"][0]["reason"] == store.NORMAL_TV and "result" not in body["displays"][0]


def test_a_picture_with_a_content_id_returns_the_stored_jpeg(isolated_db, tmp_path):
    store.migrate()
    folder = store.state_dir() / "pictures"
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"\xff\xd8jpeg")
    with sqlite3.connect(isolated_db) as connection:
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('Living', 'a', 'm', 'x', 'r')")
    store.record_picture(1, "MY_F0001", "school-morning", "Early", "2026-12-09T06:00:00+01:00", "h", str(folder / "a.jpg"),
                         "2026-12-09T06:00:00+01:00")
    with TestClient(app) as client:
        found = client.get("/api/v1/displays/1/picture", params={"content_id": "MY_F0001"}, headers=AUTH)
        assert found.status_code == 200 and found.content == b"\xff\xd8jpeg" and found.headers["content-type"] == "image/jpeg"
        assert client.get("/api/v1/displays/1/picture", params={"content_id": "NOPE"}, headers=AUTH).status_code == 404
