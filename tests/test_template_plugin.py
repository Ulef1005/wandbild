"""The plug-in template: copy this file to tests/test_<your_id>.py with your plug-in (docs/developer/add-a-plugin.md).

The template's folder starts with `_`, so the runner never loads it; the test copies it to a folder named by its id.
In your copy, load your own folder instead: `plugins.load(Path(plugins.__file__).parent / "<your_id>")`.
Tests never reach the network: give `fetch` invented data, or patch the call that would go out.
"""
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from wandbild import playlist, plugins

TEMPLATE = Path(plugins.__file__).parent / "_template"
NOW = datetime(2026, 12, 14, 6, 0, tzinfo=playlist.TZ)


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    package = tmp_path / "templateplugins"
    package.mkdir()
    (package / "__init__.py").write_text("")
    shutil.copytree(TEMPLATE, package / "example")
    monkeypatch.syspath_prepend(str(tmp_path))
    return plugins.load(package / "example", "templateplugins")


def test_the_manifest_and_the_folder_load(plugin):
    assert plugin.name == "example" and plugin.configured()


def test_fetch_returns_the_shape_of_the_sample(plugin):
    data = plugin.module.fetch(plugin.values(), NOW)
    assert isinstance(data, dict) and data.keys() == plugin.sample().keys()


def test_a_setting_reaches_fetch(plugin, monkeypatch):
    monkeypatch.setenv("APP_EXAMPLE_NAME", "Hallway")
    assert plugin.module.fetch(plugin.values(), NOW)["greeting"] == "Hello, Hallway"
    monkeypatch.setenv("APP_EXAMPLE_STYLE", "with emphasis")
    assert plugin.module.fetch(plugin.values(), NOW)["greeting"] == "Hello, Hallway!"


def test_the_mark_shows_only_with_emphasis(plugin):
    mark = {setting.key: setting for setting in plugin.manifest.settings}["mark"]
    assert not plugin.manifest.shown(mark, {"style": "plain"})
    assert plugin.manifest.shown(mark, {"style": "with emphasis"})


def test_a_link_gives_the_name_through_the_helper(plugin, monkeypatch):
    from wandbild.plugins import http
    seen = []

    def answer(url, *, label, timeout):
        seen.append((url, label, timeout))
        return b'{"name": "Kitchen"}'
    monkeypatch.setattr(http, "request", answer)  # no test reaches the network
    monkeypatch.setenv("APP_EXAMPLE_URL", "https://names.invalid/today")
    assert plugin.module.fetch(plugin.values(), NOW)["greeting"] == "Hello, Kitchen"
    assert seen == [("https://names.invalid/today", "example", 5)]


def test_a_failed_read_raises_its_kind(plugin, monkeypatch):
    from wandbild.plugins import http

    def offline(url, **kwargs):
        raise http.Offline("example: URLError")
    monkeypatch.setattr(http, "request", offline)
    monkeypatch.setenv("APP_EXAMPLE_URL", "https://names.invalid/today")
    with pytest.raises(http.Offline):
        plugin.module.fetch(plugin.values(), NOW)


def test_the_link_host_is_declared(plugin):
    assert "setting:url" in plugin.manifest.hosts
