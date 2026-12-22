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
    assert found["bignumber"] == {"id": "bignumber", "name": "Big number", "needs": "wide", "approved": False, "changed": False, "used_in": []}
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


# ---- the preview (#27 slice 6c) ------------------------------------------------------------------------------------

import base64
import hashlib

from wandbild import compose


@pytest.fixture
def previews(demo, monkeypatch):
    """The renderer is replaced by one that returns a tiny JPEG, so the tests need no Chromium; the page it was asked for is kept."""
    client, plugin, folder = demo
    plugin.sample = lambda: {"value": "7"}
    made = []

    def fake_call(self, slot, tv):
        page = open(slot["html"], encoding="utf-8").read()
        made.append((slot["screen"], page))
        out = self.state / "pictures"
        out.mkdir(parents=True, exist_ok=True)
        file = out / f"{slot['screen']}.jpg"
        file.write_bytes(b"\xff\xd8\xff\xd9")
        return file
    from wandbild import render
    monkeypatch.setattr(render.Renderer, "__call__", fake_call)
    return client, plugin, folder, made


def test_preview_gives_one_picture_per_fitting_size_and_the_hash_of_the_bytes(previews):
    client, plugin, folder, made = previews
    answer = client.get("/api/v1/plugins/demo/designs/bignumber/preview", headers=ADMIN)
    assert answer.status_code == 200
    body = answer.json()
    assert body["design"] == "bignumber" and body["refused"] is None
    assert [item["size"] for item in body["previews"]] == ["wide", "full"]  # it needs wide
    assert base64.b64decode(body["previews"][0]["image"].split(",", 1)[1]) == b"\xff\xd8\xff\xd9"
    assert body["sha256"] == hashlib.sha256((folder / "designs/big-number.html").read_bytes()).hexdigest()
    assert "<b>7</b>" in made[0][1] and "width:1220px;height:486px" in made[0][1]
    assert body["plain"] == ["Value: 7"]
    assert client.get("/api/v1/plugins/demo/designs/tiny/preview", headers=ADMIN).json()["previews"][0]["size"] == "cell"


def test_preview_checks_the_file_every_time_and_a_refused_one_has_no_picture(previews):
    client, plugin, folder, made = previews
    (folder / "designs/big-number.html").write_text('<b onclick="x()">{{ value }}</b>', encoding="utf-8")
    body = client.get("/api/v1/plugins/demo/designs/bignumber/preview", headers=ADMIN).json()
    assert body["previews"] == [] and body["refused"] and made == []
    (folder / "designs/big-number.html").write_text("<b>{{ nothere }}</b>", encoding="utf-8")
    body = client.get("/api/v1/plugins/demo/designs/bignumber/preview", headers=ADMIN).json()
    assert body["previews"] == [] and "nothere" in body["refused"] and body["reason"] == "sample"


def test_preview_is_admin_only_and_unknown_or_missing_files_answer_404_409(previews):
    client, plugin, folder, made = previews
    url = "/api/v1/plugins/demo/designs/bignumber/preview"
    assert client.get(url).status_code == 401
    assert client.get("/api/v1/plugins/nothing/designs/bignumber/preview", headers=ADMIN).status_code == 404
    assert client.get("/api/v1/plugins/demo/designs/nothing/preview", headers=ADMIN).status_code == 404
    (folder / "designs/big-number.html").unlink()
    assert client.get(url, headers=ADMIN).status_code == 409
    (folder / "designs/tiny.html").write_bytes(b"<i>x</i>" * 5000)
    assert client.get("/api/v1/plugins/demo/designs/tiny/preview", headers=ADMIN).status_code == 409


def test_approve_with_the_previewed_hash_refuses_a_file_that_changed(previews):
    client, plugin, folder, made = previews
    url = "/api/v1/plugins/demo/designs/bignumber"
    seen = client.get(url + "/preview", headers=ADMIN).json()["sha256"]
    (folder / "designs/big-number.html").write_text("<b>{{ value }} changed</b>", encoding="utf-8")
    assert client.post(url + "/approve", json={"sha256": seen}, headers=ADMIN).status_code == 409
    assert client.post(url + "/approve", json={"sha256": "x"}, headers=ADMIN).status_code == 422
    fresh = client.get(url + "/preview", headers=ADMIN).json()["sha256"]
    assert client.post(url + "/approve", json={"sha256": fresh}, headers=ADMIN).json()["approved"] is True
    assert client.post(url + "/approve", headers=ADMIN).status_code == 200  # no body: as before


def test_preview_of_a_plugin_without_designs_is_404_and_a_broken_sample_is_a_reason_not_a_500(previews):
    client, plugin, folder, made = previews
    monkey = SimpleNamespace(name="cfg", folder=folder, manifest=SimpleNamespace())
    app.state.plugins.plugins["cfg"] = monkey
    try:
        assert client.get("/api/v1/plugins/cfg/designs/x/preview", headers=ADMIN).status_code == 404
    finally:
        app.state.plugins.plugins.pop("cfg", None)

    def broken():
        raise RuntimeError("no sample")
    plugin.sample = broken
    body = client.get("/api/v1/plugins/demo/designs/bignumber/preview", headers=ADMIN).json()
    assert body["previews"] == [] and "sample" in body["refused"]


def test_a_design_with_no_keys_is_previewed_without_sample_data(previews):
    client, plugin, folder, made = previews
    (folder / "designs/big-number.html").write_text("<b>hello</b>", encoding="utf-8")
    plugin.sample = lambda: None
    body = client.get("/api/v1/plugins/demo/designs/bignumber/preview", headers=ADMIN).json()
    assert body["refused"] is None and len(body["previews"]) == 2


def test_the_list_tells_waiting_from_changed_and_a_refused_design_still_has_its_plain_lines(previews):
    client, plugin, folder, made = previews
    url = "/api/v1/plugins/demo/designs/bignumber"
    first = listed(client)["bignumber"]
    assert first["approved"] is False and first["changed"] is False  # waiting
    client.post(url + "/approve", headers=ADMIN)
    (folder / "designs/big-number.html").write_text("<b>{{ value }} v2</b>", encoding="utf-8")
    second = listed(client)["bignumber"]
    assert second["approved"] is False and second["changed"] is True
    (folder / "designs/big-number.html").write_text('<b style="x">{{ value }}</b>', encoding="utf-8")
    body = client.get(url + "/preview", headers=ADMIN).json()
    assert body["refused"] and body["previews"] == [] and body["plain"] == ["Value: 7"] and body["reason"] == "file"


def test_a_removed_file_is_neither_approved_nor_changed(previews):
    client, plugin, folder, made = previews
    client.post("/api/v1/plugins/demo/designs/bignumber/approve", headers=ADMIN)
    (folder / "designs/big-number.html").unlink()
    gone = listed(client)["bignumber"]
    assert gone["approved"] is False and gone["changed"] is False
