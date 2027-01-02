"""Tests for the football_results and home_server plug-ins."""
import json
import os
import time
from datetime import datetime

import pytest

from wandbild import cards, kit, web


def _json_bytes(data) -> bytes:
    return json.dumps(data).encode()


def _match(
    team1="Example United",
    team2="Sample FC",
    kickoff_utc="2027-01-01T14:30:00Z",
    finished=True,
    results=None,
    short1="",
    short2="",
    kickoff_local=None,
):
    entry = {
        "matchID": 1001,
        "matchIsFinished": finished,
        "team1": {"teamName": team1, "shortName": short1},
        "team2": {"teamName": team2, "shortName": short2},
        "matchResults": results if results is not None else [{"resultOrderID": 2, "pointsTeam1": 2, "pointsTeam2": 1, "resultTypeID": 2}],
    }
    if kickoff_utc is not None:
        entry["matchDateTimeUTC"] = kickoff_utc
    if kickoff_local is not None:
        entry["matchDateTime"] = kickoff_local
    return entry


def _run_football(values, now=None, language="en"):
    add_on = kit.add_ons("plugin")["football_results"]
    return cards.run(add_on, values, kit.Home(now or datetime(2027, 1, 2, 18, 0), language))


def _run_home_server(values, now=None, language="en"):
    add_on = kit.add_ons("plugin")["home_server"]
    return cards.run(add_on, values, kit.Home(now or datetime(2027, 1, 2, 18, 0), language))


def test_football_running_match_shows_score_and_now_playing(home, monkeypatch):
    matches = [
        _match(
            kickoff_utc="2027-01-02T16:30:00Z",
            finished=False,
            results=[
                {"resultOrderID": 1, "pointsTeam1": 1, "pointsTeam2": 0, "resultTypeID": 1},
                {"resultOrderID": 2, "pointsTeam1": 2, "pointsTeam2": 1, "resultTypeID": 2},
            ],
        )
    ]
    monkeypatch.setattr(web, "request", lambda url, **k: _json_bytes(matches))
    card = _run_football({"league": "bl1", "club": "Example United"}, datetime(2027, 1, 2, 18, 0))
    assert card.title == "Example United"
    assert card.value == "2:1"
    assert card.text == "Now playing"


def test_football_finished_and_next_match(home, monkeypatch):
    old_tz = os.environ.get("TZ")
    monkeypatch.setenv("TZ", "Europe/Vienna")
    try:
        time.tzset()
        matches = [
            _match(team1="Example United", team2="Sample FC", kickoff_utc="2026-12-20T14:30:00Z", finished=True),
            _match(team1="City Rovers", team2="Example United", kickoff_utc="2027-01-09T14:30:00Z", finished=False, results=[]),
        ]
        monkeypatch.setattr(web, "request", lambda url, **k: _json_bytes(matches))
        card = _run_football({"league": "bl1", "club": "Example United"}, datetime(2027, 1, 2, 18, 0))
        assert card.value == "2:1"
        assert "Last result" in card.text and "Sample FC" in card.text
        assert len(card.items) == 1
        assert card.items[0].text == "City Rovers"
        assert "15:30" in card.items[0].when
        assert card.items[0].note == "next"
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()


def test_football_club_not_in_league_raises_needs_setup(home, monkeypatch):
    matches = [_match(team1="Other FC", team2="Sample FC")]
    monkeypatch.setattr(web, "request", lambda url, **k: _json_bytes(matches))
    with pytest.raises(kit.NeedsSetup, match="not found"):
        _run_football({"league": "bl1", "club": "Example United"})


def test_football_no_matches_in_either_season_raises_needs_setup(home, monkeypatch):
    asked = []

    def fake(url, **k):
        asked.append(url)
        return _json_bytes([])

    monkeypatch.setattr(web, "request", fake)
    with pytest.raises(kit.NeedsSetup, match="not found"):
        _run_football({"league": "bl1", "club": "Example United"})
    assert len(asked) == 2


def test_football_nothing_to_say_returns_none(home, monkeypatch):
    matches = [_match(team1="Example United", team2="Sample FC", finished=True, results=[])]
    monkeypatch.setattr(web, "request", lambda url, **k: _json_bytes(matches))
    assert _run_football({"league": "bl1", "club": "Example United"}) is None


