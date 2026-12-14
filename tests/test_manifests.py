"""Manifests (ADR 0013): the models, their messages, the version range and the published schemas.

The loop over every real folder lives in the plug-in and display tests; this file checks the rules themselves.
"""
import json

import pytest

from wandbild import manifest

PLUGIN = {
    "id": "example", "name": "Example", "version": "0.1.0", "wandbild": ">=0.1,<1.0",
    "description": "An invented source.", "sizes": ["cell"], "hosts": ["api.example.org"], "interval": 3600,
    "settings": [{"key": "city", "label": "City", "default": "Graz"}],
}
DISPLAY = {
    "id": "example-tv", "name": "Example TV", "version": "0.1.0", "wandbild": ">=0.1",
    "description": "An invented screen.",
    "capabilities": {"sizes": ["1920x1080"], "power": False, "read": True, "delivery": "push"},
}


def write(tmp_path, folder, name, body):
    path = tmp_path / folder
    path.mkdir()
    (path / name).write_text(json.dumps(body), encoding="utf-8")
    return path


def test_a_good_plugin_manifest_loads(tmp_path):
    loaded = manifest.plugin(write(tmp_path, "example", "plugin.json", PLUGIN))
    assert (loaded.interval, loaded.timeout, loaded.settings[0].type) == (3600, 60, "text")
    assert loaded.env_name(loaded.settings[0]) == "APP_EXAMPLE_CITY"


@pytest.mark.parametrize(("change", "field"), [
    ({"interval": 0}, "interval"),
    ({"version": "1.0"}, "version"),
    ({"sizes": []}, "(top level)"),  # sizes and interval are checked together, as only an art source may leave them out
    ({"sizes": ["huge"]}, "sizes.0"),
    ({"wandbild": "~1.0"}, "wandbild"),
    ({"hosts": ["setting:nothing"]}, "(top level)"),
    ({"settings": [{"key": "Mode", "label": "Mode"}]}, "settings.0.key"),
    ({"settings": [{"key": "mode", "label": "Mode", "type": "choice"}]}, "settings.0"),
    ({"colour": "red"}, "colour"),
    ({"settings": [{"key": "k", "label": "K", "env": "MY_OWN_NAME"}]}, "settings.0.env"),
    ({"settings": [{"key": "k", "label": "K", "secret": True, "default": "abc"}]}, "settings.0"),
])
def test_a_bad_plugin_manifest_names_the_field(tmp_path, change, field):
    with pytest.raises(manifest.ManifestError) as error:
        manifest.plugin(write(tmp_path, "example", "plugin.json", {**PLUGIN, **change}))
    assert f"plugin.json: {field}:" in str(error.value)


def test_a_missing_field_is_named(tmp_path):
    body = {key: value for key, value in PLUGIN.items() if key != "interval"}
    with pytest.raises(manifest.ManifestError, match="sizes and interval are required unless role is .art."):
        manifest.plugin(write(tmp_path, "example", "plugin.json", body))


def test_the_plugin_id_is_the_folder_name(tmp_path):
    with pytest.raises(manifest.ManifestError, match="id: 'example' is not the folder's name 'other'"):
        manifest.plugin(write(tmp_path, "other", "plugin.json", PLUGIN))


def test_missing_and_broken_manifests_say_so(tmp_path):
    folder = tmp_path / "example"
    folder.mkdir()
    with pytest.raises(manifest.ManifestError, match="missing"):
        manifest.plugin(folder)
    (folder / "plugin.json").write_text("{", encoding="utf-8")
    with pytest.raises(manifest.ManifestError, match="not JSON"):
        manifest.plugin(folder)


def test_a_good_display_manifest_loads_from_its_underscored_folder(tmp_path):
    loaded = manifest.display(write(tmp_path, "example_tv", "display.json", DISPLAY))
    assert loaded.capabilities.delivery == "push"


@pytest.mark.parametrize(("change", "field"), [
    ({"capabilities": {**DISPLAY["capabilities"], "sizes": ["big"]}}, "capabilities.sizes"),
    ({"capabilities": {**DISPLAY["capabilities"], "delivery": "post"}}, "capabilities.delivery"),
    ({"id": "Example"}, "id"),
])
def test_a_bad_display_manifest_names_the_field(tmp_path, change, field):
    with pytest.raises(manifest.ManifestError) as error:
        manifest.display(write(tmp_path, "example_tv", "display.json", {**DISPLAY, **change}))
    assert f"display.json: {field}:" in str(error.value)


