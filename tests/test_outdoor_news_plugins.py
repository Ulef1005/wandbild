"""Outdoor window and news headlines plug-ins, checked without touching the network."""
from datetime import datetime, timezone
import json

import pytest

from wandbild import cards, kit, web

DEFAULT_FEED = "https://feeds.bbci.co.uk/news/rss.xml"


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


def _hourly(entries, utc_offset_seconds=0):
    rows = [entry if len(entry) == 5 else (*entry, 1) for entry in entries]
    return {
        "utc_offset_seconds": utc_offset_seconds,
        "hourly": {
            "time": [entry[0] for entry in rows],
            "temperature_2m": [entry[1] for entry in rows],
            "precipitation_probability": [entry[2] for entry in rows],
            "wind_speed_10m": [entry[3] for entry in rows],
            "is_day": [entry[4] for entry in rows],
        },
    }


def _utc(year, month, day, hour, minute=0):
    # Aware clock avoids depending on the host machine's local timezone.
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def test_outdoor_groups_contiguous_hours_after_now_and_credits_open_meteo(home, monkeypatch):
    seen = []
    forecast = _hourly([
        ("2026-07-15T11:00", 20, 0, 5, 1),   # ended before now: ignored
        ("2026-07-15T12:00", 19, 10, 10, 1), # running: good
        ("2026-07-15T13:00", 21, 5, 12, 1),  # good -> 12:00 to 14:00
        ("2026-07-15T14:00", 22, 60, 10, 1), # too rainy
        ("2026-07-15T15:00", 20, 10, 10, 1), # good -> 15:00 to 16:00
        ("2026-07-15T16:00", 20, 10, 40, 1), # too windy
        ("2026-07-15T17:00", 20, 10, 10, 1), # good -> 17:00 to 18:00
        ("2026-07-15T18:00", 2, 10, 10, 1),  # too cold
        ("2026-07-15T19:00", 20, 10, 10, 1), # 4th range: capped at 3
        ("2026-07-15T22:00", 20, 0, 5, 1),   # after 21:00: ignored
        ("2026-07-16T12:00", 20, 0, 5, 1),   # tomorrow: ignored
    ], utc_offset_seconds=0)
    _outdoor_router(monkeypatch, forecast=forecast, seen=seen)
    add_on = kit.add_ons("plugin")["outdoor_window"]

    card = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 12, 30), "en"))
    assert card.title == "Lakeside"
    assert "Open-Meteo" in card.text
    assert [item.text for item in card.items] == ["12:00 to 14:00", "15:00 to 16:00", "17:00 to 18:00"]
    assert card.items[0].note == "19° to 21°"
    assert card.items[1].note == "20°"
    assert card.facts == {}
    assert any(
        "wind_speed_unit=kmh" in url
        and "timezone=auto" in url
        and "is_day" in url
        and "current=" not in url
        for url in seen
    )

    de_card = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 12, 30), "de"))
    assert "Open-Meteo" in de_card.text
    assert de_card.items[0].text == "12:00 bis 14:00"


def test_outdoor_returns_none_when_no_hour_passes(home, monkeypatch):
    forecast = _hourly([
        ("2026-07-15T10:00", 20, 0, 5, 1),   # ended before now
        ("2026-07-15T14:00", 30, 0, 5, 1),   # too warm
        ("2026-07-15T15:00", 20, 80, 5, 1),  # too rainy
        ("2026-07-15T22:00", 20, 0, 5, 1),   # after 21:00
        ("2026-07-16T14:00", 20, 0, 5, 1),   # tomorrow
    ], utc_offset_seconds=0)
    _outdoor_router(monkeypatch, forecast=forecast)
    add_on = kit.add_ons("plugin")["outdoor_window"]
    assert cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 12, 0), "en")) is None


def test_outdoor_unknown_place_raises_needs_setup(home, monkeypatch):
    _outdoor_router(monkeypatch, geo={"results": []}, forecast={})
    add_on = kit.add_ons("plugin")["outdoor_window"]
    with pytest.raises(kit.NeedsSetup, match="not found"):
        cards.run(add_on, {"place": "Nowhere"}, kit.Home(_utc(2026, 7, 15, 12, 0)))

    _outdoor_router(monkeypatch, geo={}, forecast={})
    with pytest.raises(kit.NeedsSetup, match="not found"):
        cards.run(add_on, {"place": "Nowhere"}, kit.Home(_utc(2026, 7, 15, 12, 0)))

    _outdoor_router(monkeypatch, forecast={})
    with pytest.raises(kit.NeedsSetup, match="not found"):
        cards.run(add_on, {"place": "Lakeside, Otherland"}, kit.Home(_utc(2026, 7, 15, 12, 0)))


