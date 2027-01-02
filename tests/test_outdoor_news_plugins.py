"""Outdoor window and news headlines plug-ins, checked without touching the network."""
from datetime import datetime
import json

import pytest

from wandbild import cards, kit, web


@pytest.fixture(autouse=True)
def clean():
    kit._found.clear()
    yield
    kit._found.clear()


def _outdoor_router(monkeypatch, geo=None, forecast=None, seen=None):
    geo = {"results": [{"name": "Lakeside", "admin1": "State", "country": "Example",
                        "country_code": "EX", "latitude": 48.2, "longitude": 16.3}]} if geo is None else geo

    def fake_request(url, **more):
        if seen is not None:
            seen.append(url)
        if "geocoding-api.open-meteo.com" in url:
            return json.dumps(geo).encode()
        if "api.open-meteo.com" in url:
            return json.dumps(forecast).encode()
        raise AssertionError(f"unexpected url: {url}")

    monkeypatch.setattr(web, "request", fake_request)


def _hourly(entries):
    return {
        "hourly": {
            "time": [entry[0] for entry in entries],
            "temperature_2m": [entry[1] for entry in entries],
            "precipitation_probability": [entry[2] for entry in entries],
            "wind_speed_10m": [entry[3] for entry in entries],
        }
    }


def test_outdoor_groups_contiguous_hours_after_now_and_credits_open_meteo(home, monkeypatch):
    seen = []
    forecast = _hourly([
        ("2026-07-15T11:00", 20, 0, 5),   # before now: ignored
        ("2026-07-15T12:00", 19, 10, 10), # good
        ("2026-07-15T13:00", 21, 5, 12),  # good -> 12:00 to 14:00
        ("2026-07-15T14:00", 22, 60, 10), # too rainy
        ("2026-07-15T15:00", 20, 10, 10), # good -> 15:00 to 16:00
        ("2026-07-15T16:00", 20, 10, 40), # too windy
        ("2026-07-15T17:00", 20, 10, 10), # good -> 17:00 to 18:00
        ("2026-07-15T18:00", 2, 10, 10),  # too cold
        ("2026-07-15T19:00", 20, 10, 10), # 4th range: capped at 3
        ("2026-07-15T22:00", 20, 0, 5),   # after 21:00: ignored
        ("2026-07-16T12:00", 20, 0, 5),   # tomorrow: ignored
    ])
    _outdoor_router(monkeypatch, forecast=forecast, seen=seen)
    add_on = kit.add_ons("plugin")["outdoor_window"]

    card = cards.run(add_on, {"place": "Lakeside"}, kit.Home(datetime(2026, 7, 15, 12, 30), "en"))
    assert card.title == "Lakeside"
    assert "Open-Meteo" in card.text
    assert [item.text for item in card.items] == ["12:00 to 14:00", "15:00 to 16:00", "17:00 to 18:00"]
    assert card.items[0].note == "19° to 21°"
    assert card.items[1].note == "20°"
    assert card.facts == {}
    assert any("wind_speed_unit=kmh" in url and "timezone=auto" in url for url in seen)

    de_card = cards.run(add_on, {"place": "Lakeside"}, kit.Home(datetime(2026, 7, 15, 12, 30), "de"))
    assert "Open-Meteo" in de_card.text
    assert de_card.items[0].text == "12:00 bis 14:00"


def test_outdoor_returns_none_when_no_hour_passes(home, monkeypatch):
    forecast = _hourly([
        ("2026-07-15T10:00", 20, 0, 5),   # before now
        ("2026-07-15T14:00", 30, 0, 5),   # too warm
        ("2026-07-15T15:00", 20, 80, 5),  # too rainy
        ("2026-07-15T22:00", 20, 0, 5),   # after 21:00
        ("2026-07-16T14:00", 20, 0, 5),   # tomorrow
    ])
    _outdoor_router(monkeypatch, forecast=forecast)
    add_on = kit.add_ons("plugin")["outdoor_window"]
    assert cards.run(add_on, {"place": "Lakeside"}, kit.Home(datetime(2026, 7, 15, 12, 0), "en")) is None


def test_outdoor_unknown_place_raises_needs_setup(home, monkeypatch):
    _outdoor_router(monkeypatch, geo={"results": []}, forecast={})
    add_on = kit.add_ons("plugin")["outdoor_window"]
    with pytest.raises(kit.NeedsSetup, match="not found"):
        cards.run(add_on, {"place": "Nowhere"}, kit.Home(datetime(2026, 7, 15, 12, 0)))

    _outdoor_router(monkeypatch, geo={}, forecast={})
    with pytest.raises(kit.NeedsSetup, match="not found"):
        cards.run(add_on, {"place": "Nowhere"}, kit.Home(datetime(2026, 7, 15, 12, 0)))

    _outdoor_router(monkeypatch, forecast={})
    with pytest.raises(kit.NeedsSetup, match="not found"):
        cards.run(add_on, {"place": "Lakeside, Otherland"}, kit.Home(datetime(2026, 7, 15, 12, 0)))


