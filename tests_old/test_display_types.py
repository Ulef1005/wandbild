"""GET /api/v1/display-types: the manifests of wandbild/displays/ as the admin app needs them (#51)."""
from fastapi.testclient import TestClient

from wandbild import callers, displays, store
from wandbild.app import app

AUTH = {"Authorization": "Bearer test-token"}


def test_the_list_matches_what_discovery_finds():
    with TestClient(app) as client:
        body = client.get("/api/v1/display-types", headers=AUTH).json()
    found = displays.discover()
    assert [item["id"] for item in body["display_types"]] == sorted(found)
    for item in body["display_types"]:
        manifest = found[item["id"]].manifest
        assert item["name"] == manifest.name and item["capabilities"] == manifest.capabilities.model_dump()


def test_the_frame_can_be_paired_and_says_what_it_does():
    with TestClient(app) as client:
        frame = next(item for item in client.get("/api/v1/display-types", headers=AUTH).json()["display_types"]
                     if item["id"] == "frame-2022")
    assert frame["pairing"] is True
    assert frame["capabilities"] == {"sizes": ["3840x2160"], "power": True, "read": True, "delivery": "push"}


def test_it_needs_a_caller_and_a_display_caller_is_refused():
    store.migrate()
    with TestClient(app) as client:
        assert client.get("/api/v1/display-types").status_code == 401
        import sqlite3
        with sqlite3.connect(store.database_path()) as connection:
            connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('L', 'a', 'm', 'x', 'r')")
        token = callers.add("living", "display", tv_id=1)
        assert client.get("/api/v1/display-types", headers={"Authorization": f"Bearer {token}"}).status_code == 403