def test_outdoor_region_matches_whole_name_or_code_only(home, monkeypatch):
    geo = {"results": [{"name": "Lakeside", "admin1": "Upper State", "country": "North Otherland",
                        "country_code": "NO", "latitude": 48.2, "longitude": 16.3}]}
    forecast = _hourly([("2026-07-15T12:00", 20, 0, 5, 1)], utc_offset_seconds=0)
    _outdoor_router(monkeypatch, geo=geo, forecast=forecast)
    add_on = kit.add_ons("plugin")["outdoor_window"]

    for query in ("Lakeside, Otherland", "Lakeside, State", "Lakeside, Upper State North Otherland"):
        with pytest.raises(kit.NeedsSetup, match="not found"):
            cards.run(add_on, {"place": query}, kit.Home(_utc(2026, 7, 15, 12, 0)))

    for query in ("Lakeside, upper state", "Lakeside, North Otherland", "Lakeside, no", "Lakeside, NO"):
        card = cards.run(add_on, {"place": query}, kit.Home(_utc(2026, 7, 15, 12, 0)))
        assert card.title == "Lakeside"


def test_outdoor_window_ended_before_place_now_is_not_shown(home, monkeypatch):
    forecast = _hourly([
        ("2026-07-15T12:00", 20, 0, 5, 1),
        ("2026-07-15T13:00", 20, 0, 5, 1),
    ], utc_offset_seconds=0)
    _outdoor_router(monkeypatch, forecast=forecast)
    add_on = kit.add_ons("plugin")["outdoor_window"]

    at_boundary = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 13, 0), "en"))
    assert [item.text for item in at_boundary.items] == ["13:00 to 14:00"]

    just_before_end = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 12, 59), "en"))
    assert [item.text for item in just_before_end.items] == ["12:00 to 14:00"]

    after_all = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 14, 0), "en"))
    assert after_all is None


def test_outdoor_uses_forecast_utc_offset_seconds(home, monkeypatch):
    # App clock is 10:30 UTC; offset +02:00 makes place_now 12:30.
    same_day = _hourly([
        ("2026-07-15T11:00", 20, 0, 5, 1),  # ended at 12:00 local <= 12:30 local
        ("2026-07-15T12:00", 19, 0, 5, 1),  # still running locally
        ("2026-07-15T13:00", 21, 0, 5, 1),  # next hour locally
    ], utc_offset_seconds=7200)
    _outdoor_router(monkeypatch, forecast=same_day)
    add_on = kit.add_ons("plugin")["outdoor_window"]
    card = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 10, 30), "en"))
    assert [item.text for item in card.items] == ["12:00 to 14:00"]

    # App clock is 22:30 UTC on 15 July; offset +02:00 makes place_now 00:30 on 16 July.
    next_day = _hourly([
        ("2026-07-15T23:00", 20, 0, 5, 1),  # previous day at place
        ("2026-07-16T08:00", 20, 0, 5, 1),  # today at place
    ], utc_offset_seconds=7200)
    _outdoor_router(monkeypatch, forecast=next_day)
    next_card = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 22, 30), "en"))
    assert [item.text for item in next_card.items] == ["08:00 to 09:00"]

    # App clock is 14:30 UTC; offset -03:00 makes place_now 11:30.
    behind = _hourly([("2026-07-15T11:00", 20, 0, 5, 1)], utc_offset_seconds=-10800)
    _outdoor_router(monkeypatch, forecast=behind)
    behind_card = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 14, 30), "en"))
    assert [item.text for item in behind_card.items] == ["11:00 to 12:00"]


def test_outdoor_dark_hours_are_never_shown(home, monkeypatch):
    forecast = _hourly([
        ("2026-07-15T12:00", 20, 0, 5, 0),  # dark
        ("2026-07-15T13:00", 20, 0, 5, 1),  # daylight
        ("2026-07-15T14:00", 20, 0, 5, 0),  # dark
        ("2026-07-15T15:00", 20, 0, 5, 1),  # daylight
    ], utc_offset_seconds=0)
    _outdoor_router(monkeypatch, forecast=forecast)
    add_on = kit.add_ons("plugin")["outdoor_window"]

    card = cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 12, 0), "en"))
    assert [item.text for item in card.items] == ["13:00 to 14:00", "15:00 to 16:00"]

    only_dark = _hourly([("2026-07-15T12:00", 20, 0, 5, 0)], utc_offset_seconds=0)
    _outdoor_router(monkeypatch, forecast=only_dark)
    assert cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 12, 0), "en")) is None


