"""Tests for the line_of_day, weather_warnings, and what_to_wear plug-ins without a network."""
import json
from datetime import datetime

import pytest

from wandbild import cards, kit


class FakeHome(kit.Home):
    def __init__(self, answers, now=datetime(2027, 1, 4, 10, 0), language="en"):
        super().__init__(now=now, language=language)
        self.answers = answers
        self.asked = []

    def get(self, url, headers=None, **more):
        self.asked.append(url)
        for prefix, reply in self.answers.items():
            if prefix in url:
                if isinstance(reply, Exception):
                    raise reply
                return reply
        raise AssertionError(f"unexpected URL: {url}")


GEOCODE = json.dumps({
    "results": [{"name": "Schwechat", "latitude": 48.14, "longitude": 16.47, "admin1": "Lower Austria",
                 "country": "Austria", "country_code": "AT"}]
}).encode()
NO_RESULTS = json.dumps({"results": []}).encode()


@pytest.fixture(autouse=True)
def clean():
    kit._found.clear()
    yield
    kit._found.clear()


# --- line_of_day -------------------------------------------------------------------------------------------------

def test_line_of_day_precedence_and_first_slot_wins(home):
    add_on = kit.add_ons("plugin")["line_of_day"]
    monday = kit.Home(datetime(2027, 1, 4, 12, 0), "en")
    tuesday = kit.Home(datetime(2027, 1, 5, 12, 0), "en")
    settings = {
        "when1": "any", "line1": "Fallback",
        "when2": "MON", "line2": "First Monday",
        "when3": "mon", "line3": "Second Monday",
        "when4": "01-04", "line4": "Exact date",
        "when5": "01-04", "line5": "Later exact date",
    }
    card = cards.run(add_on, settings, monday)
    assert card == kit.Card(title="Exact date", icon="note")
    assert cards.run(add_on, {k: v for k, v in settings.items() if k not in ("when4", "line4", "when5", "line5")},
                     monday) == kit.Card(title="First Monday", icon="note")
    assert cards.run(add_on, settings, tuesday) == kit.Card(title="Fallback", icon="note")


def test_line_of_day_no_match_returns_none(home):
    add_on = kit.add_ons("plugin")["line_of_day"]
    tuesday = kit.Home(datetime(2027, 1, 5, 12, 0), "en")
    assert cards.run(add_on, {}, tuesday) is None
    assert cards.run(add_on, {"when1": "mon", "line1": "Monday line", "when2": "any", "line2": ""}, tuesday) is None
    assert cards.run(add_on, {"when1": "02-29", "line1": "Leap day"}, tuesday) is None


@pytest.mark.parametrize("bad", ["2027-01-04", "monday", "13-01", "02-30", "1-4", "holiday"])
def test_line_of_day_bad_when_raises_needs_setup(home, bad):
    add_on = kit.add_ons("plugin")["line_of_day"]
    with pytest.raises(kit.NeedsSetup):
        cards.run(add_on, {"when1": bad, "line1": "Hi"}, kit.Home(datetime(2027, 1, 4, 12, 0), "en"))


def test_line_of_day_bad_when_without_line_and_sample(home):
    add_on = kit.add_ons("plugin")["line_of_day"]
    with pytest.raises(kit.NeedsSetup):
        cards.run(add_on, {"when1": "nope"}, kit.Home(datetime(2027, 1, 4, 12, 0), "en"))
    with pytest.raises(kit.NeedsSetup):
        cards.run(add_on, {"line1": "No when"}, kit.Home(datetime(2027, 1, 4, 12, 0), "en"))
    sample = cards.sample("line_of_day")
    assert sample["title"] == "First snow!" and sample["icon"] == "note"


# --- weather_warnings --------------------------------------------------------------------------------------------

def _warnings_json(*items):
    return json.dumps({
        "type": "Feature",
        "properties": {"warnings": [{"properties": item} for item in items]},
    }).encode()


def test_weather_warnings_shows_active_sorted_by_level(home):
    add_on = kit.add_ons("plugin")["weather_warnings"]
    body = _warnings_json(
        {"warntypid": 2, "warnstufeid": 1, "begin": "04.01.2027 12:00", "end": "04.01.2027 18:00",
         "text": "API TEXT MUST NOT APPEAR"},
        {"warntypid": 1, "warnstufeid": 3, "begin": "06.01.2027 14:00", "end": "06.01.2027 20:00"},
        {"warntypid": 3, "warnstufeid": 2, "begin": "04.01.2027 10:00", "end": "04.01.2027 10:00"},
    )
    fake = FakeHome({"geocoding-api.open-meteo.com": GEOCODE, "warnungen.zamg.at": body},
                    now=datetime(2027, 1, 4, 10, 0), language="en")
    card = cards.run(add_on, {"place": "Schwechat"}, fake)
    assert card.title == "Schwechat" and card.icon == "storm" and card.facts == {}
    assert card.items == [
        kit.Item("Storm", "Wed 14:00", "Red"),
        kit.Item("Snow", "10:00", "Orange"),
        kit.Item("Rain", "12:00", "Yellow"),
    ]
    assert "lang=en" in fake.asked[1]
    assert "API TEXT" not in repr(card)


def test_weather_warnings_german_labels_and_lang(home):
    add_on = kit.add_ons("plugin")["weather_warnings"]
    body = _warnings_json(
        {"warntypid": 1, "warnstufeid": 3, "begin": "04.01.2027 14:00", "end": "04.01.2027 18:00"},
    )
    fake = FakeHome({"geocoding-api.open-meteo.com": GEOCODE, "warnungen.zamg.at": body},
                    now=datetime(2027, 1, 4, 10, 0), language="de")
    card = cards.run(add_on, {"place": "Schwechat"}, fake)
    assert "lang=de" in fake.asked[1]
    assert card.items == [kit.Item("Sturm", "14:00", "Rot")]


