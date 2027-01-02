"""Tests for the 'This day in history' plug-in without touching the network."""
from datetime import datetime

import pytest

from wandbild import cards, kit


def _fake_home(monkeypatch, now, language, answer):
    asked = []
    home = kit.Home(now, language)

    def fake_json(url, headers=None):
        asked.append(url)
        return answer

    monkeypatch.setattr(home, "json", fake_json)
    return home, asked


@pytest.mark.parametrize("language, host", [("en", "en.wikipedia.org"), ("de", "de.wikipedia.org")])
def test_uses_wall_language_and_padded_date_url(home, monkeypatch, language, host):
    events = [
        {"year": 1901, "text": "First invented event.", "pages": []},
        {"year": 1955, "text": "Second invented event.", "pages": []},
    ]
    now = datetime(2026, 3, 7, 10)
    fake, asked = _fake_home(monkeypatch, now, language, {"events": events})
    add_on = kit.add_ons("plugin")["this_day"]

    card = cards.run(add_on, {}, fake)

    assert asked == [f"https://{host}/api/rest_v1/feed/onthisday/events/03/07"]
    picked = events[now.date().toordinal() % len(events)]
    assert card.title == fake.date_text(now.date())
    assert len(card.items) == 1
    assert card.items[0].when == str(picked["year"])
    assert card.items[0].text == picked["text"]
    assert "Wikipedia" in card.items[0].note
    assert "CC BY-SA 4.0" in card.items[0].note


def test_malformed_events_are_skipped(home, monkeypatch):
    events = [
        "not a dict",
        None,
        {"year": 1900},
        {"year": 1901, "text": ""},
        {"year": 1902, "text": "   "},
        {"year": 1903, "text": 42},
        {"text": "Missing year."},
        {"year": None, "text": "Null year."},
        {"year": True, "text": "Bool year."},
        {"year": 1969, "text": "Only valid event.", "pages": []},
    ]
    fake, _ = _fake_home(monkeypatch, datetime(2026, 4, 15, 10), "en", {"events": events})
    add_on = kit.add_ons("plugin")["this_day"]

    card = cards.run(add_on, {}, fake)

    assert len(card.items) == 1
    assert card.items[0].when == "1969"
    assert card.items[0].text == "Only valid event."


def test_only_malformed_events_returns_none(home, monkeypatch):
    events = ["not a dict", {"year": 1900}, {"text": "No year."}]
    fake, _ = _fake_home(monkeypatch, datetime(2026, 4, 15, 10), "en", {"events": events})
    add_on = kit.add_ons("plugin")["this_day"]

    assert cards.run(add_on, {}, fake) is None


def test_credit_names_first_page_title(home, monkeypatch):
    events = [{
        "year": 1954,
        "text": "An invented event happened.",
        "pages": [{"title": "Paper_kite"}, {"title": "Other_page"}],
    }]
    fake, _ = _fake_home(monkeypatch, datetime(2026, 5, 12, 9), "en", {"events": events})
    add_on = kit.add_ons("plugin")["this_day"]

    card = cards.run(add_on, {}, fake)

    assert card.items[0].note == "Wikipedia: Paper_kite, CC BY-SA 4.0"


def test_long_text_is_shortened_at_word_boundary(home, monkeypatch):
    long_text = ("word " * 50).strip()
    fake, _ = _fake_home(monkeypatch, datetime(2026, 5, 12, 9), "en",
                         {"events": [{"year": 1999, "text": long_text, "pages": [{"title": "Sample"}]}]})
    add_on = kit.add_ons("plugin")["this_day"]

    card = cards.run(add_on, {}, fake)
    shown = card.items[0].text
    stem = shown.removesuffix("…")

    assert shown.endswith("…")
    assert len(shown) <= 140
    assert not shown.endswith(" …")
    assert long_text.startswith(stem)
    assert long_text[len(stem)] == " "
    assert card.items[0].note == "Wikipedia: Sample, CC BY-SA 4.0, shortened"


def test_short_text_has_no_shortened_in_credit(home, monkeypatch):
    fake, _ = _fake_home(monkeypatch, datetime(2026, 5, 12, 9), "en",
                         {"events": [{"year": 1999, "text": "Short invented event.", "pages": []}]})
    add_on = kit.add_ons("plugin")["this_day"]

    card = cards.run(add_on, {}, fake)

    assert card.items[0].note == "Wikipedia, CC BY-SA 4.0"
    assert "shortened" not in card.items[0].note


def test_empty_feed_returns_none(home, monkeypatch):
    fake, _ = _fake_home(monkeypatch, datetime(2026, 1, 2, 12), "en", {"events": []})
    add_on = kit.add_ons("plugin")["this_day"]

    assert cards.run(add_on, {}, fake) is None


@pytest.mark.parametrize("bad_answer", [[], {}, {"events": None}, {"events": "not a list"}, "not a dict"])
def test_bad_feed_shape_fails_loudly(home, monkeypatch, bad_answer):
    fake, _ = _fake_home(monkeypatch, datetime(2026, 1, 2, 12), "en", bad_answer)
    add_on = kit.add_ons("plugin")["this_day"]

    with pytest.raises((KeyError, TypeError)):
        add_on.make({}, fake)
    with pytest.raises(kit.NeedsSetup, match="made a mistake"):
        cards.run(add_on, {}, fake)


def test_sample_draws_without_network(home, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("network must not be called")

    monkeypatch.setattr(kit.Home, "get", forbidden)
    monkeypatch.setattr(kit.Home, "json", forbidden)

    sample = cards.sample("this_day")

    assert sample["title"]
    assert sample["items"]
    assert "Wikipedia" in sample["items"][0]["note"]
    assert "CC BY-SA 4.0" in sample["items"][0]["note"]
