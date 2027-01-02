"""Tests for the 'Quote of the day' plug-in."""
from datetime import datetime, timedelta

import pytest

from wandbild import cards, kit
from wandbild.plugins import quote


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network must not be called")

    monkeypatch.setattr(kit.Home, "get", forbidden)
    monkeypatch.setattr(kit.Home, "json", forbidden)


def test_every_entry_has_author_and_both_texts():
    assert len(quote.QUOTES) == 11
    for author, en, de in quote.QUOTES:
        assert isinstance(author, str) and author.strip()
        assert isinstance(en, str) and en.strip()
        assert isinstance(de, str) and de.strip()


def test_same_day_gives_same_quote(home):
    add_on = kit.add_ons("plugin")["quote"]
    morning = cards.run(add_on, {}, kit.Home(datetime(2026, 8, 4, 6), "en"))
    evening = cards.run(add_on, {}, kit.Home(datetime(2026, 8, 4, 22), "en"))
    assert morning == evening


def test_different_day_gives_different_quote(home):
    add_on = kit.add_ons("plugin")["quote"]
    day = datetime(2026, 8, 4, 12)
    first = cards.run(add_on, {}, kit.Home(day, "en"))
    second = cards.run(add_on, {}, kit.Home(day + timedelta(days=1), "en"))
    assert (first.title, first.text) != (second.title, second.text)


def test_german_wall_gives_german_text(home):
    add_on = kit.add_ons("plugin")["quote"]
    day = datetime(2026, 8, 4, 12)
    card = cards.run(add_on, {}, kit.Home(day, "de"))
    author, _, de = quote.QUOTES[day.date().toordinal() % len(quote.QUOTES)]
    assert card.title == author
    assert card.text == de


def test_wall_language_matches_quote_sets_and_author(home):
    add_on = kit.add_ons("plugin")["quote"]
    english_texts = {en for _, en, _ in quote.QUOTES}
    german_texts = {de for _, _, de in quote.QUOTES}
    assert english_texts.isdisjoint(german_texts)

    start = datetime(2026, 8, 4, 12)
    for offset in range(len(quote.QUOTES)):
        day = start + timedelta(days=offset)
        author, en, de = quote.QUOTES[day.date().toordinal() % len(quote.QUOTES)]
        en_card = cards.run(add_on, {}, kit.Home(day, "en"))
        de_card = cards.run(add_on, {}, kit.Home(day, "de"))

        assert en_card.title == author
        assert en_card.text == en
        assert en_card.text in english_texts
        assert en_card.text not in german_texts

        assert de_card.title == author
        assert de_card.text == de
        assert de_card.text in german_texts
        assert de_card.text not in english_texts


def test_sample_draws(home):
    sample = cards.sample("quote")
    assert sample["title"] and sample["text"]
