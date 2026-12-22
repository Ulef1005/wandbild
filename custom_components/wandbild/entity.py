"""What the image, the sensors and the buttons of a display share."""
from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import WandbildConfigEntry, WandbildCoordinator


class WandbildEntity(CoordinatorEntity[WandbildCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: WandbildCoordinator, number: int, key: str) -> None:
        super().__init__(coordinator)
        self.number = number
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}-{number}-{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={coordinator.identifier(number)}, name=self.display["name"], manufacturer="Wandbild",
            model=self.display.get("kind_name"), configuration_url=coordinator.wandbild.url)

    @property
    def display(self) -> dict:
        return self.coordinator.data[self.number]

    @property
    def available(self) -> bool:
        return super().available and self.number in self.coordinator.data


@callback
def for_each_display(entry: WandbildConfigEntry, add: AddConfigEntryEntitiesCallback,
                     make: Callable[[int], Iterable[Entity]]) -> None:
    """Make the entities of every display, and later those of each new one."""
    coordinator, known = entry.runtime_data, set()

    @callback
    def look() -> None:
        new = set(coordinator.data) - known
        known.intersection_update(coordinator.data)  # one that was removed and comes back is new
        known.update(new)
        if new:
            add([entity for number in sorted(new) for entity in make(number)])

    look()
    entry.async_on_unload(coordinator.async_add_listener(look))
