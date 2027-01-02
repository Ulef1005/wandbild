"""Tests for the House status plug-in."""
from datetime import UTC, datetime

import pytest

from wandbild.kit import Home, Item, NeedsSetup, NotThere
from wandbild.plugins.house_status import house_status

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
BASE = {"address": "http://homeassistant.local:8123/", "token": "super-secret-token"}


def _home(responses, *, language="en"):
    home = Home(now=NOW, language=language)
    seen = []

    def fake_json(url, headers=None):
        seen.append((url, headers))
        result = responses[url]
        if isinstance(result, Exception):
            raise result
        return result

    home.json = fake_json
    return home, seen


@pytest.mark.parametrize("entities", ["", "   ", "; ;"])
def test_missing_entities_raises_needs_setup(entities):
    home, _ = _home({})
    with pytest.raises(NeedsSetup):
        house_status(BASE | {"entities": entities}, home)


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
def test_bad_entity_id_raises_needs_setup(entities):
    home, _ = _home({})
    with pytest.raises(NeedsSetup):
        house_status(BASE | {"entities": entities}, home)


def test_nothing_wrong_returns_none():
    home, seen = _home({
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
    assert all(headers == {"Authorization": "Bearer super-secret-token"} for _, headers in seen)


def test_one_wrong_returns_card_with_single_item():
    home, _ = _home({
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


def test_two_wrong_returns_both_items():
    home, _ = _home({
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
    assert card.title == "At home"
    assert card.value == "2"
    assert card.items == [Item("Front door", "open"), Item("sensor.freezer", "unknown")]


def test_404_counts_as_unavailable():
    home, _ = _home({
        "http://homeassistant.local:8123/api/states/sensor.missing": NotThere("The address: HTTP 404"),
    })
    card = house_status(BASE | {"entities": "sensor.missing"}, home)
    assert card.value == "1"
    assert card.items == [Item("sensor.missing", "unavailable")]


def test_non_404_http_error_is_raised():
    home, _ = _home({
        "http://homeassistant.local:8123/api/states/sensor.broken": NotThere("The address: HTTP 405"),
    })
    with pytest.raises(NotThere, match="HTTP 405"):
        house_status(BASE | {"entities": "sensor.broken"}, home)
