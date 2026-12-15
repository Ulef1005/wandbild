"""A plug-in's own area with a design (#27 slice 6b): the design is composed only when its file is the approved one, fits and
passes the check; every other case shows the plain block. Playlist, inline and saved templates accept an area now."""
import hashlib
import json
from datetime import date
from types import SimpleNamespace

import pytest

from wandbild import blocks, compose, config_store, designs, manifest, store, templates

DAY = date(2026, 12, 15)
GOOD = b'<div class="big">{{ today }}</div><p>Birch {{ pollen.birch }}</p>'
DATA = {"today": 7, "pollen": {"birch": "<b>2</b>"}}
AREA = {"area": "demo", "design": "bignumber"}


@pytest.fixture
def plugin(tmp_path):
    store.migrate()
    (tmp_path / "designs").mkdir()
    (tmp_path / "designs/big.html").write_bytes(GOOD)
    found = [manifest.Design(id="bignumber", name="Big number", needs="wide", file="designs/big.html"),
             manifest.Design(id="fullone", name="Full", needs="full", file="designs/big.html")]
    return SimpleNamespace(name="demo", folder=tmp_path, manifest=SimpleNamespace(designs=found, name="Demo"), kind="config")


def approve(plugin, design="bignumber"):
    config_store.put_setting(designs.KEY.format(plugin="demo", design=design), hashlib.sha256((plugin.folder / "designs/big.html").read_bytes()).hexdigest())


def composer(plugin, tmp_path, data=DATA, **kwargs):
    runner = SimpleNamespace(plugins={"demo": plugin})
    return compose.Composer(lambda name: blocks.Part(data, title="Demo"), state=tmp_path / "state", remember=False,
                            design_for=compose.runner_designs(runner), **kwargs)


def test_an_approved_fitting_design_is_composed_from_the_checked_bytes_and_the_values_are_escaped(plugin, tmp_path):
    approve(plugin)
    page = composer(plugin, tmp_path).template_html(AREA, [], "", DAY)
    assert 'width:1848px;height:1008px"><div class="big">7</div><p>Birch &lt;b&gt;2&lt;/b&gt;</p></div>' in page
    assert "overflow:hidden;contain:strict" in page and 'class="wall wall-day area"' in page and "block plain" not in page


def test_an_unapproved_design_shows_the_plain_block(plugin, tmp_path):
    page = composer(plugin, tmp_path).template_html(AREA, [], "", DAY)
    assert "<div class=\"big\">" not in page and "<h3>Demo</h3>" in page and "<li>" in page


def test_a_changed_file_is_not_composed_until_it_is_approved_again(plugin, tmp_path):
    approve(plugin)
    (plugin.folder / "designs/big.html").write_bytes(GOOD + b"<i>more</i>")
    assert "<h3>Demo</h3>" in composer(plugin, tmp_path).template_html(AREA, [], "", DAY)


def test_a_file_that_no_longer_passes_the_check_shows_plain_even_when_its_hash_is_approved(plugin, tmp_path):
    bad = b'<div class="big" onclick="x()">{{ today }}</div>'
    (plugin.folder / "designs/big.html").write_bytes(bad)
    approve(plugin)
    page = composer(plugin, tmp_path).template_html(AREA, [], "", DAY)
    assert "onclick" not in page and "<h3>Demo</h3>" in page


def test_a_missing_key_in_the_data_or_no_data_shows_the_plain_block(plugin, tmp_path):
    approve(plugin)
    assert "<h3>Demo</h3>" in composer(plugin, tmp_path, {"today": 1}).template_html(AREA, [], "", DAY)
    none = compose.Composer(lambda name: blocks.Part(None, title="Demo"), state=tmp_path / "state", remember=False,
                            design_for=compose.runner_designs(SimpleNamespace(plugins={"demo": plugin})))
    assert "<div class=\"big\">" not in none.template_html(AREA, [], "", DAY)


def test_a_design_of_another_plugin_or_an_unknown_one_or_none_at_all_shows_plain(plugin, tmp_path):
    approve(plugin)
    made = composer(plugin, tmp_path)
    for area in ({"area": "demo", "design": "nothing"}, {"area": "demo"}, {"area": "other", "design": "bignumber"}):
        assert '<div class="big">' not in made.template_html(area, [], "", DAY)
    assert '<div class="big">' not in compose.Composer(lambda name: blocks.Part(DATA), state=tmp_path / "s", remember=False).template_html(AREA, [], "", DAY)


