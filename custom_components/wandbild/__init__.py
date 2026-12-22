"""Wandbild's displays in Home Assistant: what hangs there, why, and three buttons."""
from __future__ import annotations

from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import Wandbild
from .coordinator import WandbildConfigEntry, WandbildCoordinator

PLATFORMS = [Platform.BUTTON, Platform.IMAGE, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: WandbildConfigEntry) -> bool:
    wandbild = Wandbild(async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_API_KEY])
    entry.runtime_data = WandbildCoordinator(hass, entry, wandbild)
    await entry.runtime_data.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WandbildConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
