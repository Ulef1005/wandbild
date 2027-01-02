"""Tests for the Ski weekend plug-in."""
import io
import json
import urllib.error
import urllib.parse
from datetime import UTC, datetime

import pytest

from wandbild import web
from wandbild.kit import Home, Item, NeedsSetup
from wandbild.plugins.ski_weekend import _parse_areas, _weekend_dates, ski_weekend


class _FakeResponse:
    def __init__(self, payload: bytes):
        self._payload = payload
        self._sent = False
        self.headers = {}

    def read1(self, size=-1):
        if self._sent:
            return b""
        self._sent = True
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _install_web(monkeypatch, handler):
    seen = []

    def fake_open(req, timeout=None):
        seen.append(req.full_url)
        result = handler(req.full_url)
        if isinstance(result, Exception):
            raise result
        return _FakeResponse(json.dumps(result).encode())

    monkeypatch.setattr(web.OPENER, "open", fake_open)
    return seen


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


def test_request_url_includes_past_days(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 14, 30, tzinfo=UTC), language="en")
    seen = _install_web(monkeypatch, lambda url: _canned_forecast())
    card = ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)
    assert len(seen) == 1
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(seen[0]).query)
    assert query["past_days"] == ["1"]
    assert "past_days=1" in seen[0]
    assert card.title == "Ski weekend"
    assert card.icon == "snow"
    assert card.items == [Item("Beispielberg", "85 cm snow", "20 cm new, −1 to −9°")]


def test_german_card_uses_wall_language_and_handles_missing_hour(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 14, 30, tzinfo=UTC), language="de")
    _install_web(monkeypatch, lambda url: _canned_forecast(hour="2027-01-07T18:00"))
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
    _install_web(monkeypatch, lambda url: payload)
    card = ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)
    assert card.items == [Item("Beispielberg", "", "15 cm new, 0 to −7°")]


def test_sunday_picks_saturday_when_daily_starts_yesterday(monkeypatch):
    home = Home(now=datetime(2027, 1, 10, 12, 0, tzinfo=UTC), language="en")
    payload = _canned_forecast(
        hour="2027-01-10T13:00",
        depth_m=0.5,
        daily_dates=["2027-01-09", "2027-01-10", "2027-01-11"],
        snowfall=[10, 5, 99],
        highs=[0, -2, 20],
        lows=[-4, -7, 15],
    )
    seen = _install_web(monkeypatch, lambda url: payload)
    card = ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)
    assert "past_days=1" in seen[0]
    assert card.items == [Item("Beispielberg", "50 cm snow", "15 cm new, 0 to −7°")]


def test_error_answer_raises_needs_setup(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 12, 0, tzinfo=UTC), language="en")
    _install_web(monkeypatch, lambda url: {"error": True, "reason": "Bad request"})
    with pytest.raises(NeedsSetup):
        ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)


@pytest.mark.parametrize("payload", [
    {"hourly": {"time": ["2027-01-07T15:00"], "snow_depth": [0.5]}},
    {"daily": {"time": ["2027-01-09"]}},
    ["not", "a", "dict"],
])
def test_answer_without_forecast_raises_value_error(monkeypatch, payload):
    home = Home(now=datetime(2027, 1, 7, 12, 0, tzinfo=UTC), language="en")
    _install_web(monkeypatch, lambda url: payload)
    with pytest.raises(ValueError, match="without a forecast for Beispielberg"):
        ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)


def test_rate_limited_propagates(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 12, 0, tzinfo=UTC), language="en")
    _install_web(
        monkeypatch,
        lambda url: urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "999"}, io.BytesIO(b"")),
    )
    with pytest.raises(web.RateLimited):
        ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)


def test_server_error_propagates(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 12, 0, tzinfo=UTC), language="en")
    monkeypatch.setattr(web, "BACKOFF", 0.0)
    _install_web(
        monkeypatch,
        lambda url: urllib.error.HTTPError(url, 503, "Service Unavailable", {}, io.BytesIO(b"")),
    )
    with pytest.raises(web.ServerError):
        ski_weekend({"areas": "Beispielberg|47.1|11.2"}, home)


def test_failed_area_read_raises(monkeypatch):
    home = Home(now=datetime(2027, 1, 7, 12, 0, tzinfo=UTC), language="en")
    calls = 0

    def handler(url):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("boom")
        return _canned_forecast()

    _install_web(monkeypatch, handler)
    with pytest.raises(RuntimeError, match="boom"):
        ski_weekend({"areas": "Beispielberg|47.1|11.2; Musterkogel|47.3|12.1"}, home)
