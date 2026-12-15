"""Plug-in designs (#27 slice 5): the list with needs, approval and used_in, the hash approval that a changed file loses,
Admin writes and Family reads, and the manifest's `designs`."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, config_store, designs, manifest, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
DESIGN = {"id": "bignumber", "name": "Big number", "needs": "wide", "file": "designs/big-number.html"}


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """A plug-in that brings two designs, one file each, put into the running plug-in list."""
    (tmp_path / "designs").mkdir()
    (tmp_path / "designs/big-number.html").write_text("<b>{{ value }}</b>", encoding="utf-8")
    (tmp_path / "designs/tiny.html").write_text("<i>{{ value }}</i>", encoding="utf-8")
    store.migrate()
    with TestClient(app) as client:
        found = manifest.Design(**DESIGN), manifest.Design(id="tiny", name="Tiny", needs="cell", file="designs/tiny.html")
        plugin = SimpleNamespace(name="demo", folder=tmp_path, manifest=SimpleNamespace(designs=list(found)))
        monkeypatch.setitem(app.state.plugins.plugins, "demo", plugin)
        yield client, plugin, tmp_path


def listed(client, headers=ADMIN):
    return {item["id"]: item for item in client.get("/api/v1/plugins/demo/designs", headers=headers).json()["designs"]}


def test_a_design_lists_with_what_it_needs_and_is_not_approved_at_first(demo):
    client, _, _ = demo
    found = listed(client)
    assert found["bignumber"] == {"id": "bignumber", "name": "Big number", "needs": "wide", "approved": False, "used_in": []}
    assert found["tiny"]["needs"] == "cell" and found["tiny"]["approved"] is False


def test_approve_writes_the_hash_of_the_file_and_nothing_else(demo):
    client, _, folder = demo
    answer = client.post("/api/v1/plugins/demo/designs/bignumber/approve", headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["approved"] is True and answer.json()["id"] == "bignumber"
    import hashlib
    want = hashlib.sha256((folder / "designs/big-number.html").read_bytes()).hexdigest()
    assert config_store.get("DESIGN_OK_demo_bignumber") == want
    assert config_store.get("DESIGN_OK_demo_tiny") is None and listed(client)["tiny"]["approved"] is False


def test_a_changed_file_is_unapproved_again_and_a_second_approval_takes_the_new_one(demo):
    client, _, folder = demo
    client.post("/api/v1/plugins/demo/designs/bignumber/approve", headers=ADMIN)
    (folder / "designs/big-number.html").write_text("<b>changed</b>", encoding="utf-8")
    assert listed(client)["bignumber"]["approved"] is False
    client.post("/api/v1/plugins/demo/designs/bignumber/approve", headers=ADMIN)
    assert listed(client)["bignumber"]["approved"] is True


def test_an_unknown_plugin_or_design_is_404_and_a_missing_file_is_409(demo):
    client, _, folder = demo
    assert client.get("/api/v1/plugins/nothing/designs", headers=ADMIN).status_code == 404
    assert client.post("/api/v1/plugins/nothing/designs/bignumber/approve", headers=ADMIN).status_code == 404
    assert client.post("/api/v1/plugins/demo/designs/nothing/approve", headers=ADMIN).status_code == 404
    (folder / "designs/big-number.html").unlink()
    gone = client.post("/api/v1/plugins/demo/designs/bignumber/approve", headers=ADMIN)
    assert gone.status_code == 409 and "missing" in gone.json()["detail"] and config_store.get("DESIGN_OK_demo_bignumber") is None
    assert listed(client)["bignumber"]["approved"] is False


def test_an_unreadable_file_is_409_and_a_shipped_template_is_read_as_it_is(demo, monkeypatch, tmp_path):
    client, _, folder = demo
    file = folder / "designs/big-number.html"
    file.chmod(0)
    try:
        try:
            file.read_bytes()
            unreadable = False  # an account that reads anything (root)
        except OSError:
            unreadable = True
        if unreadable:
            assert client.post("/api/v1/plugins/demo/designs/bignumber/approve", headers=ADMIN).status_code == 409
    finally:
        file.chmod(0o644)
    shipped = tmp_path / "templates"
    shipped.mkdir()
    (shipped / "wall.json").write_text(json.dumps({"area": "demo", "design": "bignumber"}), encoding="utf-8")
    from wandbild import templates
    monkeypatch.setattr(templates, "FOLDER", shipped)
    assert [item["id"] for item in listed(client)["bignumber"]["used_in"]] == ["wall"]


def test_a_plugin_without_designs_and_a_config_plugin_list_none(demo):
    client, _, _ = demo
    assert client.get("/api/v1/plugins/hallway/designs", headers=ADMIN).json() == {"designs": []}


def test_admin_approves_family_reads_and_no_token_is_401(demo):
    client, _, _ = demo
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    assert client.get("/api/v1/plugins/demo/designs", headers=family).status_code == 200
    assert client.post("/api/v1/plugins/demo/designs/bignumber/approve", headers=family).status_code == 403
    assert client.get("/api/v1/plugins/demo/designs").status_code == 401
    assert client.post("/api/v1/plugins/demo/designs/bignumber/approve").status_code == 401
    assert config_store.get("DESIGN_OK_demo_bignumber") is None


def test_used_in_names_the_templates_that_place_the_design(demo):
    client, _, _ = demo
    body = {"area": "demo", "design": "bignumber"}
    with store.connect() as connection:  # a saved template as the store holds it; slice 6 lets the editor write the key
        connection.execute("INSERT INTO templates(name, body, created_at, updated_at) VALUES (?,?,?,?)",
                           ("Demo wall", json.dumps(body), "2026-12-15T10:00:00+00:00", "2026-12-15T10:00:00+00:00"))
        connection.execute("INSERT INTO templates(name, body, created_at, updated_at) VALUES (?,?,?,?)",
                           ("Other", json.dumps({"area": "demo", "design": "tiny"}), "2026-12-15T10:00:00+00:00", "2026-12-15T10:00:00+00:00"))
    found = listed(client)
    assert [item["name"] for item in found["bignumber"]["used_in"]] == ["Demo wall"]
    assert found["bignumber"]["used_in"][0]["id"].startswith("my-") and [i["name"] for i in found["tiny"]["used_in"]] == ["Other"]


def test_a_design_fits_an_area_of_the_same_or_a_larger_size_word():
    wide = manifest.Design(**DESIGN)
    assert [designs.fits(wide, size) for size in ("cell", "wide", "full")] == [False, True, True]


PLUGIN = {"id": "example", "name": "Example", "version": "0.1.0", "wandbild": ">=0.1,<1.0", "description": "An invented source.",
          "sizes": ["cell", "wide"], "interval": 3600}


@pytest.mark.parametrize(("change", "text"), [
    ({"designs": [DESIGN, DESIGN]}, "share an id"),
    ({"designs": [{**DESIGN, "needs": "huge"}]}, "needs"),
    ({"designs": [{**DESIGN, "file": "../outside.html"}]}, "file"),
    ({"designs": [{**DESIGN, "file": "/etc/passwd"}]}, "file"),
    ({"designs": [{**DESIGN, "id": "Big"}]}, "id"),
    ({"designs": [{**DESIGN, "id": "big_number"}]}, "id"),
    ({"designs": [{**DESIGN, "colour": "red"}]}, "colour"),
    ({"id": "a" * 30, "designs": [{**DESIGN, "id": "d" * 24}]}, "too long"),
])
def test_a_bad_designs_entry_is_refused_naming_the_field(tmp_path, change, text):
    folder = tmp_path / "example"
    folder.mkdir()
    (folder / "plugin.json").write_text(json.dumps({**PLUGIN, **change}), encoding="utf-8")
    with pytest.raises(manifest.ManifestError, match=text):
        manifest.plugin(folder)


def test_a_good_designs_entry_loads(tmp_path):
    folder = tmp_path / "example"
    folder.mkdir()
    (folder / "plugin.json").write_text(json.dumps({**PLUGIN, "designs": [DESIGN]}), encoding="utf-8")
    loaded = manifest.plugin(folder)
    assert [(item.id, item.needs, item.file) for item in loaded.designs] == [("bignumber", "wide", "designs/big-number.html")]