@pytest.mark.parametrize("bad_forecast", [
    [],
    {},
    {"hourly": []},
    {"hourly": {"time": ["2026-07-15T12:00"]}},
    {"hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5, 6]}},
    {"hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [None],
                "precipitation_probability": [0], "wind_speed_10m": [5]}},
    {"hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": ["warm"],
                "precipitation_probability": [0], "wind_speed_10m": [5]}},
    {"hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [True], "wind_speed_10m": [5]}},
    {"hourly": {"time": ["not-a-time"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5]}},
    {"hourly": {"time": [], "temperature_2m": [],
                "precipitation_probability": [], "wind_speed_10m": []}},
])
def test_outdoor_malformed_forecast_raises_needs_setup(home, monkeypatch, bad_forecast):
    _outdoor_router(monkeypatch, forecast=bad_forecast)
    add_on = kit.add_ons("plugin")["outdoor_window"]
    with pytest.raises(kit.NeedsSetup):
        cards.run(add_on, {"place": "Lakeside"}, kit.Home(datetime(2026, 7, 15, 12, 0)))


def _rss(titles):
    items = "".join(f"<item><title>{title}</title></item>" for title in titles)
    return f"<rss version='2.0'><channel><title>Feed</title>{items}</channel></rss>".encode("utf-8")


def test_news_keeps_order_filters_calm_whole_words_and_caps(home, monkeypatch):
    xml = _rss([
        "   ",
        "  Awards announced for local writers  ",
        "War breaks out in border town",
        "Große Überschwemmung im Tal",
        "Heavy flooding expected next week",
        "  New bridge\n opens downtown  ",
        "City park adds quiet reading benches",
        "Evening ferry adds extra stop",
    ])
    monkeypatch.setattr(web, "request", lambda url, **k: xml)
    add_on = kit.add_ons("plugin")["news_headlines"]

    calm_card = cards.run(add_on, {"calm": True, "most": 3}, kit.Home(datetime(2026, 7, 15, 12, 0)))
    assert calm_card.title == "BBC News"
    assert [item.text for item in calm_card.items] == [
        "Awards announced for local writers",
        "Heavy flooding expected next week",
        "New bridge opens downtown",
    ]

    all_card = cards.run(add_on, {"title": "World", "calm": False, "most": 4}, kit.Home(datetime(2026, 7, 15, 12, 0)))
    assert all_card.title == "World"
    assert [item.text for item in all_card.items] == [
        "Awards announced for local writers",
        "War breaks out in border town",
        "Große Überschwemmung im Tal",
        "Heavy flooding expected next week",
    ]


@pytest.mark.parametrize("payload", [
    b"<html><body>not xml",
    b"<rss><channel><title>Only channel</title></channel></rss>",
    _rss(["", "   "]),
    b"<feed><entry><title>Atom entry</title></entry></feed>",
])
def test_news_invalid_or_empty_feed_raises_needs_setup(home, monkeypatch, payload):
    monkeypatch.setattr(web, "request", lambda url, **k: payload)
    add_on = kit.add_ons("plugin")["news_headlines"]
    with pytest.raises(kit.NeedsSetup, match="does not lead to a news feed"):
        cards.run(add_on, {}, kit.Home(datetime(2026, 7, 15, 12, 0)))


def test_news_returns_none_when_all_filtered_out(home, monkeypatch):
    xml = _rss(["Earthquake shakes coast", "Angriff auf Hafen"])
    monkeypatch.setattr(web, "request", lambda url, **k: xml)
    add_on = kit.add_ons("plugin")["news_headlines"]
    assert cards.run(add_on, {"calm": True}, kit.Home(datetime(2026, 7, 15, 12, 0))) is None


@pytest.mark.parametrize("number, credit", [("outdoor_window", "Open-Meteo"), ("news_headlines", "BBC News")])
def test_new_plug_in_samples_draw(home, number, credit):
    assert not kit.problems()
    add_on = kit.add_ons("plugin")[number]
    assert isinstance(add_on.sample["card"], kit.Card)
    drawn = cards.sample(number)
    assert drawn["title"]
    assert credit in drawn["title"] or credit in drawn["text"]
