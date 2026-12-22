"""The display adapter template: copy this file to tests/test_<your_id>.py with your adapter
(docs/developer/add-a-display.md).

The template's folder starts with `_`, so Wandbild never loads it; the test copies it to a folder named by its id.
In your copy, load your own folder: `displays.load(Path(displays.__file__).parent / "<your_folder>")`, and patch the
calls your screen would get. tests/test_displays.py already checks your capabilities against your code.
"""
import shutil
from pathlib import Path

import pytest

from wandbild import displays
from wandbild.tv import Tv, TvError, TvState

TEMPLATE = Path(displays.__file__).parent / "_template"
ROW = {"id": 1, "name": "test screen", "address": "192.0.2.10", "adapter": "example"}


@pytest.fixture
def screen(tmp_path, monkeypatch):
    package = tmp_path / "templatedisplays"
    package.mkdir()
    (package / "__init__.py").write_text("")
    shutil.copytree(TEMPLATE, package / "example")
    monkeypatch.syspath_prepend(str(tmp_path))
    display = displays.load(package / "example", "templatedisplays")
    return display.module.Adapter(ROW)


def test_a_picture_goes_up_and_is_shown(screen):
    with screen.session():
        screen.screen_on()
        content_id = screen.upload(b"jpeg")
        screen.select(content_id)
        assert screen.read().state is TvState.ART and screen.read().content_id == content_id


def test_off_reads_off_and_a_wrong_id_is_a_tv_error(screen):
    with screen.session():
        assert screen.read().state is TvState.OFF
        with pytest.raises(TvError):
            screen.select("nothing")


def test_it_implements_what_its_manifest_claims(screen):
    """The template claims power, read and push, so it implements all of them; tests/test_displays.py runs the same
    check on every real display folder."""
    adapter = type(screen)
    assert all(getattr(adapter, name) is not getattr(Tv, name)
               for name in ("_read", "_upload", "_select", "_delete", "_screen_on", "_screen_off"))
