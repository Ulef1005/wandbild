"""Layout files: the format, its check and the playlist that names one."""
import json

import pytest

from wandbild import layouts, playlist, store

GOOD = {"wall": "evening",
        "blocks": [{"block": "tomorrow", "at": 1}, {"block": "birthday", "at": 3, "day": "tomorrow"},
                                      {"block": "timetable", "at": 4, "child": 0, "day": "tomorrow"},
                                      {"block": "timetable", "at": 5, "child": 1}, {"block": "bin", "at": 6}]}


def test_a_valid_layout_passes():
    assert layouts.check(GOOD) is GOOD


@pytest.mark.parametrize("change, message", [
    (lambda l: l.update(code="x"), "unknown key 'code'"),
    (lambda l: l.update(wall="purple"), "wall must be one of"),
    (lambda l: l.update(blocks=[]), "at least one block"),
    (lambda l: l["blocks"].append("weather"), "block 6 is not an object"),
    (lambda l: l["blocks"].append({"block": "clock", "at": 2}), "block 6: unknown block 'clock'"),
    (lambda l: l["blocks"][0].update(at=0), "block 1 (tomorrow): at must be a cell from 1 to 6"),
    (lambda l: l["blocks"][0].update(at=True), "at must be a cell"),
    (lambda l: l["blocks"][1].update(at=2), "block 2 (birthday): cell 2 is already taken by block 1"),
    (lambda l: l["blocks"][0].update(at=3), "a wide block cannot start in the third column"),
    (lambda l: l["blocks"][1].update(day="<script>"), "block 2 (birthday): day must be one of"),
    (lambda l: l.update(vault_place="w"), "unknown key 'vault_place'"),
    (lambda l: l["blocks"][2].pop("child"), "block 3 (timetable): child is missing"),
    (lambda l: l["blocks"][2].update(child=9), "child must be a child's number"),
    (lambda l: l["blocks"][2].update(day="monday"), "day must be one of today, tomorrow"),
    (lambda l: l["blocks"][4].update(style="color:red"), "block 5 (bin): unknown field 'style'"),
])
def test_a_wrong_layout_is_refused_with_a_message_naming_block_and_field(change, message):
    layout = json.loads(json.dumps(GOOD))
    change(layout)
    with pytest.raises(layouts.LayoutError, match=message.replace("(", r"\(").replace(")", r"\)")):
        layouts.check(layout, "tomorrow.json")


def test_a_layout_file_is_loaded_and_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(layouts, "FOLDER", tmp_path)
    (tmp_path / "evening.json").write_text(json.dumps(GOOD))
    assert layouts.load("evening") == GOOD
    (tmp_path / "broken.json").write_text("{")
    with pytest.raises(layouts.LayoutError, match="broken.json: cannot be read"):
        layouts.load("broken")
    with pytest.raises(layouts.LayoutError, match="no such layout file"):
        layouts.load("missing")
    with pytest.raises(layouts.LayoutError, match="lower-case letters"):
        layouts.load("../etc/passwd")


def _body():
    """The sample plan with its tomorrow screen a layout screen: the sample itself uses a template since #174."""
    body = json.loads(json.dumps(playlist.load_sample()))
    for key in ("template", "blocks", "word"):
        body["screens"]["tomorrow"].pop(key)
    body["screens"]["tomorrow"]["layout"] = "tomorrow"
    return body


def test_a_playlist_screen_names_exactly_one_of_html_and_layout(tmp_path, monkeypatch):
    monkeypatch.setattr(layouts, "FOLDER", tmp_path)
    (tmp_path / "evening.json").write_text(json.dumps(GOOD))
    body = _body()
    body["screens"]["tomorrow"]["layout"] = "evening"
    body["screens"]["tomorrow"]["html"] = "design/screens/09-evening/light-1920-evening.html"
    with pytest.raises(ValueError, match="exactly one of html, layout and template"):
        store.check_playlist(body)
    body["screens"]["tomorrow"].pop("html")
    store.check_playlist(body)
    (tmp_path / "evening.json").write_text(json.dumps({**GOOD, "wall": "purple"}))
    with pytest.raises(ValueError, match="evening.json: wall must be one of"):
        store.check_playlist(body)


def test_the_slot_carries_the_layout(tmp_path, monkeypatch):
    from datetime import date, timedelta
    monkeypatch.setattr(layouts, "FOLDER", tmp_path)
    body = _body()
    body["screens"]["tomorrow"]["layout"] = "evening"
    found = [playlist._screen(body, slot["slot"], date(2026, 12, 14) + timedelta(days=n))
             for n in range(7) for slot in body["slots"]]
    assert any(entry["layout"] == "evening" and entry["html"] is None for entry in found)


def test_every_wall_is_a_colour_of_the_design():
    css = (layouts.FOLDER.parent.parent / "design" / "components" / "components.css").read_text()
    assert all(f".wall-{wall}{{" in css for wall in layouts.WALLS)


@pytest.mark.parametrize("layout_id", ["../tomorrow", "a/b", "..", "", "Tomorrow", None])
def test_a_layout_id_never_leaves_the_layouts_folder(layout_id):
    with pytest.raises(layouts.LayoutError):
        layouts.path_of(layout_id)


def test_a_layout_path_is_inside_the_layouts_folder():
    assert layouts.path_of("tomorrow").parent == layouts.FOLDER.resolve()
