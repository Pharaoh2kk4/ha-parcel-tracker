"""Parcel tracker integration."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.components import persistent_notification
from homeassistant.components.frontend import add_extra_js_url, async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service import async_register_admin_service
from homeassistant.helpers.storage import Store

from .const import (
    CONF_TG_ALLOWED,
    CONF_TG_MODE,
    CONF_TG_NOTIFY,
    CONF_TG_TOKEN,
    CONF_TG_USERNAME,
    DOMAIN,
    EVENT_STATUS_CHANGED,
    STATUS_RU,
    TG_STORE,
    Status,
)
from .coordinator import ParcelCoordinator
from .detector import CHOICES
from .sensor import _details
from .telegram import Access, Bot, TelegramError
from .telegram import call as tg_call

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD_URL = f"/{DOMAIN}/parcel-card.js"
CARD_VERSION = "0.1.17"
PANEL_PATH = "parcel-tracker"


def _coordinator(hass: HomeAssistant) -> ParcelCoordinator:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Интеграция «Трекер посылок» не настроена")
    return entries[0].runtime_data


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    async def add(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        await coordinator.async_add(
            call.data["number"],
            call.data.get("name"),
            call.data.get("phone"),
            call.data.get("alt_number"),
            call.data.get("carrier"),
        )
        hass.async_create_task(coordinator.async_refresh())

    async def remove(call: ServiceCall) -> None:
        await _coordinator(hass).async_remove(call.data["number"])

    async def refresh(call: ServiceCall) -> None:
        await _coordinator(hass).async_force_refresh(call.data.get("number"))

    async def set_status(call: ServiceCall) -> None:
        await _coordinator(hass).async_set_status(
            call.data["number"], call.data["status"], call.data.get("text")
        )

    number = {vol.Required("number"): cv.string}
    hass.services.async_register(
        DOMAIN, "add", add,
        vol.Schema({
            **number,
            vol.Optional("name"): cv.string,
            vol.Optional("phone"): cv.string,
            vol.Optional("alt_number"): cv.string,
            vol.Optional("carrier"): vol.In(["auto", *CHOICES]),
        }),
    )
    async def import_events(call: ServiceCall) -> None:
        await _coordinator(hass).async_import(call.data["number"], call.data["text"])

    hass.services.async_register(
        DOMAIN, "import_events", import_events,
        vol.Schema({vol.Required("number"): cv.string, vol.Required("text"): cv.string}),
    )

    async def telegram_access(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        if not coordinator.telegram:
            raise ServiceValidationError("Telegram-бот не подключён")
        chat_id, allow = call.data["chat_id"], call.data["allow"]
        access = coordinator.telegram["access"]
        if chat_id not in access.chats and chat_id not in access.allowed:
            raise ServiceValidationError("Такой запрос не найден")
        access.decide(chat_id, allow)
        entry = hass.config_entries.async_loaded_entries(DOMAIN)[0]
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, CONF_TG_ALLOWED: sorted(access.allowed)},
        )
        persistent_notification.async_dismiss(hass, f"{DOMAIN}_tg_{chat_id}")
        await coordinator.telegram["changed"](None)
        await coordinator.telegram["welcome" if allow else "close"](chat_id)

    async def telegram_connect(call: ServiceCall) -> None:
        """Connect the bot with this token, an empty one disconnects."""
        _coordinator(hass)
        entry = hass.config_entries.async_loaded_entries(DOMAIN)[0]
        token, username = call.data["token"].strip(), ""
        if token:
            try:
                me = await tg_call(async_get_clientsession(hass), token, "getMe")
            except TelegramError as err:
                raise ServiceValidationError(
                    "Telegram не принял токен" if err.code in (401, 404)
                    else "Не удалось связаться с Telegram"
                ) from None
            username = me.get("username", "")
        hass.config_entries.async_update_entry(
            entry,
            options={**entry.options, CONF_TG_TOKEN: token, CONF_TG_USERNAME: username},
        )
        hass.config_entries.async_schedule_reload(entry.entry_id)

    async_register_admin_service(
        hass, DOMAIN, "telegram_connect", telegram_connect,
        vol.Schema({vol.Required("token"): cv.string}),
    )

    async def telegram_mode(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        if not coordinator.telegram:
            raise ServiceValidationError("Telegram-бот не подключён")
        mode, notify = call.data["mode"], call.data["notify"]
        entry = hass.config_entries.async_loaded_entries(DOMAIN)[0]
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_TG_MODE: mode, CONF_TG_NOTIFY: notify}
        )
        await coordinator.telegram["set_mode"](mode, notify)
        coordinator.async_update_listeners()

    async_register_admin_service(
        hass, DOMAIN, "telegram_mode", telegram_mode,
        vol.Schema({
            vol.Required("mode"): vol.In(["input", "full"]),
            vol.Required("notify"): cv.boolean,
        }),
    )

    async def telegram_unblock(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        chat_id = call.data["chat_id"]
        telegram = coordinator.telegram
        if not telegram or not telegram["access"].denied(chat_id):
            raise ServiceValidationError("Заблокированный чат не найден")
        telegram["access"].unblock(chat_id)
        await telegram["changed"](None)
        await telegram["unblocked"](chat_id)

    async_register_admin_service(
        hass, DOMAIN, "telegram_unblock", telegram_unblock,
        vol.Schema({vol.Required("chat_id"): cv.string}),
    )

    # Only administrators decide who may use the bot.
    async_register_admin_service(
        hass, DOMAIN, "telegram_access", telegram_access,
        vol.Schema({vol.Required("chat_id"): cv.string, vol.Required("allow"): cv.boolean}),
    )
    hass.services.async_register(DOMAIN, "remove", remove, vol.Schema(number))
    hass.services.async_register(
        DOMAIN, "refresh", refresh, vol.Schema({vol.Optional("number"): cv.string})
    )
    hass.services.async_register(
        DOMAIN, "set_status", set_status,
        vol.Schema({
            **number,
            vol.Required("status"): vol.In([s.value for s in Status]),
            vol.Optional("text"): cv.string,
        }),
    )

    card = Path(__file__).parent / "frontend" / "parcel-card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(card), False)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={CARD_VERSION}")
    return True


async def _start_bot(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: ParcelCoordinator
) -> None:
    token = entry.options.get(CONF_TG_TOKEN)
    if not token:
        return
    store: Store = Store(hass, 1, TG_STORE)
    stored = (await store.async_load() or {}).get("chats", {})
    access = Access(stored, entry.options.get(CONF_TG_ALLOWED, []))

    async def changed(request: str | None) -> None:
        await store.async_save({"chats": access.chats})
        coordinator.async_update_listeners()
        if request:
            who = access.chats[request]
            persistent_notification.async_create(
                hass,
                f"{who['name']} @{who['username']} (ID {request}) просит доступ. "
                "Разрешить или отклонить: страница «Посылки», вкладка Telegram.",
                title="Telegram: запрос доступа",
                notification_id=f"{DOMAIN}_tg_{request}",
            )

    async def add(number: str, name: str, phone: str) -> None:
        await coordinator.async_add(number, name or None, phone or None, None)
        hass.async_create_task(coordinator.async_refresh())

    def parcels() -> list[dict]:
        return [
            {**_details(p, coordinator.stuck_days, limit=40), "archived": p["archived"]}
            for p in coordinator.parcels.values()
        ]

    async def refresh(number: str) -> None:
        try:
            await coordinator.async_force_refresh(number)
        except ServiceValidationError:
            pass  # asked a moment ago, the screen shows what is known

    bot = Bot(
        async_get_clientsession(hass), token,
        access, add, parcels, refresh, changed,
        entry.options.get(CONF_TG_MODE, "input"), entry.options.get(CONF_TG_NOTIFY, True),
    )
    coordinator.telegram = {
        "bot": entry.options.get(CONF_TG_USERNAME, ""),
        "access": access,
        "welcome": bot.welcome,
        "close": bot.close,
        "unblocked": bot.unblocked,
        "set_mode": bot.set_mode,
        "settings": lambda: {"mode": bot.mode, "notify": bot.notify},
        "changed": changed,
    }

    async def notify(event: Event) -> None:
        data = event.data
        title = "застряла?" if data["stuck"] else data["status_name"]
        details = " · ".join(filter(None, (data["location"], data["text"])))
        await bot.broadcast(f"📦 {data['name']}: {title}\n{details}".strip())

    entry.async_on_unload(hass.bus.async_listen(EVENT_STATUS_CHANGED, notify))
    entry.async_create_background_task(hass, bot.run(), f"{DOMAIN}_telegram")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = ParcelCoordinator(hass, entry)
    await coordinator.async_load()
    coordinator.async_set_updated_data(coordinator.parcels)
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _start_bot(hass, entry, coordinator)
    # The sidebar page appears with the integration, nothing to set up by hand.
    await async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="parcel-tracker-panel",
        sidebar_title="Посылки",
        sidebar_icon="mdi:package-variant-closed",
        module_url=f"{CARD_URL}?v={CARD_VERSION}",
    )
    # Poll in the background so a slow carrier does not delay HA startup.
    entry.async_create_background_task(
        hass, coordinator.async_refresh(), f"{DOMAIN}_first_refresh"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        async_remove_panel(hass, PANEL_PATH)
    return unloaded
