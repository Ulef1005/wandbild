import pytest

from wandbild import templates

BAD = [
    ([], "not a JSON object"),
    ({"art": "2/3", "side": "left", "columns": 2}, "two columns need the art at 1/2 or less"),
    ({"art": "1/3", "side": "left", "columns": 3}, "columns must be 1 or 2"),
    ({"art": "1/3", "side": "left", "columns": True}, "columns must be 1 or 2"),
    ({"art": "1/4", "side": "left", "columns": 1}, "art must be one of"),
    ({"art": 1}, "art must be one of"),
    ({"art": "1/2", "side": "top", "columns": 1}, "side must be left or right"),
    ({"art": "1/2", "columns": 1}, "side must be left or right"),
    ({"art": "1", "side": "left"}, "art 1 takes the whole screen"),
    ({"area": "Weather"}, "area must be a plug-in's id"),
    ({"area": "weather", "art": "1/2"}, "has no art, side or columns"),
    ({"art": "1/2", "side": "left", "columns": 1, "x": 1}, "unknown key 'x'"),
    ({"art": "1/2", "side": "left", "columns": 1, "wall": "pink"}, "wall must be one of"),
]


@pytest.mark.parametrize("template, message", BAD)
def test_a_wrong_template_is_refused_with_its_reason(template, message):
    with pytest.raises(templates.TemplateError, match=message):
        templates.check(template, "t.json")


def test_two_columns_at_two_thirds_raises_value_error():
    with pytest.raises(ValueError):
        templates.check({"art": "2/3", "side": "right", "columns": 2})


@pytest.mark.parametrize("fraction", templates.FRACTIONS)
def test_every_fraction_is_a_template(fraction):
    template = {"art": fraction} if fraction == "1" else {"art": fraction, "side": "right", "columns": 1}
    assert templates.check(template) == template


@pytest.mark.parametrize("fraction", templates.TWO_COLUMNS_AT)
def test_two_columns_at_half_or_less(fraction):
    templates.check({"art": fraction, "side": "left", "columns": 2})


def test_a_plug_in_area_stands_alone():
    assert templates.check({"area": "calendar", "wall": "day"}) == {"area": "calendar", "wall": "day"}
    assert templates.check({"area": "school_lunch2"}) == {"area": "school_lunch2"}  # an id of plugin.json


def test_a_broken_or_missing_file_is_refused_with_its_name(monkeypatch, tmp_path):
    monkeypatch.setattr(templates, "FOLDER", tmp_path)
    (tmp_path / "bad.json").write_text('{"art": "2/3", "side": "left", "columns": 2}')
    (tmp_path / "torn.json").write_text("{")
    (tmp_path / "Odd Name.json").write_text("{}")
    with pytest.raises(templates.TemplateError, match=r"bad\.json: two columns"):
        templates.load("bad")
    with pytest.raises(templates.TemplateError, match=r"torn\.json: cannot be read"):
        templates.load("torn")
    with pytest.raises(templates.TemplateError, match=r"gone\.json: no such template"):
        templates.load("gone")
    assert templates.listing() == ["bad", "torn"]  # only ids load() can open
    monkeypatch.setattr(templates, "FOLDER", tmp_path / "nowhere")
    with pytest.raises(templates.TemplateError, match="missing from the install"):
        templates.listing()


def test_every_shipped_template_is_valid_and_the_five_fractions_are_all_used():
    ids = templates.listing()
    assert ids and {templates.load(name).get("art") for name in ids} - {None} == set(templates.FRACTIONS)
    assert "art" in ids


@pytest.mark.parametrize("name", ["", "../templates/art", "Art", "art/x", "nothing", None, 3])
def test_a_template_id_that_is_no_file_is_refused(name):
    with pytest.raises(templates.TemplateError):
        templates.load(name)


def test_the_blocks_of_a_cell_are_one_list_per_column():
    template = {"art": "1/2", "side": "left", "columns": 2}
    column = [[{"block": "weather"}, {"block": "timetable", "child": 0, "day": "tomorrow"}], [{"block": "bin"}]]
    assert templates.check_blocks(template, column) == column


@pytest.mark.parametrize("blocks, message", [
    ([[{"block": "weather"}]], r"blocks must be 2 list\(s\)"),
    ([[{"block": "weather"}], []], "column 2 has no block"),
    ([[{"block": "picture"}], [{"block": "bin"}]], "unknown block 'picture'"),
    ([[{"block": "nope"}], [{"block": "bin"}]], "unknown block 'nope'"),
    ([[{"block": "timetable"}], [{"block": "bin"}]], "child is missing"),
    ([[{"block": "bin", "at": 1}], [{"block": "bin"}]], "unknown field 'at'"),
    ([[{"block": "timetable", "child": 9}], [{"block": "bin"}]], "child"),
    ([["bin"], [{"block": "bin"}]], "not an object"),
])
def test_blocks_that_do_not_fit_the_template_are_refused(blocks, message):
    with pytest.raises(templates.TemplateError, match=message):
        templates.check_blocks({"art": "1/2", "side": "left", "columns": 2}, blocks, "cell")


def test_a_column_holds_at_most_three_blocks():
    column = [{"block": "bin"}] * templates.MAX_BLOCKS
    assert templates.check_blocks({"art": "2/3", "side": "left", "columns": 1}, [column])
    with pytest.raises(templates.TemplateError, match="4 blocks, at most 3"):
        templates.check_blocks({"art": "2/3", "side": "left", "columns": 1}, [column + [{"block": "bin"}]])


def test_art_only_and_area_templates_take_no_blocks():
    assert templates.check_blocks({"art": "1"}, []) == []
    assert templates.check_blocks({"area": "calendar"}, None) == []
    assert templates.check_blocks({"art": "1"}, ()) == []
    with pytest.raises(templates.TemplateError, match="no data columns"):
        templates.check_blocks({"art": "1"}, [[{"block": "weather"}]])
    with pytest.raises(templates.TemplateError, match="cell 2: template: two columns"):
        templates.check_blocks({"art": "2/3", "side": "left", "columns": 2}, [[], []], "cell 2")


def test_a_plain_block_is_checked_for_a_plugin_id():
    template = {"art": "2/3", "side": "left", "columns": 1}
    assert templates.check_blocks(template, [[{"block": "plain", "plugin": "pollen"}]])
    for bad in ([{"block": "plain"}], [{"block": "plain", "plugin": "Pollen"}], [{"block": "plain", "plugin": "p", "word": "x"}]):
        with pytest.raises(templates.TemplateError):
            templates.check_blocks(template, [bad])
