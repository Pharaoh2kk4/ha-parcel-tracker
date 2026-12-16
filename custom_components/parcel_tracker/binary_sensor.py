"""Health sensor per adapter: on = failing for more than 24 hours."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ParcelCoordinator


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator: ParcelCoordinator = entry.runtime_data
    async_add_entities(AdapterHealth(coordinator, key) for key in coordinator.adapters)


class AdapterHealth(CoordinatorEntity[ParcelCoordinator], BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: ParcelCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_name = f"Источник {coordinator.adapters[key].name}"
        self._attr_unique_id = f"{DOMAIN}_health_{key}"
        self.entity_id = f"binary_sensor.parcel_source_{key}"

    @property
    def is_on(self) -> bool:
        return self.coordinator.is_failing(self._key)

    @property
    def extra_state_attributes(self) -> dict:
        return dict(self.coordinator.health[self._key])
