"""Blocks: each block from the plug-in samples, old data, no data, missing parts."""
import json
import logging
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from wandbild import blocks, playlist

DESIGN = Path(__file__).resolve().parent.parent / "design" / "components"
SAMPLE = json.loads((Path(blocks.__file__).parent / "plugins" / "hallway" / "sample.json").read_text())
DAY = date(2026, 12, 9)
TWO = {**SAMPLE, "timetable_tomorrow": [
    {"name": "Mia", "until": "12:15", "lessons": [{"n": "Deutsch", "t": "8:00", "s": ""},
                                                     {"n": "Musik", "t": "8:55", "s": "c"},
                                                     {"n": "Sport", "t": "9:50", "s": ""}], "gear": [], "changes": 1},
    {"name": "Jonas", "until": "11:45", "lessons": [{"n": "Werken", "t": "", "s": ""}], "gear": [], "changes": 0}],
    "family_tomorrow": ["7:15 Ausflug", "15:00 Zahnarzt", "16:00 Klavier", "17:30 Training", "19:00 Elternabend",
                        "20:00 Probe", "bis 12:00 Elternsprechtag"]}


def picture(word, block_id, place):
    assert place in ("w", "j")
    return f'<img class="pic" data-word="{word}" data-id="{block_id}">' if word else f'<div class="nopic">{block_id}</div>'


def make(entry, data=SAMPLE, **part):
    return blocks.render(entry, blocks.Part(data, **part), DAY, picture, "s/1")


@pytest.mark.parametrize("entry, contains", [
    ({"block": "weather"}, ["block wide three", "Mittwoch", "−1° bis 5°", "Bewölkt", "1,2 mm", "Donnerstag",
                            "trocken", 'data-word="clouds"', 'data-word="sun"', 'data-word="snow"']),
    ({"block": "timetable", "child": 0}, ["block plan", "Mia", "aus um <b>12:50</b>", "<time>7:45</time><span>Deutsch",
                                          '<li class="new"><time>8:40</time><span>Mathematik</span><em>anders</em>',
                                          '<li class="off"><time>10:40</time><span>Sport</span><em>entfällt</em>',
                                          '<p class="bring">Turnsachen</p>']),
    ({"block": "timetable", "child": 1}, ["block none plan two", "Jonas", "Schulfrei"]),
    ({"block": "timetable", "child": 2}, ["block none plan", "Schulfrei"]),
    ({"block": "tomorrow"}, ["block wide tomorrow", "Morgen", "Donnerstag, 10. Dezember",
                             "<time></time><span>bis 12:00 Elternsprechtag", 'data-word="sun"']),
    ({"block": "birthday"}, ["block side", "Oma Beispiel", "hat morgen Geburtstag", 'data-word="birthday"']),
    ({"block": "birthday", "day": "today"}, ["block none side", "keiner"]),
    ({"block": "bin"}, ["block side", "Papier", "wird morgen geholt", "Heute raus", '<div class="nopic">Müll</div>']),
    ({"block": "bin", "day": "today"}, ["block none side", "nichts"]),
    ({"block": "joke"}, ["block wide joke", "Pirat", "Enter-Taste"]),
])
def test_each_block_renders_from_the_hallway_sample(entry, contains):
    markup = make(entry)
    assert markup.startswith('<section class="block ') and markup.endswith("</section>")
    for text in contains:
        assert text in markup


def test_two_children_and_a_full_tomorrow():
    assert "block plan two" in make({"block": "timetable", "child": 1, "day": "tomorrow"}, TWO)
    full = make({"block": "tomorrow"}, TWO)
    assert full.count("<li>") == 6 and "und 2 weitere" in full and "<time>7:15</time><span>Ausflug" in full


def test_old_data_carries_its_time():
    markup = make({"block": "weather"}, old=True, fetched_at=datetime(2026, 12, 9, 6, 5))
    assert markup.endswith('<p class="asof">Stand 6:05</p></section>')


def test_no_data_keeps_the_place_calm():
    assert make({"block": "tomorrow"}, None) == \
        '<section class="block none wide tomorrow"><h3>Morgen</h3><b class="big">Keine Daten</b></section>'
    assert "block none plan two" in make({"block": "timetable", "child": 1}, None)


def test_a_missing_key_is_logged_and_calm(caplog):
    with caplog.at_level(logging.WARNING):
        markup = make({"block": "joke"}, {"forecast": []})
    assert "Keine Daten" in markup and "block joke: the hallway data lacks a part: KeyError" in caplog.text


