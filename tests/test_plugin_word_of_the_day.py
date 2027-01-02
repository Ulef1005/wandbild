"""Tests for the Word of the day plug-in."""
from datetime import UTC, datetime

import pytest

from wandbild.kit import Home, NeedsSetup
from wandbild.plugins.word_of_the_day import WORDS_DE, WORDS_EN, word_of_the_day


def test_word_lists_have_at_least_thirty_entries():
    assert len(WORDS_DE) >= 30
    assert len(WORDS_EN) >= 30


def test_same_word_all_day():
    early = Home(now=datetime(2027, 1, 2, 0, 1), language="de")
    late = Home(now=datetime(2027, 1, 2, 23, 59), language="de")
    card_early = word_of_the_day({"language": "de"}, early)
    card_late = word_of_the_day({"language": "de"}, late)
    assert card_early == card_late
    assert card_early.title == "Wort des Tages"
    assert card_early.icon == "note"
    assert (card_early.value, card_early.text) in WORDS_DE


def test_day_comes_from_home_today_not_vienna():
    # 23:30 UTC on 2027-01-01 is already 2027-01-02 00:30 in Europe/Vienna,
    # but home.today is 2027-01-01.
    late_utc = Home(now=datetime(2027, 1, 1, 23, 30, tzinfo=UTC), language="de")
    midday_utc = Home(now=datetime(2027, 1, 1, 12, 0, tzinfo=UTC), language="de")
    next_day = Home(now=datetime(2027, 1, 2, 12, 0, tzinfo=UTC), language="de")
    assert word_of_the_day({"language": "de"}, late_utc) == word_of_the_day({"language": "de"}, midday_utc)
    assert word_of_the_day({"language": "de"}, late_utc).value != word_of_the_day({"language": "de"}, next_day).value


def test_next_day_gives_another_word():
    today = Home(now=datetime(2027, 1, 2, 12, 0), language="de")
    tomorrow = Home(now=datetime(2027, 1, 3, 0, 1), language="de")
    assert word_of_the_day({"language": "de"}, today).value != word_of_the_day({"language": "de"}, tomorrow).value


def test_english_setting_uses_english_list_and_changes_next_day():
    day_one = Home(now=datetime(2027, 1, 2, 12, 0), language="de")
    day_two = Home(now=datetime(2027, 1, 3, 12, 0), language="de")
    card_one = word_of_the_day({"language": "en"}, day_one)
    card_two = word_of_the_day({"language": "en"}, day_two)
    assert card_one.title == "Word of the day"
    assert card_two.title == "Word of the day"
    assert (card_one.value, card_one.text) in WORDS_EN
    assert (card_two.value, card_two.text) in WORDS_EN
    assert card_one.value != card_two.value


def test_unknown_language_raises_needs_setup():
    home = Home(now=datetime(2027, 1, 2, 12, 0), language="de")
    with pytest.raises(NeedsSetup):
        word_of_the_day({"language": "fr"}, home)
