"""Setup from the UI: nothing to fill in, only two optional settings."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    OptionsFlowWithReload,
)
from homeassistant.core import callback

from .const import (
    CONF_ARCHIVE_DAYS,
    CONF_STUCK_DAYS,
    DEFAULT_ARCHIVE_DAYS,
    DEFAULT_STUCK_DAYS,
    DOMAIN,
)


class ParcelConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="Трекер посылок", data={})

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry):
        return ParcelOptionsFlow()


class ParcelOptionsFlow(OptionsFlowWithReload):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        days = vol.All(vol.Coerce(int), vol.Range(min=1, max=120))
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(
                    CONF_STUCK_DAYS,
                    default=options.get(CONF_STUCK_DAYS, DEFAULT_STUCK_DAYS),
                ): days,
                vol.Required(
                    CONF_ARCHIVE_DAYS,
                    default=options.get(CONF_ARCHIVE_DAYS, DEFAULT_ARCHIVE_DAYS),
                ): days,
            }),
        )
