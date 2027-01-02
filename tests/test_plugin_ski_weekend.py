"""Tests for the Ski weekend plug-in."""
from datetime import UTC, datetime

import pytest

from wandbild.kit import Home, Item, NeedsSetup
from wandbild.plugins.ski_weekend import _parse_areas, _weekend_dates, ski_weekend


def _canned_forecast(*, offset_seconds=3600, hour="2027-01-07T15:00", depth_m=0.846,
                     daily_dates=None, snowfall=None, highs=None, lows=None):
    return {
        "utc_offset_seconds": offset_seconds,
        "hourly": {"time": [hour], "snow_depth": [depth_m]},
        "daily": {
            "time": daily_dates or ["2027-01-09", "2027-01-10"],
            "snowfall_sum": snowfall if snowfall is not None else [12.4, 7.2],
            "temperature_2m_max": highs if highs is not None else [-1.2, -3.0],
            "temperature_2m_min": lows if lows is not None else [-6.4, -8.6],
        },
    }


def test_parser_accepts_good_input():
    assert _parse_areas("Beispielberg|47.1|11.2; Musterkogel | -90 | 180 ;") == [
        ("Beispielberg", 47.1, 11.2),
        ("Musterkogel", -90.0, 180.0),
    ]


@pytest.mark.parametrize("raw", [
    "",
    "   ",
    "; ;",
    "Beispielberg|47.1",
    "Beispielberg|47.1|11.2|extra",
    "|47.1|11.2",
    "Beispielberg|abc|11.2",
    "Beispielberg|47.1|xyz",
    "Beispielberg|nan|11.2",
    "Beispielberg|47.1|inf",
    "Beispielberg|90.1|11.2",
    "Beispielberg|-91|11.2",
    "Beispielberg|47.1|180.1",
    "Beispielberg|47.1|-181",
])
def test_parser_rejects_bad_forms(raw):
    with pytest.raises(NeedsSetup):
        _parse_areas(raw)


def test_canned_answer_builds_expected_card(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 14, 30, tzinfo=UTC), language="en")
    monkeypatch.setattr(home, "json", lambda url, headers=None: _canned_forecast())
    card = ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)
    assert card.title == "Ski weekend"
    assert card.icon == "snow"
    assert card.items == [Item("Beispielberg", "85 cm snow", "20 cm new, −1 to −9°")]


def test_german_card_uses_wall_language_and_handles_missing_hour(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 14, 30, tzinfo=UTC), language="de")
    monkeypatch.setattr(home, "json", lambda url, headers=None: _canned_forecast(hour="2027-01-07T18:00"))
    card = ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)
    assert card.title == "Skiwochenende"
    assert card.items == [Item("Beispielberg", "", "20 cm neu, −1 bis −9°")]


@pytest.mark.parametrize("now_utc, expected_dates", [
    (datetime(2027, 1, 7, 12, 0, tzinfo=UTC), ("2027-01-09", "2027-01-10")),   # Thursday
    (datetime(2027, 1, 9, 10, 0, tzinfo=UTC), ("2027-01-09", "2027-01-10")),   # Saturday
    (datetime(2027, 1, 10, 20, 0, tzinfo=UTC), ("2027-01-09", "2027-01-10")),  # Sunday evening
])
def test_weekend_selection(monkeypatch, now_utc, expected_dates):
    sat, sun = _weekend_dates(now_utc.date())
    assert (sat.isoformat(), sun.isoformat()) == expected_dates

    home = Home(now=now_utc, language="en")
    payload = _canned_forecast(
        hour="2027-01-01T00:00",
        daily_dates=["2027-01-08", "2027-01-09", "2027-01-10", "2027-01-16", "2027-01-17"],
        snowfall=[100, 10, 5, 50, 50],
        highs=[20, 0, -2, 10, 10],
        lows=[15, -4, -7, 5, 5],
    )
    monkeypatch.setattr(home, "json", lambda url, headers=None: payload)
    card = ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)
    assert card.items == [Item("Beispielberg", "", "15 cm new, 0 to −7°")]


def test_error_answer_raises_needs_setup(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 12, 0, tzinfo=UTC), language="en")
    monkeypatch.setattr(home, "json", lambda url, headers=None: {"error": True, "reason": "Bad request"})
    with pytest.raises(NeedsSetup):
        ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)


def test_failed_area_read_raises(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 12, 0, tzinfo=UTC), language="en")
    calls = 0

    def fake_json(url, headers=None):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("boom")
        return _canned_forecast()

    monkeypatch.setattr(home, "json", fake_json)
    with pytest.raises(RuntimeError, match="boom"):
        ski_weekend({"areas": "Beispielberg|47.1|11.2; Musterkogel|47.3|12.1"}, home)
