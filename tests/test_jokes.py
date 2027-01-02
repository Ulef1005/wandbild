"""Tests for the 'Jokes and facts for children' plug-in."""
from datetime import datetime, timedelta

import pytest

from wandbild import cards, kit
from wandbild.plugins import jokes


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network must not be called")

    monkeypatch.setattr(kit.Home, "get", forbidden)
    monkeypatch.setattr(kit.Home, "json", forbidden)


def test_every_entry_has_english_and_german_text():
    assert len(jokes.JOKES) >= 25
    assert len(jokes.FACTS) >= 25
    for en, de in jokes.JOKES + jokes.FACTS:
        assert isinstance(en, str) and en.strip()
        assert isinstance(de, str) and de.strip()


def test_same_date_gives_same_card(home):
    add_on = kit.add_ons("plugin")["jokes"]
    morning = cards.run(add_on, {}, kit.Home(datetime(2026, 6, 10, 7), "en"))
    evening = cards.run(add_on, {}, kit.Home(datetime(2026, 6, 10, 21), "en"))
    assert morning == evening


def test_different_dates_in_a_week_give_different_cards(home):
    add_on = kit.add_ons("plugin")["jokes"]
    start = datetime(2026, 6, 10, 12)
    seen = [cards.run(add_on, {}, kit.Home(start + timedelta(days=offset), "en")) for offset in range(7)]
    assert len({(card.title, card.text) for card in seen}) == 7
    titles = [card.title for card in seen]
    assert all(a != b for a, b in zip(titles, titles[1:]))


def test_german_wall_gives_german_text(home):
    add_on = kit.add_ons("plugin")["jokes"]
    even_day = datetime(2026, 6, 10, 12)
    if even_day.date().toordinal() % 2 != 0:
        even_day += timedelta(days=1)
    joke_card = cards.run(add_on, {}, kit.Home(even_day, "de"))
    fact_card = cards.run(add_on, {}, kit.Home(even_day + timedelta(days=1), "de"))

    assert joke_card.title == "Witz"
    assert joke_card.text in [de for _, de in jokes.JOKES]
    assert fact_card.title == "Fakt"
    assert fact_card.text in [de for _, de in jokes.FACTS]


def test_wall_language_matches_joke_and_fact_sets(home):
    add_on = kit.add_ons("plugin")["jokes"]
    english_texts = {en for en, _ in jokes.JOKES + jokes.FACTS}
    german_texts = {de for _, de in jokes.JOKES + jokes.FACTS}
    assert english_texts.isdisjoint(german_texts)

    span = 2 * max(len(jokes.JOKES), len(jokes.FACTS))
    start = datetime(2026, 6, 10, 12)
    for offset in range(span):
        day = start + timedelta(days=offset)
        en_card = cards.run(add_on, {}, kit.Home(day, "en"))
        de_card = cards.run(add_on, {}, kit.Home(day, "de"))
        assert en_card.text in english_texts
        assert en_card.text not in german_texts
        assert de_card.text in german_texts
        assert de_card.text not in english_texts


def test_sample_draws(home):
    sample = cards.sample("jokes")
    assert sample["title"] and sample["text"]
