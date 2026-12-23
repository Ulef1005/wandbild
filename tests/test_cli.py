"""The command line."""
from pathlib import Path

from pictures import jpeg
from wandbild import cards, kit, library, walls
from wandbild.__main__ import main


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
    assert main(["new-plugin", "Two\rlines"]) == 1, "a line break of any kind would break the file"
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


def test_the_description_of_the_api_in_the_docs_is_current(capsys):
    """After a change of a route: python -m wandbild openapi > docs/openapi.json"""
    assert main(["openapi"]) == 0
    assert capsys.readouterr().out == (Path(__file__).parents[1] / "docs/openapi.json").read_text(encoding="utf-8")
