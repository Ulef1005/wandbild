"""Composer.template_html: the birthday block prefers the birthdays plug-in over hallway (#29)."""
from datetime import date, datetime

import pytest

from wandbild import blocks, compose, store

DAY = date(2026, 12, 9)
NOW = datetime(2026, 12, 9, 8, 30)
YESTERDAY = datetime(2026, 12, 8, 8, 30)
TEMPLATE = {"art": "2/3", "side": "left", "columns": 1}
HALLWAY = {
    "birthday": "Opa Beispiel",
    "birthday_tomorrow": "Oma Beispiel",
    "garbage": "",
    "garbage_tomorrow": "Papier",
}


@pytest.fixture(autouse=True)
def setup():
    store.migrate()


def render(tmp_path, parts, columns=None):
    calls = []

    def data_for(name):
        calls.append(name)
        return parts.get(name, blocks.Part(None))

    composer = compose.Composer(data_for, state=tmp_path / "state", folder=tmp_path / "none")
    html = composer.template_html(TEMPLATE, columns or [[{"block": "birthday"}]], "sunny", DAY, "t")
    return html, calls


def test_fresh_birthdays_data_wins_over_hallway(tmp_path):
    html, calls = render(tmp_path, {
        "birthdays": blocks.Part({"birthday": "", "birthday_tomorrow": "Mia Muster"}, fetched_at=NOW),
        "hallway": blocks.Part(HALLWAY, fetched_at=NOW),
    })
    assert "Mia Muster" in html and "Oma Beispiel" not in html
    assert calls == ["birthdays"]


def test_birthdays_from_another_day_falls_back_to_hallway(tmp_path):
    html, calls = render(tmp_path, {
        "birthdays": blocks.Part({"birthday": "", "birthday_tomorrow": "Mia Muster"}, fetched_at=YESTERDAY),
        "hallway": blocks.Part(HALLWAY, fetched_at=NOW),
    })
    assert "Oma Beispiel" in html and "Mia Muster" not in html
    assert calls == ["birthdays", "hallway"]


@pytest.mark.parametrize("birthdays_part", [
    blocks.Part(None),
    blocks.Part({"birthday": ""}),
    blocks.Part({"birthday": "", "birthday_tomorrow": "Mia Muster"}, fetched_at=None),
    blocks.Part({"birthday": "", "birthday_tomorrow": "Mia Muster"}, fetched_at=NOW, too_old=True),
])
def test_missing_incomplete_or_too_old_birthdays_falls_back_to_hallway(tmp_path, birthdays_part):
    html, _ = render(tmp_path, {
        "birthdays": birthdays_part,
        "hallway": blocks.Part(HALLWAY, fetched_at=NOW),
    })
    assert "Oma Beispiel" in html and "Mia Muster" not in html


def test_empty_birthdays_shows_calm_state_not_hallway(tmp_path):
    html, _ = render(tmp_path, {
        "birthdays": blocks.Part({"birthday": "", "birthday_tomorrow": ""}, fetched_at=NOW),
        "hallway": blocks.Part(HALLWAY, fetched_at=NOW),
    })
    assert "keiner" in html and "Oma Beispiel" not in html


def test_page_without_birthday_and_cache_reuse(tmp_path):
    html, calls = render(tmp_path, {"hallway": blocks.Part(HALLWAY, fetched_at=NOW)}, [[{"block": "bin"}]])
    assert "Papier" in html
    assert calls == ["hallway"]

    html_both, calls_both = render(
        tmp_path / "both",
        {"birthdays": blocks.Part(None), "hallway": blocks.Part(HALLWAY, fetched_at=NOW)},
        [[{"block": "birthday", "day": "today"}, {"block": "birthday"}]],
    )
    assert "Opa Beispiel" in html_both and "Oma Beispiel" in html_both
    assert calls_both == ["birthdays", "hallway"]


def test_a_birthdays_row_that_cannot_be_read_falls_back_to_hallway(tmp_path):
    def data_for(name):
        if name == "birthdays":
            raise ValueError("Invalid isoformat string")
        return blocks.Part(HALLWAY, fetched_at=NOW)
    composer = compose.Composer(data_for, state=tmp_path / "state", folder=tmp_path / "none")
    html = composer.template_html(TEMPLATE, [[{"block": "birthday"}]], "sunny", DAY, "t")
    assert "Oma Beispiel" in html