def test_weather_warnings_none_and_expired(home):
    add_on = kit.add_ons("plugin")["weather_warnings"]
    empty = FakeHome({"geocoding-api.open-meteo.com": GEOCODE, "warnungen.zamg.at": _warnings_json()},
                     now=datetime(2027, 1, 4, 10, 0))
    assert cards.run(add_on, {"place": "Schwechat"}, empty) is None
    expired_body = _warnings_json(
        {"warntypid": 4, "warnstufeid": 2, "begin": "04.01.2027 06:00", "end": "04.01.2027 09:59"},
    )
    expired = FakeHome({"geocoding-api.open-meteo.com": GEOCODE, "warnungen.zamg.at": expired_body},
                       now=datetime(2027, 1, 4, 10, 0))
    assert cards.run(add_on, {"place": "Schwechat"}, expired) is None


def test_weather_warnings_errors_and_sample(home):
    add_on = kit.add_ons("plugin")["weather_warnings"]
    unknown = FakeHome({"geocoding-api.open-meteo.com": NO_RESULTS})
    with pytest.raises(kit.NeedsSetup, match="This town was not found."):
        cards.run(add_on, {"place": "Nowhere"}, unknown)
    not_json = FakeHome({"geocoding-api.open-meteo.com": GEOCODE, "warnungen.zamg.at": b"not json"})
    with pytest.raises(kit.NeedsSetup, match="data that can be read"):
        cards.run(add_on, {"place": "Schwechat"}, not_json)
    failing = FakeHome({"geocoding-api.open-meteo.com": GEOCODE, "warnungen.zamg.at": OSError("boom")})
    with pytest.raises(kit.NeedsSetup, match=r"The plug-in made a mistake \(OSError\)\."):
        cards.run(add_on, {"place": "Schwechat"}, failing)
    sample = cards.sample("weather_warnings")
    assert sample["title"] == "Nordheim" and sample["value"] == "" and sample["icon"] == "storm"
    assert sample["items"] == [{"text": "Storm", "when": "Fri 14:00", "note": "Orange"}]


# --- what_to_wear ------------------------------------------------------------------------------------------------

def _forecast_json(low, high, rain, code):
    return json.dumps({
        "daily": {
            "temperature_2m_min": [low],
            "temperature_2m_max": [high],
            "precipitation_probability_max": [rain],
            "weather_code": [code],
        }
    }).encode()


def test_what_to_wear_cold_and_rain(home):
    add_on = kit.add_ons("plugin")["what_to_wear"]
    fake = FakeHome({"geocoding-api.open-meteo.com": GEOCODE,
                     "api.open-meteo.com": _forecast_json(2, 8, 60, 61)})
    card = cards.run(add_on, {"place": "Schwechat"}, fake)
    assert card.title == "Schwechat" and card.value == "" and card.unit == ""
    assert card.items == [kit.Item("Warm jacket"), kit.Item("Rain boots")]
    assert card.icon == "rain"


def test_what_to_wear_warm_and_sun_and_light_clothes(home):
    add_on = kit.add_ons("plugin")["what_to_wear"]
    sunny = FakeHome({"geocoding-api.open-meteo.com": GEOCODE,
                      "api.open-meteo.com": _forecast_json(15, 25, 10, 0)})
    card = cards.run(add_on, {"place": "Schwechat"}, sunny)
    assert card.items == [kit.Item("Sun cap")] and card.icon == "sun"
    mild = FakeHome({"geocoding-api.open-meteo.com": GEOCODE,
                     "api.open-meteo.com": _forecast_json(12, 18, 10, 3)})
    assert cards.run(add_on, {"place": "Schwechat"}, mild).items == [kit.Item("Light clothes")]


def test_what_to_wear_limits_change_the_result(home):
    add_on = kit.add_ons("plugin")["what_to_wear"]
    fake = FakeHome({"geocoding-api.open-meteo.com": GEOCODE,
                     "api.open-meteo.com": _forecast_json(8, 19, 30, 1)})
    assert cards.run(add_on, {"place": "Schwechat"}, fake).items == [kit.Item("Light jacket")]
    adjusted = cards.run(add_on, {"place": "Schwechat", "cold": 10, "warm": 18, "rain": 25}, fake)
    assert adjusted.items == [kit.Item("Warm jacket"), kit.Item("Rain boots"), kit.Item("Sun cap")]
    cool_limit = cards.run(add_on, {"place": "Schwechat", "cold": 0, "warm": 25, "rain": 50}, fake)
    assert cool_limit.items == [kit.Item("Light clothes")]


def test_what_to_wear_errors_and_sample(home):
    add_on = kit.add_ons("plugin")["what_to_wear"]
    unknown = FakeHome({"geocoding-api.open-meteo.com": NO_RESULTS})
    with pytest.raises(kit.NeedsSetup, match="This town was not found."):
        cards.run(add_on, {"place": "Nowhere"}, unknown)
    failing = FakeHome({"geocoding-api.open-meteo.com": GEOCODE, "api.open-meteo.com": OSError("network down")})
    with pytest.raises(kit.NeedsSetup, match=r"The plug-in made a mistake \(OSError\)\."):
        cards.run(add_on, {"place": "Schwechat"}, failing)
    sample = cards.sample("what_to_wear")
    assert sample["title"] == "Nordheim"
    assert sample["items"] == [{"text": "Warm jacket", "when": "", "note": ""},
                               {"text": "Rain boots", "when": "", "note": ""}]
