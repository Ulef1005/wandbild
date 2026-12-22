"""Another picture, back to the plan, go dark. Wandbild itself leaves a display in use alone."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import Wandbild, WandbildError
from .const import DOMAIN
from .coordinator import WandbildConfigEntry
from .entity import WandbildEntity, for_each_display

BUTTONS = {"another": Wandbild.another, "back_to_plan": Wandbild.back_to_plan, "go_dark": Wandbild.go_dark}


async def async_setup_entry(hass: HomeAssistant, entry: WandbildConfigEntry, add: AddConfigEntryEntitiesCallback) -> None:
    for_each_display(entry, add, lambda number: [WandbildButton(entry.runtime_data, number, key) for key in BUTTONS])


class WandbildButton(WandbildEntity, ButtonEntity):
    async def async_press(self) -> None:
        try:
            await BUTTONS[self.translation_key](self.coordinator.wandbild, self.number)
        except WandbildError as error:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_done",
                                     translation_placeholders={"error": str(error)}) from error
        await self.coordinator.async_request_refresh()
