"""The command line, and what it takes over from version 0.1."""
import json
import sqlite3

import pytest

from pictures import jpeg
from wandbild import cards, kit, library, walls
from wandbild.__main__ import main


@pytest.fixture
def old(tmp_path_factory):
    """A small database as version 0.1 wrote it."""
    folder = tmp_path_factory.mktemp("old")
    (folder / "pictures").mkdir()
    c = sqlite3.connect(folder / "wandbild.db")
    c.executescript("""
        CREATE TABLE tvs(id INTEGER PRIMARY KEY, name TEXT, address TEXT, model TEXT, adapter TEXT, resolution TEXT, retired_at TEXT);
        CREATE TABLE people(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, colour TEXT, birthday TEXT, created_at TEXT);
        CREATE TABLE vault_cards(card_id TEXT PRIMARY KEY, card TEXT, sha256 TEXT, imported_at TEXT, retired_at TEXT);
        INSERT INTO tvs VALUES (1,'Hall','192.0.2.8','x','frame_2022','4k',NULL),
            (3,'Living room','192.0.2.7','x','frame_2022','4k',NULL),(4,'Cellar','192.0.2.6','x','frame_2022','4k','2026-12-01');
        INSERT INTO people VALUES (1,'Mia','child','blue','2017-03-09',''),(2,'Alex','adult','red',NULL,'');""")
    card = {"title": "At the lake", "words": ["mia", "sea"], "also": [], "season": ["summer"], "festivity": ["nikolaus"],
            "artist": "", "year": "2025", "note": "", "family": "ok", "focus": [.3, .4], "trim": [.5, 0, 0, 0], "private": True}
    for number, (more, colour) in enumerate([({}, "navy"), ({"family": "no", "private": False}, "teal"),
                                             ({"family": "retired"}, "red"), ({"file": "gone.jpg"}, "pink")]):
        entry = {"id": f"c{number}", "file": f"c{number}.jpg"} | card | more
        (folder / "pictures" / f"c{number}.jpg").write_bytes(jpeg(colour))
        c.execute("INSERT INTO vault_cards VALUES (?,?,'','',NULL)", (entry["id"], json.dumps(entry)))
    c.commit()
    c.close()
    (folder / "tv-3.token").write_text("secret")
    return folder / "wandbild.db"


def test_the_upgrade_takes_everything_over_once_and_leaves_the_old_file(home, old, capsys):
    before = old.read_bytes()
    for _ in range(2):
        assert main(["upgrade", str(old)]) == 0
    assert old.read_bytes() == before
    lake, other = sorted(library.find(), key=lambda picture: picture["never"])
    assert (lake["title"], lake["date"], lake["private"], lake["reviewed"], lake["focus_x"]) == ("At the lake", "2025", True, True, .3)
    assert (lake["width"], lake["height"]) == (600, 200)  # the paper's edge is cut away
    assert set(lake["tags"]) == {"mia", "sea", "summer", "christmas"}
    assert {tag["name"]: tag["topic"] for tag in library.tags()}["mia"] == "people"
    assert (other["never"], other["private"]) == (True, False)
    assert {display["id"]: display["name"] for display in walls.every()} == {1: "Hall", 3: "Living room"}
    assert (home / "tv-3.token").read_text() == "secret" and not (home / "tv-1.token").exists()
    assert [card["settings"]["people"] for card in cards.every()] == ["Mia 2017-03-09"]
    assert "c3" in capsys.readouterr().out


def test_another_file_is_refused(home, tmp_path):
    sqlite3.connect(tmp_path / "x.db").close()
    with pytest.raises(SystemExit):
        main(["upgrade", str(tmp_path / "x.db")])


def test_a_new_plugin_and_a_new_display_work_as_written(home, capsys):
    assert main(["new-plugin", "Tide times"]) == main(["new-display", "Hall panel"]) == 0
    assert cards.try_out("tide-times", {"place": "Vienna"})["text"] == "Vienna"
    number = walls.put({"kind": "hall-panel", "name": "Hall", "settings": {"address": "192.0.2.9"}})
    with walls.adapter(walls.get(number)).session() as panel:
        assert panel.read().state.name == "ART"
        panel.select(panel.upload(jpeg()))
    assert (home / "hall-panel.jpg").exists()
    assert main(["new-plugin", "Tide times"]) == 1, "an existing file is never overwritten"
    assert main(["new-plugin", "42"]) == 1
    assert main(["check"]) == 0
    (home / "plugins" / "broken.py").write_text("x = ")
    assert main(["check"]) == 1
    assert "WRONG plugins/broken.py" in capsys.readouterr().out
    assert "tide-times" in kit.add_ons("plugin")


def test_a_folder_of_pictures(home, tmp_path):
    folder = tmp_path / "album"
    (folder / "Summer").mkdir(parents=True)
    (folder / "Summer" / "a.jpg").write_bytes(jpeg())
    assert main(["add", str(folder)]) == 0
    assert "summer" in library.find()[0]["tags"]
    assert main(["add", str(folder / "nothing")]) == 1
    assert main(["nonsense"]) == 2