@pytest.mark.parametrize(("spec", "version", "works"), [
    (">=0.1", "0.1.0", True),
    (">=0.1,<1.0", "0.9.9", True),
    (">=0.1,<1.0", "1.0.0", False),
    (">=0.2", "0.1.9", False),
    ("==0.1.0", "0.1.0", True),
    ("<0.1", "0.1.0", False),
])
def test_the_version_range(spec, version, works):
    assert manifest.works_with(spec, version) is works


@pytest.mark.parametrize(("show_if", "value", "shown"), [
    ({"key": "mode", "equals": "ical"}, "ical", True),
    ({"key": "mode", "equals": "ical"}, "ha", False),
    ({"key": "mode", "any_of": ["ical", "caldav"]}, "caldav", True),
    ({"key": "mode", "not": "ha"}, "ha", False),
    ({"key": "mode", "not": "ha"}, "", True),
])
def test_show_if(tmp_path, show_if, value, shown):
    settings = [{"key": "mode", "label": "Mode"}, {"key": "url", "label": "URL", "show_if": show_if}]
    loaded = manifest.plugin(write(tmp_path, "example", "plugin.json", {**PLUGIN, "settings": settings}))
    assert loaded.shown(loaded.settings[1], {"mode": value}) is shown


@pytest.mark.parametrize("show_if", [
    {"key": "nothing", "equals": "x"},
    {"key": "url", "equals": "x"},
    {"key": "mode"},
    {"key": "mode", "equals": "a", "not": "b"},
])
def test_a_bad_show_if_is_refused(tmp_path, show_if):
    settings = [{"key": "mode", "label": "Mode"}, {"key": "url", "label": "URL", "show_if": show_if}]
    with pytest.raises(manifest.ManifestError, match="plugin.json: settings"):
        manifest.plugin(write(tmp_path, "example", "plugin.json", {**PLUGIN, "settings": settings}))


@pytest.mark.parametrize(("author", "ok"), [("Ulef1005", True), ("a-b", True), ("@someone", False), ("", False)])
def test_the_author_is_a_github_handle(tmp_path, author, ok):
    folder = write(tmp_path, "example", "plugin.json", {**PLUGIN, "author": author})
    if ok:
        assert manifest.plugin(folder).author == author
    else:
        with pytest.raises(manifest.ManifestError, match="author"):
            manifest.plugin(folder)


def test_a_hidden_setting_switches_nothing_on(tmp_path):
    settings = [{"key": "source", "label": "Source"},
                {"key": "mode", "label": "Mode", "show_if": {"key": "source", "equals": "web"}},
                {"key": "url", "label": "URL", "show_if": {"key": "mode", "equals": "ical"}}]
    loaded = manifest.plugin(write(tmp_path, "example", "plugin.json", {**PLUGIN, "settings": settings}))
    assert not loaded.shown(loaded.settings[2], {"source": "file", "mode": "ical"})
    assert loaded.shown(loaded.settings[2], {"source": "web", "mode": "ical"})


def test_a_show_if_circle_is_refused(tmp_path):
    settings = [{"key": "a", "label": "A", "show_if": {"key": "b", "equals": "x"}},
                {"key": "b", "label": "B", "show_if": {"key": "a", "equals": "x"}}]
    with pytest.raises(manifest.ManifestError, match="circle"):
        manifest.plugin(write(tmp_path, "example", "plugin.json", {**PLUGIN, "settings": settings}))


def test_the_settings_keys_are_unique(tmp_path):
    twice = [{"key": "city", "label": "City"}, {"key": "city", "label": "Town"}]
    with pytest.raises(manifest.ManifestError, match="settings: Value error, two settings share a key"):
        manifest.plugin(write(tmp_path, "example", "plugin.json", {**PLUGIN, "settings": twice}))


def test_the_published_schemas_are_the_models():
    for name, text in manifest.schemas().items():
        path = manifest.SCHEMAS / name
        assert path.is_file() and path.read_text(encoding="utf-8") == text, (
            f"docs/schema/{name} differs from the models: run `python -m wandbild.manifest schema`")


def test_an_art_source_waives_interval_and_sizes_and_others_need_them():
    base = {"id": "src", "name": "Src", "version": "0.1.0", "wandbild": ">=0.1,<1.0", "description": "d", "author": "a"}
    assert manifest.PluginManifest.model_validate({**base, "role": "art"}).interval is None
    for missing in ({}, {"sizes": ["cell"]}, {"interval": 60}):
        with pytest.raises(ValueError, match="required unless role is 'art'"):
            manifest.PluginManifest.model_validate({**base, **missing})
    with pytest.raises(ValueError, match="never fetched"):
        manifest.PluginManifest.model_validate({**base, "role": "art", "interval": 60})
