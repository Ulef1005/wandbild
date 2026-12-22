"""Composer.template_html: a template and a cell's blocks to the page the renderer opens, without Chromium."""
import json
import logging
import re
import shutil
from datetime import date
from pathlib import Path

import pytest

from wandbild import blocks, compose, store, templates, vault

ROOT = Path(__file__).resolve().parent.parent
PICS = ROOT / "design" / "sources" / "blocks" / "pics"
SAMPLE = json.loads((ROOT / "wandbild" / "plugins" / "hallway" / "sample.json").read_text())
DAY = date(2026, 12, 9)
ONE = [[{"block": "tomorrow"}, {"block": "bin"}]]
TWO = [[{"block": "tomorrow"}], [{"block": "bin"}, {"block": "birthday"}]]
SHAPES = [("1", None, 0, "100%"), ("3/4", "left", 1, "75%"), ("2/3", "right", 1, "66.667%"),
          ("1/2", "left", 2, "50%"), ("1/3", "right", 2, "33.333%")]


@pytest.fixture(autouse=True)
def setup():
    store.migrate()


def composer(tmp_path, **kwargs):
    kwargs.setdefault("folder", tmp_path / "none")
    return compose.Composer(lambda name: blocks.Part(SAMPLE), state=tmp_path / "state", **kwargs)


def shape(fraction, side, columns):
    return {"art": fraction} if fraction == "1" else {"art": fraction, "side": side, "columns": columns}