def test_text_from_data_is_escaped():
    markup = make({"block": "joke"}, {**SAMPLE, "joke": {"setup": "<script>x</script>", "punch": "a & b"}})
    assert "<script>" not in markup and "&lt;script&gt;" in markup and "a &amp; b" in markup


def test_a_long_joke_and_a_dense_plan_use_the_design_states():
    assert "wide joke long" in make({"block": "joke"}, {**SAMPLE, "joke": {"setup": "x" * 80, "punch": "y" * 20}})
    many = {**SAMPLE, "timetable_today": [{**SAMPLE["timetable_today"][0], "lessons": [{"n": "F", "t": "", "s": ""}] * 7}]}
    assert "plan dense" in make({"block": "timetable", "child": 0}, many)


def test_the_blocks_have_a_spec_each():
    assert set(blocks.BLOCKS) == set(blocks.SPECS)


def test_every_class_a_block_uses_is_in_the_design():
    css = (DESIGN / "components.css").read_text() + (DESIGN / "blocks.css").read_text()
    used = set()
    for entry in ({"block": "weather"}, {"block": "timetable", "child": 1, "day": "tomorrow"},
                  {"block": "tomorrow"}, {"block": "birthday"}, {"block": "bin"}, {"block": "joke"}):
        for data in (SAMPLE, TWO, None, {**SAMPLE, "family_tomorrow": [], "birthday_tomorrow": "", "joke":
                                         {"setup": "x" * 99, "punch": ""}}):
            markup = make(entry, data, old=True, fetched_at=datetime(2026, 12, 9, 6, 5))
            markup = re.sub(r'<(img|div) class="(pic|nopic)"[^>]*>', "", markup)
            for classes in re.findall(r'class="([^"]*)"', markup):
                used.update(classes.split())
    missing = sorted(name for name in used if not re.search(rf"\.{re.escape(name)}(?![\w-])", css))
    assert missing == []


def test_no_fitting_picture_gives_the_design_empty_frame_or_none():
    def none(word, block_id):
        return f'<div class="nopic">{word}</div>'
    weather = blocks.render({"block": "weather"}, blocks.Part(SAMPLE), DAY, lambda w, i, p: none(w, i), "s/1")
    assert '<div class="nopic">Bewölkt</div>' in weather
    tomorrow = blocks.render({"block": "tomorrow"}, blocks.Part(SAMPLE), DAY, lambda w, i, p: none(w, i), "s/1")
    assert "nopic" not in tomorrow
    birthday = blocks.render({"block": "birthday"}, blocks.Part(SAMPLE), DAY, lambda w, i, p: none(w, i), "s/1")
    assert '<div class="nopic">Geburtstag</div>' in birthday


def test_day_bound_blocks_refuse_data_of_another_day():
    then = datetime(2026, 12, 8, 18, 5)  # Tuesday's push, shown on Wednesday
    for entry in ({"block": "tomorrow"}, {"block": "bin"}, {"block": "birthday"}, {"block": "timetable", "child": 0}):
        assert "Keine aktuellen Daten" in make(entry, fetched_at=then)
    assert "Keine aktuellen Daten" in make({"block": "weather"}, fetched_at=then)
    assert "Morgen" in make({"block": "tomorrow"}, fetched_at=datetime(2026, 12, 9, 18, 5))


def test_nulls_print_nothing_and_capitals_stay():
    data = {**SAMPLE, "forecast": [{"d": "Mi", "c": "leichter Regen", "hi": 5, "lo": -1, "p": None}],
            "family_tomorrow": [None, "16:00 Klavier"]}
    weather = make({"block": "weather"}, data)
    assert "Leichter Regen" in weather and "None" not in weather
    assert "None" not in make({"block": "tomorrow"}, data)


def test_a_null_weekday_prints_nothing():
    data = {**SAMPLE, "forecast": [{"d": None, "c": "Sonne", "hi": 5, "lo": -1, "p": 0}]}
    assert "None" not in make({"block": "weather"}, data)


def test_a_date_past_the_calendar_is_calm():
    assert "block" in blocks.render({"block": "tomorrow"}, blocks.Part(SAMPLE), date(9999, 12, 31), lambda *a: "", "b")


CARD = {"uri": "file:///v/pictures/a.jpg", "sha256": "ab" * 32, "w": 1000, "h": 2000, "trim": [0.1, 0, 0.1, 0],
        "title": "Junge Frau", "artist": "Johannes Vermeer", "year": "um 1662", "technique": "Öl auf Leinwand"}


