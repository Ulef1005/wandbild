"""Two fields: the address of Wandbild and its key for programs."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import Wandbild, WandbildError, WrongKey, address
from .const import DOMAIN

KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class WandbildFlow(ConfigFlow, domain=DOMAIN):
    async def _error(self, url: str, key: str) -> str | None:
        try:
            await Wandbild(async_get_clientsession(self.hass), url, key.strip()).displays()
        except WrongKey:
            return "wrong_key"
        except WandbildError:
            return "no_answer"
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            try:
                url = address(user_input[CONF_URL])
            except ValueError:
                errors[CONF_URL] = "no_address"
            else:
                self._async_abort_entries_match({CONF_URL: url})
                if error := await self._error(url, user_input[CONF_API_KEY]):
                    errors[CONF_API_KEY if error == "wrong_key" else "base"] = error
                else:
                    return self.async_create_entry(title="Wandbild", data={CONF_URL: url, CONF_API_KEY: user_input[CONF_API_KEY].strip()})
        form = vol.Schema({vol.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)), vol.Required(CONF_API_KEY): KEY})
        return self.async_show_form(step_id="user", errors=errors, data_schema=self.add_suggested_values_to_schema(
            form, {CONF_URL: (user_input or {}).get(CONF_URL)}))

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors, entry = {}, self._get_reauth_entry()
        if user_input is not None:
            if error := await self._error(entry.data[CONF_URL], user_input[CONF_API_KEY]):
                errors[CONF_API_KEY if error == "wrong_key" else "base"] = error
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY].strip()})
        return self.async_show_form(step_id="reauth_confirm", errors=errors, data_schema=vol.Schema({vol.Required(CONF_API_KEY): KEY}))
