"""Tests for the Word of the day plug-in."""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from wandbild.kit import Home, NeedsSetup
from wandbild.plugins.word_of_the_day import WORDS_DE, WORDS_EN, word_of_the_day

VIENNA = ZoneInfo("Europe/Vienna")


def test_word_lists_have_at_least_thirty_entries():
    assert len(WORDS_DE) >= 30
    assert len(WORDS_EN) >= 30


def test_same_word_all_day_in_vienna_time():
    early = Home(now=datetime(2027, 1, 2, 0, 1, tzinfo=VIENNA), language="de")
    late = Home(now=datetime(2027, 1, 2, 23, 59, tzinfo=VIENNA), language="de")
    card_early = word_of_the_day({"language": "de"}, early)
    card_late = word_of_the_day({"language": "de"}, late)
    assert card_early == card_late
    assert card_early.title == "Wort des Tages"
    assert card_early.icon == "note"
    assert (card_early.value, card_early.text) in WORDS_DE


def test_utc_times_on_the_same_vienna_day_match():
    early = Home(now=datetime(2027, 1, 1, 23, 1, tzinfo=UTC), language="en")
    late = Home(now=datetime(2027, 1, 2, 22, 59, tzinfo=UTC), language="en")
    assert word_of_the_day({"language": "de"}, early) == word_of_the_day({"language": "de"}, late)


def test_next_day_gives_another_word():
    today = Home(now=datetime(2027, 1, 2, 12, 0, tzinfo=VIENNA), language="de")
    tomorrow = Home(now=datetime(2027, 1, 3, 0, 1, tzinfo=VIENNA), language="de")
    assert word_of_the_day({"language": "de"}, today).value != word_of_the_day({"language": "de"}, tomorrow).value


def test_english_setting_uses_english_list_and_title():
    home = Home(now=datetime(2027, 1, 2, 12, 0, tzinfo=VIENNA), language="de")
    card = word_of_the_day({"language": "en"}, home)
    assert card.title == "Word of the day"
    assert (card.value, card.text) in WORDS_EN


def test_unknown_language_raises_needs_setup():
    home = Home(now=datetime(2027, 1, 2, 12, 0, tzinfo=VIENNA), language="de")
    with pytest.raises(NeedsSetup):
        word_of_the_day({"language": "fr"}, home)