@pytest.mark.parametrize("bad_forecast", [
    [],
    {},
    {"hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": None, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": "0", "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": 3600.0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": True, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": 86400, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": 0, "hourly": []},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5, 6], "is_day": [1]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1, 1]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [True]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [False]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1.0]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [2]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [-1]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": ["1"]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [None]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [None],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": ["warm"],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["2026-07-15T12:00"], "temperature_2m": [20],
                "precipitation_probability": [True], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": 0, "hourly": {"time": ["not-a-time"], "temperature_2m": [20],
                "precipitation_probability": [0], "wind_speed_10m": [5], "is_day": [1]}},
    {"utc_offset_seconds": 0, "hourly": {"time": [], "temperature_2m": [],
                "precipitation_probability": [], "wind_speed_10m": [], "is_day": []}},
])
def test_outdoor_malformed_forecast_raises_needs_setup(home, monkeypatch, bad_forecast):
    _outdoor_router(monkeypatch, forecast=bad_forecast)
    add_on = kit.add_ons("plugin")["outdoor_window"]
    with pytest.raises(kit.NeedsSetup):
        cards.run(add_on, {"place": "Lakeside"}, kit.Home(_utc(2026, 7, 15, 12, 0)))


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
    settings_by_key = {item.key: item for item in add_on.settings}
    assert settings_by_key["feed"].type == "secret"
    assert settings_by_key["feed"].required is False
    assert settings_by_key["title"].default == ""
    assert settings_by_key["title"].required is False

    calm_card = cards.run(add_on, {"calm": True, "most": 3}, kit.Home(_utc(2026, 7, 15, 12, 0)))
    assert calm_card.title == "BBC News"
    assert [item.text for item in calm_card.items] == [
        "Awards announced for local writers",
        "New bridge opens downtown",
        "City park adds quiet reading benches",
    ]

    all_card = cards.run(add_on, {"title": "World", "calm": False, "most": 4}, kit.Home(_utc(2026, 7, 15, 12, 0)))
    assert all_card.title == "World"
    assert [item.text for item in all_card.items] == [
        "Awards announced for local writers",
        "War breaks out in border town",
        "Große Überschwemmung im Tal",
        "Heavy flooding expected next week",
    ]


def test_news_secret_feed_default_and_neutral_heading(home, monkeypatch):
    seen = []
    xml = _rss(["Botanical garden opens glasshouse"])

    def fake_request(url, **k):
        seen.append(url)
        return xml

    monkeypatch.setattr(web, "request", fake_request)
    add_on = kit.add_ons("plugin")["news_headlines"]

    empty_feed_card = cards.run(add_on, {"feed": ""}, kit.Home(_utc(2026, 7, 15, 12, 0), "en"))
    assert empty_feed_card.title == "BBC News"
    assert seen[-1] == DEFAULT_FEED

    missing_feed_card = cards.run(add_on, {}, kit.Home(_utc(2026, 7, 15, 12, 0), "de"))
    assert missing_feed_card.title == "BBC News"
    assert seen[-1] == DEFAULT_FEED

    explicit_default = cards.run(add_on, {"feed": DEFAULT_FEED}, kit.Home(_utc(2026, 7, 15, 12, 0), "en"))
    assert explicit_default.title == "BBC News"

    custom_en = cards.run(add_on, {"feed": "https://example.org/rss.xml"}, kit.Home(_utc(2026, 7, 15, 12, 0), "en"))
    assert custom_en.title == "Headlines"
    assert seen[-1] == "https://example.org/rss.xml"

    custom_de = cards.run(add_on, {"feed": "https://example.org/rss.xml"}, kit.Home(_utc(2026, 7, 15, 12, 0), "de"))
    assert custom_de.title == "Schlagzeilen"

    custom_titled = cards.run(
        add_on,
        {"feed": "https://example.org/rss.xml", "title": "Local paper"},
        kit.Home(_utc(2026, 7, 15, 12, 0), "en"),
    )
    assert custom_titled.title == "Local paper"


def test_news_filters_plural_and_verb_forms(home, monkeypatch):
    xml = _rss([
        "Storm kills power lines",
        "Trade wars reshape markets",
        "Coastal flooding closes harbor",
        "Hochwasser im Donautal",
        "Neue Abstürze gemeldet",
        "Mehrere Tote nach Unglück",
        "Starke Überschwemmungen im Süden",
        "Skilled carpenters restore town hall",
        "Diet guide from local clinic",
        "Awards announced for choir",
    ])
    monkeypatch.setattr(web, "request", lambda url, **k: xml)
    add_on = kit.add_ons("plugin")["news_headlines"]
    card = cards.run(add_on, {"calm": True, "most": 6}, kit.Home(_utc(2026, 7, 15, 12, 0), "en"))
    assert [item.text for item in card.items] == [
        "Skilled carpenters restore town hall",
        "Diet guide from local clinic",
        "Awards announced for choir",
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
        cards.run(add_on, {}, kit.Home(_utc(2026, 7, 15, 12, 0)))


def test_news_returns_none_when_all_filtered_out(home, monkeypatch):
    xml = _rss(["Earthquake shakes coast", "Angriff auf Hafen"])
    monkeypatch.setattr(web, "request", lambda url, **k: xml)
    add_on = kit.add_ons("plugin")["news_headlines"]
    assert cards.run(add_on, {"calm": True}, kit.Home(_utc(2026, 7, 15, 12, 0))) is None


@pytest.mark.parametrize("number, credit", [("outdoor_window", "Open-Meteo"), ("news_headlines", "BBC News")])
def test_new_plug_in_samples_draw(home, number, credit):
    assert not kit.problems()
    add_on = kit.add_ons("plugin")[number]
    assert isinstance(add_on.sample["card"], kit.Card)
    drawn = cards.sample(number)
    assert drawn["title"]
    assert credit in drawn["title"] or credit in drawn["text"]


def test_open_meteo_plug_ins_credit_in_place_help(home):
    plugins = kit.add_ons("plugin")
    for number in ("outdoor_window", "weather"):
        settings_by_key = {item.key: item for item in plugins[number].settings}
        assert "Weather data by Open-Meteo.com" in settings_by_key["place"].help