def test_football_changes_with_league_and_club(home, monkeypatch):
    by_league = {
        "bl1": [_match(team1="Example United", team2="Sample FC", results=[{"resultOrderID": 2, "pointsTeam1": 3, "pointsTeam2": 0, "resultTypeID": 2}])],
        "bl2": [_match(team1="North Town", team2="Harbor FC", results=[{"resultOrderID": 2, "pointsTeam1": 1, "pointsTeam2": 4, "resultTypeID": 2}])],
    }

    def fake(url, **k):
        for code, data in by_league.items():
            if f"/{code}/" in url:
                return _json_bytes(data)
        return _json_bytes([])

    monkeypatch.setattr(web, "request", fake)
    first = _run_football({"league": "bl1", "club": "Example United"})
    second = _run_football({"league": "bl2", "club": "North Town"})
    assert first.value == "3:0" and "Sample FC" in first.text
    assert second.value == "1:4" and "Harbor FC" in second.text


def test_football_utc_kickoff_converted_to_local_zone(home, monkeypatch):
    old_tz = os.environ.get("TZ")
    monkeypatch.setenv("TZ", "Europe/Vienna")
    try:
        time.tzset()
        matches = [
            _match(
                team1="Example United",
                team2="Sample FC",
                kickoff_utc="2027-01-03T13:45:00Z",
                finished=False,
                results=[],
            )
        ]
        monkeypatch.setattr(web, "request", lambda url, **k: _json_bytes(matches))
        card = _run_football({"league": "bl1", "club": "Example United"}, datetime(2027, 1, 2, 12, 0))
        assert "14:45" in card.items[0].when
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()


def test_football_local_fallback_when_utc_missing(home, monkeypatch):
    old_tz = os.environ.get("TZ")
    monkeypatch.setenv("TZ", "Europe/Vienna")
    try:
        time.tzset()
        matches = [
            _match(
                team1="Example United",
                team2="Sample FC",
                kickoff_utc=None,
                kickoff_local="2027-01-03T15:00:00",
                finished=False,
                results=[],
            )
        ]
        monkeypatch.setattr(web, "request", lambda url, **k: _json_bytes(matches))
        card = _run_football({"league": "bl1", "club": "Example United"}, datetime(2027, 1, 2, 12, 0))
        assert "15:00" in card.items[0].when
    finally:
        if old_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old_tz
        time.tzset()


def test_football_rejects_bad_league_code(home):
    with pytest.raises(kit.NeedsSetup):
        _run_football({"league": "bl1/extra", "club": "Example United"})


@pytest.mark.parametrize(
    "payload",
    [
        {"not": "a list"},
        [{"matchID": 1}],
        [_match(results=[{"resultOrderID": 1, "pointsTeam1": "two", "pointsTeam2": 1, "resultTypeID": 2}])],
    ],
)
def test_football_wrong_typed_answers_raise_needs_setup(home, monkeypatch, payload):
    monkeypatch.setattr(web, "request", lambda url, **k: _json_bytes(payload))
    with pytest.raises(kit.NeedsSetup, match="expected form"):
        _run_football({"league": "bl1", "club": "Example United"})


def test_football_sample_card_exists(home):
    assert cards.sample("football_results") is not None


def _kuma_fake(pages: dict, heartbeats: dict):
    def fake(url, **k):
        if "/api/status-page/heartbeat/" in url:
            slug = url.rsplit("/", 1)[-1]
            return _json_bytes(heartbeats[slug])
        slug = url.rsplit("/", 1)[-1]
        return _json_bytes(pages[slug])

    return fake


def test_home_server_all_monitors_up(home, monkeypatch):
    pages = {"home": {"publicGroupList": [{"monitorList": [{"id": 1, "name": "Photos"}, {"id": 2, "name": "Notes"}]}]}}
    beats = {"home": {"heartbeatList": {"1": [{"status": 1, "msg": "ok"}], "2": [{"status": 1, "msg": "ok"}]}}}
    monkeypatch.setattr(web, "request", _kuma_fake(pages, beats))
    card = _run_home_server({"address": "https://kuma.example.org/status/home"})
    assert card.value == "All fine"
    assert card.facts == {"server": "fine"}


