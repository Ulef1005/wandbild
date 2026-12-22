"""Asks Wandbild twice a minute, once for all displays."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Wandbild, WandbildError, WrongKey
from .const import DOMAIN

type WandbildConfigEntry = ConfigEntry[WandbildCoordinator]


class WandbildCoordinator(DataUpdateCoordinator[dict[int, dict]]):
    config_entry: WandbildConfigEntry

    def __init__(self, hass: HomeAssistant, entry: WandbildConfigEntry, wandbild: Wandbild) -> None:
        super().__init__(hass, logging.getLogger(__name__), config_entry=entry, name="Wandbild", update_interval=timedelta(seconds=30))
        self.wandbild = wandbild

    def identifier(self, number: int) -> tuple[str, str]:
        return DOMAIN, f"{self.config_entry.entry_id}-{number}"

    async def _async_update_data(self) -> dict[int, dict]:
        try:
            displays = await self.wandbild.displays()
        except WrongKey as error:
            raise ConfigEntryAuthFailed(str(error)) from error
        except WandbildError as error:
            raise UpdateFailed(str(error)) from error
        names = {self.identifier(number): display["name"] for number, display in displays.items()}
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id):
            name = next((names[item] for item in device.identifiers if item in names), None)
            if name is None:  # removed in Wandbild
                registry.async_remove_device(device.id)
            elif name != device.name:
                registry.async_update_device(device.id, name=name)
        return displays