def picture_block(card, word=None, data=SAMPLE):
    entry = {"block": "picture", "at": 4, **({"word": word} if word else {})}
    asked = []

    def art(*a):
        asked.append(a)
        return card
    return blocks.render(entry, blocks.Part(data), date(2026, 12, 9), lambda *a: "", "s/4", art), asked


def test_the_picture_is_never_cropped_and_has_its_museum_label():
    markup, asked = picture_block(CARD, word="winter")
    assert asked == [("winter", "s/4", "f")]
    # visible 1000 x 1600, 430 high: 269 wide; the full picture 537.5 high, moved up by its top trim
    assert '<div class="box" style="width:285px;height:446px">' in markup
    assert "width:269.0px;height:537.5px;left:0.0px;top:-53.8px" in markup
    assert "<p><b>Johannes Vermeer</b></p><p><i>Junge Frau</i>, um 1662, Öl auf Leinwand</p>" in markup


def test_the_museum_label_ends_with_the_stored_credit_when_the_card_has_one():
    line = "Johannes Vermeer, Public domain, via Wikimedia Commons"
    markup, _ = picture_block({**CARD, "credit": line})
    assert f'<p>' in markup and markup.count('class="cr"') == 1 and f'<p class="cr">{line}</p></div>' in markup
    assert 'class="cr"' not in picture_block(CARD)[0] and 'class="cr"' not in picture_block({**CARD, "credit": 5})[0]
    assert "&lt;" in picture_block({**CARD, "credit": "<b>x</b>"})[0]


def test_a_very_wide_picture_stays_inside_the_place():
    markup, _ = picture_block({**CARD, "w": 4000, "h": 1000, "trim": [0, 0, 0, 0]})
    assert '<div class="box" style="width:836px;height:221px">' in markup  # 820 wide at most


def test_the_picture_word_comes_from_the_weather_when_the_cell_names_none():
    _, asked = picture_block(None)
    assert asked and asked[0][0] == blocks.weather_word(SAMPLE["weather"]["cond"])


def test_today_lists_the_day_and_says_free_on_a_free_day():
    day = {**SAMPLE, "family_today": ["7:15 Ausflug", "10:00 Handwerker", "15:30 Zahnarzt", "18:00 Elternabend",
                                      "19:00 Chor", "20:00 Kino"]}
    markup = make({"block": "today"}, day)
    assert "Heute" in markup and "Mittwoch, 9. Dezember" in markup and "−1° bis 5°" in markup
    assert markup.count("<li>") == 5 and "und 2 weitere" in markup
    assert '<p class="free">frei</p>' in make({"block": "today"}, {**SAMPLE, "family_today": []})


def test_a_joke_from_another_day_is_not_shown():
    assert "joke" in blocks.DAY_BOUND


def colour_of(markup):
    found = re.search(r'<section class="block [^"]*"(?: style="([^"]*)")?', markup)
    return found.group(1) if found else None


def test_a_child_with_a_stored_colour_is_drawn_with_it():
    out = blocks.render({"block": "timetable", "child": 1, "day": "tomorrow"}, blocks.Part(TWO), DAY, picture, "s/1",
                        colours={"jonas": "#B52B78"})
    assert colour_of(out) == "background:var(--wb-person-raspberry)" and "block plan two" in out
    assert colour_of(blocks.render({"block": "timetable", "child": 0, "day": "tomorrow"}, blocks.Part(TWO), DAY, picture, "s/1",
                                   colours={"jonas": "#B52B78"})) is None  # Mia has none: today's look


def test_a_child_without_a_colour_keeps_the_alternation_and_an_unknown_hex_is_that_hex():
    plain = make({"block": "timetable", "child": 1, "day": "tomorrow"}, TWO)
    assert "style=" not in plain and "block plan two" in plain
    odd = blocks.render({"block": "timetable", "child": 0, "day": "tomorrow"}, blocks.Part(TWO), DAY, picture, "s/1",
                        colours={"mia": "#112233"})
    assert colour_of(odd) == "background:#112233"
    bad = blocks.render({"block": "timetable", "child": 0, "day": "tomorrow"}, blocks.Part(TWO), DAY, picture, "s/1",
                        colours={"mia": 'red;"><script>'})
    assert "style=" not in bad and "<script>" not in bad


