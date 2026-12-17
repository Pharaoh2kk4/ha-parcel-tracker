"""Parcel tracker integration."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url, async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, Status
from .coordinator import ParcelCoordinator
from .detector import CHOICES

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD_URL = f"/{DOMAIN}/parcel-card.js"
CARD_VERSION = "0.1.11"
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


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = ParcelCoordinator(hass, entry)
    await coordinator.async_load()
    coordinator.async_set_updated_data(coordinator.parcels)
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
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
