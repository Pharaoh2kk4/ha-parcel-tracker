"""One sensor per parcel plus the "on the way" counter."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .adapters import ADAPTERS
from .const import DOMAIN, EVENTS_IN_ATTRIBUTES, PROGRESS, STATUS_RU, Status
from .coordinator import ParcelCoordinator
from .detector import manual_pages, targets
from .models import Event
from .timeline import status_history
from .translate import russian


def _sources(parcel: dict) -> list[dict]:
    """Carrier pages: where the parcel was found, or, until then, where we look."""
    found = {event["source"] for event in parcel["events"]}
    pages = [
        (adapter, {"url": adapter.page_url.format(code)})
        for code, adapters in targets(parcel)
        for adapter in ADAPTERS
        if adapter.id in adapters
    ]
    return [
        {"name": adapter.name, "url": page["url"], "found": adapter.id in found,
         "side": adapter.side}
        for adapter, page in pages
        if adapter.id in found or not found & {a.id for a in ADAPTERS}
    ]


def _unique_id(number: str) -> str:
    return f"{DOMAIN}_{number}"


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator: ParcelCoordinator = entry.runtime_data
    known: dict[str, ParcelSensor] = {}
    registry = er.async_get(hass)

    @callback
    def sync() -> None:
        active = {n for n, p in coordinator.parcels.items() if not p["archived"]}
        new = {n: ParcelSensor(coordinator, n) for n in active - known.keys()}
        known.update(new)
        if new:
            async_add_entities(new.values())
        for number in list(known.keys() - active):
            del known[number]
            if entity_id := registry.async_get_entity_id(
                "sensor", DOMAIN, _unique_id(number)
            ):
                registry.async_remove(entity_id)

    async_add_entities([InTransitSensor(coordinator)])
    entry.async_on_unload(coordinator.async_add_listener(sync))
    sync()


def _details(parcel: dict, stuck_days: int, limit: int = EVENTS_IN_ATTRIBUTES) -> dict:
    """What the card shows for a parcel, active or archived."""
    # Translated on the way out, so already stored events are covered too.
    events = [
        {**e, "text_ru": russian(e["code"], e["text"], e["status"])}
        for e in parcel["events"]
    ]
    last = events[-1] if events else {}
    status = Status(parcel["status"])
    since = datetime.fromisoformat(last.get("time") or parcel["added"])
    changes = status_history(
        [Event.from_dict(e) for e in events], parcel["stuck"], stuck_days
    )
    # Only the last 4 digits of the phone ever leave, in the SF Express hint.
    return {
        "tracking_number": parcel["number"],
        "alt_number": parcel.get("alt_number"),
        "parcel_name": parcel["name"],
        "carrier": parcel["carrier"],
        "sources": _sources(parcel),
        "unavailable": [
            {"name": adapter.name, "url": adapter.page_url.format(code), "side": adapter.side}
            for code, adapters in targets(parcel)
            for adapter in ADAPTERS
            if adapter.id in adapters and adapter.id in parcel.get("unavailable", [])
        ],
        "manual": [
            page
            for code in filter(None, (parcel["number"], parcel.get("alt_number")))
            for page in manual_pages(code, parcel.get("phone"), parcel.get("source"))
        ],
        "handoff": parcel.get("handoff"),
        "numbers": parcel.get("numbers", []),
        "checked_at": parcel.get("checked_at"),
        "hint": parcel["hint"] if not events else "",
        "status_name": STATUS_RU[status],
        "progress": PROGRESS[status],
        "stuck": parcel["stuck"],
        "days_without_movement": max((dt_util.utcnow() - since).days, 0),
        "location": last.get("location", ""),
        "last_event": last.get("text_ru", ""),
        "last_event_time": last.get("time"),
        "added": parcel["added"],
        "status_history": [
            {**change, "status_name": STATUS_RU[Status(change["status"])]}
            for change in changes[::-1]
        ],
        "events": events[::-1][:limit],
    }


class ParcelSensor(CoordinatorEntity[ParcelCoordinator], SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [s.value for s in Status]
    _attr_translation_key = "parcel"
    # Long logs are for the card; keeping them out of the recorder database.
    _unrecorded_attributes = frozenset({"events", "status_history"})
    _attr_icon = "mdi:package-variant-closed"

    def __init__(self, coordinator: ParcelCoordinator, number: str) -> None:
        super().__init__(coordinator)
        self._number = number
        self._attr_unique_id = _unique_id(number)
        self.entity_id = f"sensor.parcel_{number.lower()}"

    @property
    def _parcel(self) -> dict | None:
        return self.coordinator.parcels.get(self._number)

    @property
    def available(self) -> bool:
        return self._parcel is not None

    @property
    def name(self) -> str:
        return (self._parcel or {}).get("name", self._number)

    @property
    def native_value(self) -> str | None:
        parcel = self._parcel
        return str(parcel["status"]) if parcel else None

    @property
    def extra_state_attributes(self) -> dict:
        parcel = self._parcel
        if not parcel:
            return {}
        return {"parcel_tracker": True, **_details(parcel, self.coordinator.stuck_days)}


class InTransitSensor(CoordinatorEntity[ParcelCoordinator], SensorEntity):
    _attr_name = "Посылки в пути"
    _attr_unique_id = f"{DOMAIN}_in_transit_count"
    _attr_icon = "mdi:truck-delivery"
    _unrecorded_attributes = frozenset({"archive", "telegram"})

    def __init__(self, coordinator: ParcelCoordinator) -> None:
        super().__init__(coordinator)
        self.entity_id = "sensor.parcels_in_transit"

    @property
    def extra_state_attributes(self) -> dict:
        """The card reads the archive from here: archived parcels have no sensor."""
        archived = sorted(
            (p for p in self.coordinator.parcels.values() if p["archived"]),
            key=lambda p: p["delivered_at"] or "",
            reverse=True,
        )
        telegram = self.coordinator.telegram
        return {
            "parcel_tracker_summary": True,
            "telegram": telegram and {
                "bot": telegram["bot"], "chats": telegram["access"].listing(),
                **telegram["settings"](),
            },
            "archive": [
                {
                    **_details(p, self.coordinator.stuck_days, limit=50),
                    "delivered_at": p["delivered_at"],
                }
                for p in archived[:30]
            ],
        }

    @property
    def native_value(self) -> int:
        return sum(
            1 for p in self.coordinator.parcels.values()
            if not p["archived"] and p["status"] != Status.DELIVERED
        )
