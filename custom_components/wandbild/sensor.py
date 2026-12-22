"""What a display does, which picture hangs there, and why."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import REASONS, STATUSES, picture, reason, status
from .coordinator import WandbildConfigEntry
from .entity import WandbildEntity, for_each_display


def _title(display: dict) -> str | None:
    hangs = picture(display)
    return (hangs["title"] or None) and hangs["title"][:255] if hangs else None


def _about(display: dict) -> dict:
    hangs = picture(display) or {}
    return {"artist": hangs.get("artist") or None, "date": hangs.get("date") or None, "tags": hangs.get("tags") or []}


def _plan(display: dict) -> dict:
    now, later = display["now"] or {}, display["next"] or {}
    return {"moment": now.get("name") or None, "until": now.get("until"), "next": later.get("name"), "next_at": later.get("start")}


@dataclass(frozen=True, kw_only=True)
class Description(SensorEntityDescription):
    value: Callable[[dict], str | None]
    more: Callable[[dict], dict] = lambda display: {}


SENSORS = (
    Description(key="status", device_class=SensorDeviceClass.ENUM, options=STATUSES, value=status, more=_plan),
    Description(key="picture", value=_title, more=_about),
    Description(key="reason", device_class=SensorDeviceClass.ENUM, options=REASONS, value=reason),
)


async def async_setup_entry(hass: HomeAssistant, entry: WandbildConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    for_each_display(entry, add, lambda number: [WandbildSensor(entry.runtime_data, number, item) for item in SENSORS])


class WandbildSensor(WandbildEntity, SensorEntity):
    entity_description: Description

    def __init__(self, coordinator, number: int, description: Description) -> None:
        super().__init__(coordinator, number, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | None:
        return self.entity_description.value(self.display)

    @property
    def extra_state_attributes(self) -> dict:
        return self.entity_description.more(self.display)