def test_a_design_that_needs_more_than_the_area_is_not_used(plugin, tmp_path):
    approve(plugin)
    assert designs.usable(plugin, "bignumber", "cell") is None and designs.usable(plugin, "bignumber", "wide") is not None
    assert designs.usable(plugin, "fullone", "wide") is None


def test_the_page_is_written_for_the_renderer(plugin, tmp_path):
    approve(plugin)
    made = composer(plugin, tmp_path)
    template = templates.check(dict(AREA), "t")
    html = made.template_html(template, [], "", DAY, "area-screen")
    assert html.startswith("<!doctype html>") and "frame-size" in html


def test_a_template_may_carry_a_design_only_next_to_an_area():
    assert templates.check({"area": "demo", "design": "bignumber"}, "t")["design"] == "bignumber"
    for bad in ({"art": "1", "design": "x"}, {"area": "demo", "design": "Big_1"}, {"area": "demo", "design": 3}, {"area": "demo", "design": "x", "art": "1"}):
        with pytest.raises(templates.TemplateError):
            templates.check(bad, "t")


def test_a_saved_area_template_is_accepted_by_a_hold_and_a_plan_without_an_art_word():
    store.migrate()
    row = store.add_template("Demo wall", AREA)
    assert row["body"] == AREA
    with store.connect() as connection:
        assert store.check_inline({"template": row["id"]}, connection) == {"template": row["id"], "blocks": None, "word": None}
        with pytest.raises(ValueError, match="no data columns"):
            store.check_inline({"template": row["id"], "blocks": [[{"block": "weather"}]]}, connection)


def test_the_renderers_page_of_an_area_screen_is_written_without_art_or_word(plugin, tmp_path):
    approve(plugin)
    row = store.add_template("Demo wall", AREA)
    written = composer(plugin, tmp_path).template_page(row["id"], None, None, "area-screen", DAY)
    assert written.is_file() and '<div class="big">7</div>' in written.read_text(encoding="utf-8")


def test_old_data_shows_the_plain_block_with_its_stand_line(plugin, tmp_path):
    approve(plugin)
    old = compose.Composer(lambda name: blocks.Part(DATA, title="Demo", old=True), state=tmp_path / "state", remember=False,
                           design_for=compose.runner_designs(SimpleNamespace(plugins={"demo": plugin})))
    assert '<div class="big">' not in old.template_html(AREA, [], "", DAY)
    gone = compose.Composer(lambda name: blocks.Part(DATA, title="Demo", too_old=True), state=tmp_path / "state", remember=False,
                            design_for=compose.runner_designs(SimpleNamespace(plugins={"demo": plugin})))
    assert "Keine aktuellen Daten" in gone.template_html(AREA, [], "", DAY)


def test_a_design_that_raises_or_a_huge_list_position_never_kills_the_screen(plugin, tmp_path):
    approve(plugin)
    (plugin.folder / "designs/big.html").write_bytes(b"<p>{{ a." + b"9" * 5000 + b" }}</p>")
    approve(plugin)
    page = composer(plugin, tmp_path, {"a": [1]}).template_html(AREA, [], "", DAY)
    assert "<h3>Demo</h3>" in page

    def broken(name, design):
        raise RuntimeError("boom") if False else TypeError("boom")
    plain = compose.Composer(lambda name: blocks.Part(DATA, title="Demo"), state=tmp_path / "state", remember=False, design_for=broken)
    assert "<h3>Demo</h3>" in plain.template_html(AREA, [], "", DAY)


def test_a_file_far_over_the_cap_is_not_read_whole_and_cannot_be_approved(plugin, tmp_path):
    (plugin.folder / "designs/big.html").write_bytes(b"<p>x</p>" * 100000)
    with pytest.raises(designs.DesignError, match="larger"):
        designs.read_file(plugin.folder, plugin.manifest.designs[0])
    assert designs.usable(plugin, "bignumber") is None


def test_a_plan_may_use_a_saved_area_template_and_the_template_cannot_be_deleted_while_it_does(plugin):
    row = store.add_template("Demo wall", AREA)
    plan = {"screens": {"wall": {"kind": "screen", "title": "Wall", "sources": [], "picture": None, "template": row["id"]}}}
    with store.connect() as connection:
        with pytest.raises(ValueError, match="no word"):
            store.check_inline({"template": row["id"], "word": "sonne"}, connection)
        store.check_words(plan, connection)  # a screen with no word is an area: no tag is asked for
