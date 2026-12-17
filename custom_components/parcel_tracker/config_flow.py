"""Setup from the UI: nothing to fill in. Options: days and the Telegram bot."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.storage import Store

from .const import (
    CONF_ARCHIVE_DAYS,
    CONF_STUCK_DAYS,
    CONF_TG_ALLOWED,
    CONF_TG_TOKEN,
    CONF_TG_USERNAME,
    DEFAULT_ARCHIVE_DAYS,
    DEFAULT_STUCK_DAYS,
    DOMAIN,
    TG_STORE,
)
from .telegram import TelegramError, call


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
        return self.async_show_menu(
            step_id="init", menu_options=["general", "telegram", "telegram_users"]
        )

    def _save(self, changes: dict):
        return self.async_create_entry(data={**self.config_entry.options, **changes})

    async def async_step_general(self, user_input=None):
        if user_input is not None:
            return self._save(user_input)
        options = self.config_entry.options
        # A box keeps the value visible; a slider shows it only while dragged.
        days = vol.All(
            NumberSelector(
                NumberSelectorConfig(
                    min=1,
                    max=120,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="дн.",
                )
            ),
            vol.Coerce(int),
        )
        return self.async_show_form(
            step_id="general",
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

    async def async_step_telegram(self, user_input=None):
        errors = {}
        if user_input is not None:
            token = user_input.get(CONF_TG_TOKEN, "").strip()
            if not token:  # an empty field switches the bot off
                return self._save({CONF_TG_TOKEN: "", CONF_TG_USERNAME: ""})
            try:
                me = await call(async_get_clientsession(self.hass), token, "getMe")
            except TelegramError as err:
                errors["base"] = "bad_token" if err.code in (401, 404) else "no_link"
            else:
                return self._save(
                    {CONF_TG_TOKEN: token, CONF_TG_USERNAME: me.get("username", "")}
                )
        current = self.config_entry.options.get(CONF_TG_TOKEN, "")
        return self.async_show_form(
            step_id="telegram",
            data_schema=vol.Schema({
                vol.Optional(
                    CONF_TG_TOKEN, description={"suggested_value": current}
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }),
            errors=errors,
        )

    async def async_step_telegram_users(self, user_input=None):
        if user_input is not None:
            return self._save({CONF_TG_ALLOWED: user_input.get(CONF_TG_ALLOWED, [])})
        allowed = self.config_entry.options.get(CONF_TG_ALLOWED, [])
        chats = (await Store(self.hass, 1, TG_STORE).async_load() or {}).get("chats", {})
        chats = {
            **{chat: chat for chat in allowed},
            **{chat: f"{c['name']} @{c['username']}" for chat, c in chats.items()},
        }
        username = self.config_entry.options.get(CONF_TG_USERNAME)
        return self.async_show_form(
            step_id="telegram_users",
            data_schema=vol.Schema({
                vol.Optional(CONF_TG_ALLOWED, default=allowed): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(value=chat, label=f"{name} ({chat})")
                            for chat, name in chats.items()
                        ],
                        multiple=True,
                    )
                ),
            }),
            description_placeholders={
                "bot": f"@{username}" if username else "ещё не подключён"
            },
        )
