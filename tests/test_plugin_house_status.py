"""Tests for the House status plug-in."""
import io
import json
import urllib.error
from datetime import UTC, datetime

import pytest

from wandbild import web
from wandbild.kit import Home, Item, NeedsSetup, NotThere
from wandbild.plugins.house_status import house_status

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
BASE = {"address": "http://homeassistant.local:8123/", "token": "super-secret-token"}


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


def _home(monkeypatch, responses, *, language="en"):
    home = Home(now=NOW, language=language)
    seen = []

    def fake_open(req, timeout=None):
        seen.append((req.full_url, req.get_header("Authorization")))
        result = responses[req.full_url]
        if isinstance(result, Exception):
            raise result
        return _FakeResponse(json.dumps(result).encode())

    monkeypatch.setattr(web.OPENER, "open", fake_open)
    return home, seen


@pytest.mark.parametrize("entities", ["", "   ", "; ;"])
def test_missing_entities_raises_needs_setup(monkeypatch, entities):
    home, _ = _home(monkeypatch, {})
    with pytest.raises(NeedsSetup):
        house_status(BASE | {"entities": entities}, home)


@pytest.mark.parametrize("bad", [
    {"address": ""},
    {"address": "   "},
    {"token": ""},
    {"token": "   "},
])
def test_missing_address_or_token_raises_needs_setup(monkeypatch, bad):
    home, _ = _home(monkeypatch, {})
    settings = BASE | {"entities": "binary_sensor.front_door"} | bad
    with pytest.raises(NeedsSetup):
        house_status(settings, home)


def test_absent_address_or_token_raises_needs_setup(monkeypatch):
    home, _ = _home(monkeypatch, {})
    with pytest.raises(NeedsSetup):
        house_status({"token": "super-secret-token", "entities": "binary_sensor.front_door"}, home)
    with pytest.raises(NeedsSetup):
        house_status({"address": "http://homeassistant.local:8123", "entities": "binary_sensor.front_door"}, home)


@pytest.mark.parametrize("entities", [
    "front_door",
    "Binary.door",
    "sensor.bad-name",
    "123.abc",
    "sensor.",
    ".door",
    "binary_sensor.door=",
    "binary_sensor.door=|",
])
def test_bad_entity_id_raises_needs_setup(monkeypatch, entities):
    home, _ = _home(monkeypatch, {})
    with pytest.raises(NeedsSetup):
        house_status(BASE | {"entities": entities}, home)


def test_nothing_wrong_returns_none_and_requests_each_entity(monkeypatch):
    home, seen = _home(monkeypatch, {
        "http://homeassistant.local:8123/api/states/binary_sensor.front_door": {
            "state": "off",
            "attributes": {"friendly_name": "Front door"},
        },
        "http://homeassistant.local:8123/api/states/sensor.freezer": {
            "state": "-18",
            "attributes": {"friendly_name": "Freezer"},
        },
    })
    settings = BASE | {"entities": "binary_sensor.front_door; sensor.freezer=unavailable|unknown"}
    assert house_status(settings, home) is None
    assert [url for url, _ in seen] == [
        "http://homeassistant.local:8123/api/states/binary_sensor.front_door",
        "http://homeassistant.local:8123/api/states/sensor.freezer",
    ]
    assert all(auth == "Bearer super-secret-token" for _, auth in seen)


def test_one_wrong_returns_card_with_single_item(monkeypatch):
    home, _ = _home(monkeypatch, {
        "http://homeassistant.local:8123/api/states/binary_sensor.front_door": {
            "state": "on",
            "attributes": {"friendly_name": "Front door"},
        },
        "http://homeassistant.local:8123/api/states/cover.garage": {
            "state": "closed",
            "attributes": {"friendly_name": "Garage"},
        },
    }, language="de")
    card = house_status(BASE | {"entities": "binary_sensor.front_door=on; cover.garage"}, home)
    assert card.title == "Zuhause"
    assert card.value == "1"
    assert card.icon == "house"
    assert card.facts == {"house": "attention"}
    assert card.items == [Item("Front door", "on")]
    assert "super-secret-token" not in repr(card)


def test_two_wrong_returns_both_items(monkeypatch):
    home, seen = _home(monkeypatch, {
        "http://homeassistant.local:8123/api/states/binary_sensor.front_door": {
            "state": "open",
            "attributes": {"friendly_name": "Front door"},
        },
        "http://homeassistant.local:8123/api/states/sensor.freezer": {
            "state": "unknown",
            "attributes": {},
        },
    }, language="en")
    card = house_status(BASE | {"entities": "binary_sensor.front_door; sensor.freezer"}, home)
    assert len(seen) == 2
    assert card.title == "At home"
    assert card.value == "2"
    assert card.items == [Item("Front door", "open"), Item("sensor.freezer", "unknown")]


def test_custom_states_replace_defaults(monkeypatch):
    home, _ = _home(monkeypatch, {
        "http://homeassistant.local:8123/api/states/sensor.x": {
            "state": "23",
            "attributes": {"friendly_name": "Room"},
        },
        "http://homeassistant.local:8123/api/states/sensor.y": {
            "state": "on",
            "attributes": {"friendly_name": "Other"},
        },
    })
    card = house_status(BASE | {"entities": "sensor.x=23; sensor.y=23"}, home)
    assert card.value == "1"
    assert card.items == [Item("Room", "23")]


def test_null_and_missing_state_count_as_unknown(monkeypatch):
    home, _ = _home(monkeypatch, {
        "http://homeassistant.local:8123/api/states/sensor.null_state": {
            "state": None,
            "attributes": {"friendly_name": "Null sensor"},
        },
        "http://homeassistant.local:8123/api/states/sensor.missing_state": {
            "attributes": {"friendly_name": "Missing sensor"},
        },
    })
    card = house_status(BASE | {"entities": "sensor.null_state; sensor.missing_state"}, home)
    assert card.value == "2"
    assert card.items == [Item("Null sensor", "unknown"), Item("Missing sensor", "unknown")]


def test_non_dict_answer_raises_needs_setup(monkeypatch):
    home, _ = _home(monkeypatch, {
        "http://homeassistant.local:8123/api/states/sensor.list": ["not", "a", "dict"],
    })
    with pytest.raises(NeedsSetup):
        house_status(BASE | {"entities": "sensor.list"}, home)


def test_404_is_always_listed_as_unavailable_even_with_custom_states(monkeypatch):
    url = "http://homeassistant.local:8123/api/states/sensor.missing"
    home, _ = _home(monkeypatch, {
        url: urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"")),
    })
    card = house_status(BASE | {"entities": "sensor.missing=on"}, home)
    assert card.value == "1"
    assert card.items == [Item("sensor.missing", "unavailable")]


def test_non_404_http_error_is_raised(monkeypatch):
    url = "http://homeassistant.local:8123/api/states/sensor.broken"
    home, _ = _home(monkeypatch, {
        url: urllib.error.HTTPError(url, 405, "Method Not Allowed", {}, io.BytesIO(b"")),
    })
    with pytest.raises(NotThere, match="HTTP 405"):
        house_status(BASE | {"entities": "sensor.broken"}, home)