def test_home_server_one_down_hides_msg(home, monkeypatch):
    secret_msg = "connect failed at http://10.0.0.42:8080/internal"
    pages = {"home": {"publicGroupList": [{"monitorList": [{"id": 1, "name": "Photos"}, {"id": 2, "name": "Notes"}]}]}}
    beats = {
        "home": {
            "heartbeatList": {
                "1": [{"status": 1, "msg": "ok", "ping": 12}],
                "2": [{"status": 0, "msg": secret_msg, "ping": 0}],
            }
        }
    }
    monkeypatch.setattr(web, "request", _kuma_fake(pages, beats))
    card = _run_home_server({"address": "https://kuma.example.org/status/home"})
    assert card.value == "1"
    assert card.unit == "not up"
    assert card.facts == {"server": "down"}
    assert len(card.items) == 1
    assert card.items[0].text == "Notes"
    assert card.items[0].when == "Down"
    assert secret_msg not in repr(card)
    assert "10.0.0.42" not in repr(card)


def test_home_server_status_words_and_missing_heartbeat(home, monkeypatch):
    pages = {
        "home": {
            "publicGroupList": [
                {
                    "monitorList": [
                        {"id": 1, "name": "Web"},
                        {"id": 2, "name": "Mail"},
                        {"id": 3, "name": "Backups"},
                    ]
                }
            ]
        }
    }
    beats = {
        "home": {
            "heartbeatList": {
                "1": [{"status": 2, "msg": "slow"}],
                "2": [{"status": 3, "msg": "patching"}],
            }
        }
    }
    monkeypatch.setattr(web, "request", _kuma_fake(pages, beats))
    en = _run_home_server({"address": "https://kuma.example.org/status/home"}, language="en")
    de = _run_home_server({"address": "https://kuma.example.org/status/home"}, language="de")
    assert [(i.text, i.when) for i in en.items] == [("Web", "Pending"), ("Mail", "Maintenance"), ("Backups", "Down")]
    assert [(i.text, i.when) for i in de.items] == [("Web", "Prüfung"), ("Mail", "Wartung"), ("Backups", "Ausfall")]


@pytest.mark.parametrize(
    "address",
    [
        "https://kuma.example.org/dashboard",
        "kuma.example.org/status/home",
        "ftp://kuma.example.org/status/home",
        "https://kuma.example.org/status/",
    ],
)
def test_home_server_bad_address_hides_value(home, address):
    with pytest.raises(kit.NeedsSetup) as info:
        _run_home_server({"address": address})
    assert address not in str(info.value)
    assert "kuma.example.org" not in str(info.value)


def test_home_server_malformed_url_raises_needs_setup(home):
    address = "http://[bad/status/home"
    with pytest.raises(kit.NeedsSetup) as info:
        _run_home_server({"address": address})
    assert address not in str(info.value)
    assert "[bad" not in str(info.value)


def test_home_server_changes_with_slug(home, monkeypatch):
    pages = {
        "home": {"publicGroupList": [{"monitorList": [{"id": 1, "name": "Media"}]}]},
        "office": {"publicGroupList": [{"monitorList": [{"id": 2, "name": "Wiki"}]}]},
    }
    beats = {
        "home": {"heartbeatList": {"1": [{"status": 1}]}},
        "office": {"heartbeatList": {"2": [{"status": 0}]}},
    }
    monkeypatch.setattr(web, "request", _kuma_fake(pages, beats))
    first = _run_home_server({"address": "https://kuma.example.org/status/home"})
    second = _run_home_server({"address": "https://kuma.example.org/status/office"})
    assert first.value == "All fine"
    assert second.value == "1" and second.items[0].text == "Wiki"


def test_home_server_wrong_typed_heartbeat_raises_needs_setup(home, monkeypatch):
    pages = {"home": {"publicGroupList": [{"monitorList": [{"id": 1, "name": "Media"}]}]}}
    beats = {"home": {"heartbeatList": ["not", "a", "dict"]}}
    monkeypatch.setattr(web, "request", _kuma_fake(pages, beats))
    with pytest.raises(kit.NeedsSetup, match="expected form"):
        _run_home_server({"address": "https://kuma.example.org/status/home"})


def test_home_server_no_monitors_raises_needs_setup(home, monkeypatch):
    pages = {"home": {"publicGroupList": [{"monitorList": []}]}}
    beats = {"home": {"heartbeatList": {}}}
    monkeypatch.setattr(web, "request", _kuma_fake(pages, beats))
    with pytest.raises(kit.NeedsSetup, match="no monitors"):
        _run_home_server({"address": "https://kuma.example.org/status/home"})


def test_home_server_sample_card_exists(home):
    assert cards.sample("home_server") is not None
