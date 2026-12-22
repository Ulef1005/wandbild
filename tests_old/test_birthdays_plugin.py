"""The birthdays plug-in (#29): today's and tomorrow's birthdays from the People list. Invented people only."""
from datetime import datetime
from pathlib import Path

import pytest

from wandbild import people, playlist, plugins, store

FOLDER = Path(plugins.__file__).parent / "birthdays"


@pytest.fixture(autouse=True)
def database():
    store.migrate()


def at(year, month, day):
    return datetime(year, month, day, 6, 0, tzinfo=playlist.TZ)


def add(name, birthday):
    people.create({"name": name, "kind": "adult", "birthday": birthday})


def fetch(now):
    return plugins.load(FOLDER).module.fetch({}, now)


def test_it_loads_as_a_standard_plugin_with_no_settings_and_no_host():
    plugin = plugins.load(FOLDER)
    assert plugin.kind == "standard" and plugin.manifest.settings == [] and plugin.manifest.hosts == [] and plugin.configured()
    assert plugin.sample().keys() == {"birthday", "birthday_tomorrow"}


def test_today_and_tomorrow_come_from_the_people_list_in_its_order():
    add("Oma Beispiel", "1950-12-16")
    add("Mia Muster", "2014-12-15")
    add("Jonas Muster", "2016-12-15")
    add("Anna Beispiel", "1980-01-02")
    assert fetch(at(2026, 12, 15)) == {"birthday": "Mia Muster, Jonas Muster", "birthday_tomorrow": "Oma Beispiel"}


def test_nobody_is_an_empty_text_and_a_person_without_a_birthday_is_skipped():
    people.create({"name": "Kein Datum", "kind": "guest"})
    assert fetch(at(2026, 12, 15)) == {"birthday": "", "birthday_tomorrow": ""}


def test_a_29_february_birthday_counts_on_28_february_in_a_year_without_one():
    add("Schaltkind", "2016-02-29")
    assert fetch(at(2027, 2, 28))["birthday"] == "Schaltkind"
    assert fetch(at(2027, 2, 27))["birthday_tomorrow"] == "Schaltkind"
    assert fetch(at(2027, 3, 1))["birthday"] == ""


def test_in_a_leap_year_it_counts_on_29_february_only():
    add("Schaltkind", "2016-02-29")
    assert fetch(at(2028, 2, 28)) == {"birthday": "", "birthday_tomorrow": "Schaltkind"}
    assert fetch(at(2028, 2, 29))["birthday"] == "Schaltkind"


def test_the_year_end_rolls_over_for_tomorrow():
    add("Silvester", "1990-01-01")
    assert fetch(at(2026, 12, 31))["birthday_tomorrow"] == "Silvester"


def test_a_malformed_birthday_in_the_row_is_skipped(monkeypatch):
    monkeypatch.setattr(people, "listing", lambda path=None: [
        {"name": "A", "birthday": "2016-02-30"}, {"name": "B", "birthday": "29.02.2016"}, {"name": "C", "birthday": ""},
        {"name": "D", "birthday": 5}, {"name": "E"}, {"name": "F", "birthday": "1990-12-15"}])
    assert fetch(at(2026, 12, 15)) == {"birthday": "F", "birthday_tomorrow": ""}


def test_a_plain_block_of_it_hides_yesterdays_data_after_midnight():
    from datetime import date

    from wandbild import blocks
    data = {"birthday": "Mia Muster", "birthday_tomorrow": "Oma Beispiel"}
    entry = {"block": "plain", "plugin": "birthdays"}
    fetched = at(2026, 12, 15)

    def part():
        return blocks.Part(data, fetched_at=fetched, title="Birthdays")
    same = blocks.render(entry, part(), date(2026, 12, 15), None, "plain", None, {})
    next_day = blocks.render(entry, part(), date(2026, 12, 16), None, "plain", None, {})
    assert "Mia Muster" in same and "Mia Muster" not in next_day and "Keine aktuellen Daten" in next_day
