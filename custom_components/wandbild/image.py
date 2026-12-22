"""What hangs on the wall, as a small picture."""
from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import WandbildError
from .const import hanging
from .coordinator import WandbildConfigEntry, WandbildCoordinator
from .entity import WandbildEntity, for_each_display


async def async_setup_entry(hass: HomeAssistant, entry: WandbildConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    for_each_display(entry, add, lambda number: [WandbildImage(hass, entry.runtime_data, number)])


class WandbildImage(WandbildEntity, ImageEntity):
    _attr_content_type = "image/jpeg"

    def __init__(self, hass: HomeAssistant, coordinator: WandbildCoordinator, number: int) -> None:
        WandbildEntity.__init__(self, coordinator, number, "wall")
        ImageEntity.__init__(self, hass)
        self._shown: tuple | None = None
        self._bytes: bytes | None = None
        self._look()

    def _look(self) -> None:
        now = dt_util.utcnow()
        shown = hanging(self.display, now.timestamp())
        if shown != self._shown:
            self._shown, self._bytes, self._attr_image_last_updated = shown, None, now

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.number in self.coordinator.data:
            self._look()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        shown = self._shown
        if not shown or not shown[0]:
            return None
        if self._bytes is None:
            try:
                data = await self.coordinator.wandbild.wall(self.number)
            except WandbildError:
                return None
            if shown != self._shown:  # it changed while the picture was on its way
                return data
            self._bytes = data
        return self._bytes