def test_two_children_with_one_colour_both_have_it_and_a_free_child_has_it_too():
    both = {"mia": "#1F5C70", "jonas": "#1F5C70"}
    for child in (0, 1):
        out = blocks.render({"block": "timetable", "child": child, "day": "tomorrow"}, blocks.Part(TWO), DAY, picture, "s/1", colours=both)
        assert colour_of(out) == "background:var(--wb-person-teal)"
    free = {**TWO, "timetable_tomorrow": [{**TWO["timetable_tomorrow"][0], "lessons": []}, TWO["timetable_tomorrow"][1]]}
    out = blocks.render({"block": "timetable", "child": 0, "day": "tomorrow"}, blocks.Part(free), DAY, picture, "s/1", colours=both)
    assert "Schulfrei" in out and colour_of(out) == "background:var(--wb-person-teal)"


# --- the plain block of a config plug-in (#25 slice 3) -------------------------------------------------------------

PLAIN = {"block": "plain", "plugin": "pollen"}
POLLEN = {"today": 4, "tomorrow": 7.5, "level": "hoch", "gone": None}


def test_plain_lists_the_values_as_lines_under_the_plugins_name_with_the_design_block_only():
    markup = make(PLAIN, POLLEN, title="Pollen")
    assert markup.startswith('<section class="block">') and "<h3>Pollen</h3>" in markup
    for line in ("Today: 4", "Tomorrow: 7.5", "Level: hoch", "Gone: –"):
        assert f"<li>{line}</li>" in markup
    assert "&quot;" not in markup and "null" not in markup


def test_plain_shares_the_gallery_lines_and_escapes_the_text():
    from wandbild import gallery
    assert gallery._lines(POLLEN) == ['today: 4', 'tomorrow: 7.5', 'level: "hoch"', 'gone: null']  # the gallery is unchanged
    assert "<li>X: &lt;b&gt;</li>" in make(PLAIN, {"x": "<b>"}, title="<i>")
    assert "&lt;i&gt;" in make(PLAIN, {"x": "<b>"}, title="<i>")


def test_plain_words_each_key_with_spaces_and_a_capital_and_leaves_the_rest_and_the_gallery_alone():
    markup = make(PLAIN, {"pollen_birch": 2, "a_b": {"c_d": [1, {"e_f": 3}]}, "x": {}, "y_z": []}, title="Pollen")
    for line in ("Pollen birch: 2", "A b.c d[0]: 1", "A b.c d[1].e f: 3", "X: {}", "Y z: []"):
        assert f"<li>{line}</li>" in markup, line
    from wandbild import gallery
    assert gallery._lines({"pollen_birch": 2}) == ["pollen_birch: 2"]  # the gallery keeps the stored key
    assert gallery._lines({"pollen_birch": 2}, raw=True) == ["Pollen birch: 2"]


def test_plain_without_a_title_shows_the_id_and_many_lines_end_in_und_n_weitere():
    assert "<h3>pollen</h3>" in make(PLAIN, POLLEN)
    many = {f"k{n}": n for n in range(10)}
    markup = make(PLAIN, many, title="P")
    assert markup.count("<li>") == blocks.PLAIN_LINES and "und 4 weitere" in markup


def test_plain_with_no_values_no_data_and_old_data_stays_calm_and_keeps_its_time():
    assert "keine Werte" in make(PLAIN, {}, title="Pollen")
    assert "Keine Daten" in make(PLAIN, None, title="Pollen") and "block none" in make(PLAIN, None)
    old = make(PLAIN, POLLEN, title="Pollen", old=True, fetched_at=datetime(2026, 12, 9, 6, 5))
    assert "Today: 4" in old and "Stand 6:05" in old


def test_plain_leaves_data_out_once_it_is_too_old():
    markup = make(PLAIN, POLLEN, title="Pollen", old=True, too_old=True, fetched_at=datetime(2026, 12, 9, 6, 5))
    assert "Keine aktuellen Daten" in markup and "Today: 4" not in markup


def test_the_plain_block_needs_a_plugin_id_and_the_plugin_is_the_entrys_own():
    assert blocks.problem("plugin", "pollen") is None and blocks.problem("plugin", "my-plug-1") is None
    for bad in ("", "Pollen", "-x", "a b", 3, None, "x" * 61):
        assert blocks.problem("plugin", bad)
    assert blocks.plugin_of(PLAIN) == "pollen" and blocks.plugin_of({"block": "weather"}) == "hallway"


def test_plain_reads_only_a_few_lines_of_a_huge_or_deep_answer_and_never_raises():
    huge = {"k": list(range(100000))}
    assert make(PLAIN, huge, title="P").count("<li>") == blocks.PLAIN_LINES
    deep = current = {}
    for _ in range(5000):
        current["a"] = {}
        current = current["a"]
    assert "block" in make(PLAIN, deep, title="P")  # calm: no exception out of render