def vault_with(tmp_path, words=("sun",), places="f"):
    folder = tmp_path / "vault"
    (folder / "pictures").mkdir(parents=True)
    shutil.copy(PICS / "sun.jpg", folder / "pictures" / "sun.jpg")
    cards = [{"id": 1, "title": "Invented", "words": list(words), "also": [], "family": "ok", "places": places,
              "focus": [0.5, 0.3], "trim": [0, 0, 0, 0], "file": "sun.jpg", "private": False, "w": 800, "h": 600}]
    (folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": cards}))
    vault.import_(folder)
    return folder


@pytest.mark.parametrize("fraction, side, columns, css", SHAPES)
def test_each_fraction_sets_the_art_width_the_side_and_the_columns(tmp_path, fraction, side, columns, css):
    cell = [] if columns == 0 else (ONE if columns == 1 else TWO)
    html = composer(tmp_path).template_html(shape(fraction, side, columns), cell, "sunny", DAY, "t")
    assert f'style="--art:{css}"' in html
    main = re.search(r'<main class="([^"]*)"', html).group(1).split()
    assert ("art-all" in main) == (fraction == "1")
    assert (f"side-{side}" in main) == (side is not None)
    assert f"cols-{columns}" in main
    assert html.count('<div class="col"') == columns
    assert html.count('<div class="art">') == 1


def test_each_block_of_the_cell_is_a_section_in_its_column(tmp_path):
    html = composer(tmp_path).template_html(shape("1/2", "left", 2), TWO, "sunny", DAY, "t")
    columns = re.findall(r'<div class="col" style="width:\d+px">(.*?)</div>(?=<div class="col"|</div></div></main>)', html, re.S)
    assert len(columns) == 2
    assert [len(re.findall(r"<section", column)) for column in columns] == [1, 2]
    assert "wide tomorrow" in columns[0] and "side" in columns[1]
    assert "grid-row" not in html  # no cell numbers: the columns place the blocks


def test_the_art_asks_the_vault_for_place_f_whatever_the_share(tmp_path, monkeypatch):
    asked = []

    def pick(word, place, block, day, **kwargs):
        asked.append((word, place, block))
        return None

    monkeypatch.setattr(vault, "pick", pick)
    for fraction, side, columns, _ in SHAPES:
        composer(tmp_path).template_html(shape(fraction, side, columns), [] if not columns else
                                         (ONE if columns == 1 else TWO), "sunny", DAY, "t")
    arts = [call for call in asked if call[2] == "t/art"]
    assert arts == [("sunny", "f", "t/art")] * len(SHAPES)


def test_the_picture_hangs_whole_in_the_art_area(tmp_path):
    folder = vault_with(tmp_path)
    html = composer(tmp_path, folder=folder, remember=False).template_html(
        shape("2/3", "left", 1), ONE, "sun", DAY, "t")
    assert re.search(r'<div class="art"><div class="hang"[^>]*><img src="file://[^"]*sun\.jpg"[^>]*data-sha256="[0-9a-f]{64}"',
                     html)
    assert "object-fit:cover" not in html and "object-position" not in html
    assert "Kein Bild" not in html


def test_art_at_the_whole_screen_keeps_its_own_look_and_is_not_framed(tmp_path):
    folder = vault_with(tmp_path)
    html = composer(tmp_path, folder=folder, remember=False).template_html(shape("1", None, 0), [], "sun", DAY, "t")
    assert re.search(r'<div class="art"><img src="file://[^"]*sun\.jpg"', html)
    assert 'class="hang' not in html and " framed" not in html


@pytest.mark.parametrize("fraction, side, columns, css", SHAPES[1:])
def test_every_art_beside_data_hangs_framed_on_the_white_wall(tmp_path, fraction, side, columns, css):
    html = composer(tmp_path).template_html(shape(fraction, side, columns), ONE if columns == 1 else TWO, "sun", DAY, "t")
    assert "framed" in re.search(r'<main class="([^"]*)"', html).group(1).split()
    assert ".tpl.framed{--w:#fff;background:#fff" in html


def sign_of(tmp_path, **card):
    tmp_path = tmp_path / str(len(list(tmp_path.iterdir())))
    tmp_path.mkdir()
    folder = vault_with(tmp_path)
    cards = json.loads((folder / "cards.json").read_text())
    cards["cards"][0].update(card)
    (folder / "cards.json").write_text(json.dumps(cards))
    vault.import_(folder)
    html = composer(tmp_path, folder=folder, remember=False).template_html(shape("3/4", "left", 1), ONE, "sun", DAY, "t")
    found = re.search(r'<div class="sign(?: has-cr)?">(.*?)</div>', html)
    return found.group(1) if found else None


def sign_of_html(tmp_path, **card):
    tmp_path = tmp_path / ("h" + str(len(list(tmp_path.iterdir()))))
    tmp_path.mkdir()
    folder = vault_with(tmp_path)
    cards = json.loads((folder / "cards.json").read_text())
    cards["cards"][0].update(card)
    (folder / "cards.json").write_text(json.dumps(cards))
    vault.import_(folder)
    return composer(tmp_path, folder=folder, remember=False).template_html(shape("3/4", "left", 1), ONE, "sun", DAY, "t")


def test_an_artwork_gets_a_paper_sign_and_a_poster_none(tmp_path):
    assert sign_of(tmp_path, artist="Camille Pissarro", title="Wintermorgen in Paris", year="1897",
                   technique="Öl auf Leinwand") == (
        "<p><b>Camille Pissarro</b></p><p><i>Wintermorgen in Paris</i>, 1897, Öl auf Leinwand</p>")
    assert sign_of(tmp_path, artist="", title="Invented") is None


def test_the_stored_credit_is_the_last_line_of_the_sign_with_room_for_it(tmp_path):
    line = "Camille Pissarro, Public domain, via Wikimedia Commons"
    sign = sign_of(tmp_path, artist="Camille Pissarro", title="Wintermorgen in Paris", credit=line)
    assert sign.endswith(f'<p class="cr">{line}</p>') and sign.startswith("<p><b>Camille Pissarro</b></p>")
    with_credit = sign_of_html(tmp_path, artist="Camille Pissarro", credit=line)
    assert '<div class="sign has-cr">' in with_credit and 'class="art has-cr"' in with_credit
    assert ".tpl .sign.has-cr{max-height:168px}" in with_credit and ".tpl .art.has-cr .hang{max-height:calc(100% - 266px)}" in with_credit
    without = sign_of_html(tmp_path, artist="Camille Pissarro")
    assert "has-cr\"" not in re.search(r"<main.*</main>", without, re.S).group(0)  # no class on the page for a card with no credit


def test_a_credit_with_no_artist_shows_no_sign_and_a_number_or_markup_in_it_is_safe(tmp_path):
    assert sign_of(tmp_path, artist="", credit="x, Public domain") is None
    assert "<script>" not in sign_of(tmp_path, artist="A", credit="<script>x</script>")
    assert "<p class=\"cr\">" not in sign_of(tmp_path, artist="A", credit=["x"])
    assert "<p class=\"cr\">" not in sign_of(tmp_path, artist="A", credit=5)  # a number is no credit, as on the wide block and the page


def test_the_sign_escapes_what_the_card_says(tmp_path):
    assert "<script>" not in sign_of(tmp_path, artist="<script>x</script>", title="a & b")


def test_the_school_morning_is_art_2_3_left_with_one_data_column():
    template = templates.load("school-morning")
    assert (template["art"], template["side"], template["columns"]) == ("2/3", "left", 1)


def test_without_a_picture_the_art_area_is_empty_and_the_log_names_template_and_word(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="wandbild.compose"):
        html = composer(tmp_path).template_html(shape("1/2", "right", 1), ONE, "sunny", DAY, "evening-cell")
    assert '<div class="art"><div class="hang empty"' in html and '<div class="nopic">Kein Bild</div></div></div>' in html
    assert any("evening-cell" in line and "'sunny'" in line and '"art": "1/2"' in line for line in caplog.messages)


def test_a_block_without_data_still_shows_its_calm_state(tmp_path):
    empty = compose.Composer(lambda name: blocks.Part(None), state=tmp_path / "state", folder=tmp_path / "none")
    html = empty.template_html(shape("3/4", "left", 1), ONE, "sunny", DAY, "t")
    assert html.count("Keine Daten") == 2


def test_a_fraction_the_composer_has_no_width_for_is_refused_by_name(tmp_path, monkeypatch):
    monkeypatch.setattr(templates, "FRACTIONS", (*templates.FRACTIONS, "2/5"))
    with pytest.raises(templates.TemplateError, match="2/5 has no width"):
        composer(tmp_path).template_html({"art": "2/5", "side": "left", "columns": 1}, ONE, "sun", DAY, "t")


@pytest.mark.parametrize("template, cell, message", [
    ({"art": "2/3", "side": "left", "columns": 2}, [[], []], "two columns need"),
    ({"area": "calendar", "art": "1"}, [], "no art, side or columns"),
    ({"art": "1/2", "side": "left", "columns": 2}, ONE, "blocks must be 2"),
    ({"art": "1"}, ONE, "no data columns"),
])
def test_a_template_or_cell_that_does_not_fit_is_refused(tmp_path, template, cell, message):
    with pytest.raises(templates.TemplateError, match=message):
        composer(tmp_path).template_html(template, cell, "sunny", DAY, "t")


@pytest.mark.parametrize("fraction, art, columns, widths, natural", [
    ("3/4", 0.75, ONE, [1220], 1220),  # a wide block needs two cells
    ("2/3", 2 / 3, [[{"block": "bin"}]], [592], 592),
    ("1/2", 0.5, TWO, [1220, 592], 1220 + 36 + 592),
    ("1/3", 1 / 3, [[{"block": "bin"}], [{"block": "birthday"}]], [592, 592], 592 + 36 + 592)])
def test_the_data_area_is_zoomed_to_fit_the_room_the_art_leaves(fraction, art, columns, widths, natural):
    got_widths, got_zoom = compose.fit(fraction, columns)
    room = 1848 * (1 - art)  # the wall's content width, less the art's share (its slot already holds the gap)
    assert got_widths == widths
    assert got_zoom == pytest.approx(min(1.0, room / natural, 1008 / (486 * max(len(c) for c in columns)
                                                                       + 36 * (max(len(c) for c in columns) - 1))))
    assert got_zoom * natural <= room + 0.01


def test_a_column_with_no_block_is_refused_by_fit():
    with pytest.raises(templates.TemplateError, match="at least one block"):
        compose.fit("1/2", [[]])
    with pytest.raises(templates.TemplateError, match="at least one block"):
        compose.fit("1/2", [])


def test_a_small_cell_is_never_enlarged(tmp_path):
    widths, zoom = compose.fit("1/3", [[{"block": "bin"}]])
    assert widths == [592] and zoom == 1.0


def test_a_card_with_a_number_or_a_list_in_a_free_field_still_composes(tmp_path):
    sign = sign_of(tmp_path, artist="Monet", title=["x"], year=1897, technique=None)
    assert sign == "<p><b>Monet</b></p><p>1897</p>"
