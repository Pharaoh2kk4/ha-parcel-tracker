"""Parcel storage, polling schedule, status changes and adapter health."""

from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime, timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .adapters import ADAPTERS
from .const import (
    CONF_ARCHIVE_DAYS,
    CONF_STUCK_DAYS,
    DEFAULT_ARCHIVE_DAYS,
    DEFAULT_STUCK_DAYS,
    DOMAIN,
    EVENT_STATUS_CHANGED,
    HEALTH_ERROR_HOURS,
    INTERVAL_DELIVERY,
    INTERVAL_NORMAL,
    MIN_REFRESH_MINUTES,
    STATUS_RU,
    TICK_MINUTES,
    Status,
)
from .detector import clean_number, detect, targets
from .manual import parse_pasted
from .models import Event
from .timeline import current_status, merge, record_handoff
from .translate import russian

_LOGGER = logging.getLogger(__name__)


class ParcelCoordinator(DataUpdateCoordinator[dict[str, dict]]):
    """data = {number: parcel dict}, saved to .storage/parcel_tracker."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=TICK_MINUTES),
        )
        self.stuck_days = entry.options.get(CONF_STUCK_DAYS, DEFAULT_STUCK_DAYS)
        self.archive_days = entry.options.get(CONF_ARCHIVE_DAYS, DEFAULT_ARCHIVE_DAYS)
        session = async_get_clientsession(hass)
        self.adapters = {cls.id: cls(session) for cls in ADAPTERS}
        self.health = {
            key: {"last_success": None, "failing_since": None, "last_error": None}
            for key in self.adapters
        }
        self.parcels: dict[str, dict] = {}
        self.telegram: dict | None = None  # set when a bot is connected
        self._store: Store = Store(hass, 1, DOMAIN)
        self._lock = asyncio.Lock()
        self._weekly_at: datetime | None = None

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.parcels = data.get("parcels", {})
        saved = data.get("weekly")
        self._weekly_at = datetime.fromisoformat(saved) if saved else dt_util.utcnow()

    async def _save(self) -> None:
        await self._store.async_save({
            "parcels": self.parcels,
            "weekly": self._weekly_at.isoformat() if self._weekly_at else None,
        })

    def _get(self, number: str) -> dict:
        parcel = self.parcels.get(clean_number(number))
        if parcel is None:
            raise ServiceValidationError(f"Посылка {number} не найдена")
        return parcel

    async def async_add(
        self, number: str, name: str | None, phone: str | None, alt_number: str | None,
        source: str | None = None,
    ) -> None:
        """Add a parcel, or update the fields of an existing one."""
        number = clean_number(number)
        if not number.isalnum() or not 8 <= len(number) <= 30:
            raise ServiceValidationError("Трек-номер: 8–30 латинских букв и цифр")
        detection = detect(number)
        parcel = self.parcels.get(number) or {
            "number": number,
            "name": number,
            "added": dt_util.utcnow().isoformat(),
            "events": [],
            "status": Status.PENDING,
            "stuck": False,
            "delivered_at": None,
        }
        parcel.update(carrier=detection.carrier, hint=detection.hint, archived=False)
        if name:
            parcel["name"] = name
        if phone:
            parcel["phone"] = phone
        if source:
            # "auto" goes back to detection by the shape of the number
            parcel["source"] = None if source == "auto" else source
        if alt_number:
            parcel["alt_number"] = clean_number(alt_number)
        parcel["next_check"] = None
        self.parcels[number] = parcel
        await self._save()
        self.async_set_updated_data(self.parcels)

    async def async_remove(self, number: str) -> None:
        del self.parcels[self._get(number)["number"]]
        await self._save()
        self.async_set_updated_data(self.parcels)

    async def async_set_status(self, number: str, status: str, text: str | None) -> None:
        """Manual event, for sources that cannot be polled."""
        parcel = self._get(number)
        status = Status(status)
        event = Event(dt_util.utcnow(), text or STATUS_RU[status], "manual", status=status)
        self._apply(parcel, [event])
        await self._save()
        self.async_set_updated_data(self.parcels)

    async def async_import(self, number: str, text: str) -> None:
        """History the user copied from a page only a person can open."""
        parcel = self._get(number)
        if not (events := parse_pasted(text)):
            raise ServiceValidationError(
                "Не нашёл дат в тексте. Скопируйте строки событий вместе с датами."
            )
        self._apply(parcel, events)
        parcel["checked_at"] = dt_util.utcnow().isoformat()
        await self._save()
        self.async_set_updated_data(self.parcels)

    async def async_force_refresh(self, number: str | None = None) -> None:
        wanted = [self._get(number)] if number else list(self.parcels.values())
        now = dt_util.utcnow()
        pause = timedelta(minutes=MIN_REFRESH_MINUTES)
        ready = [
            p for p in wanted
            if not p.get("polled_at") or now - datetime.fromisoformat(p["polled_at"]) >= pause
        ]
        if wanted and not ready:
            wait = MIN_REFRESH_MINUTES - int(
                (now - datetime.fromisoformat(wanted[0]["polled_at"])).total_seconds() // 60
            )
            raise ServiceValidationError(
                f"Только что проверяли: перевозчика не стоит беспокоить чаще раза в "
                f"{MIN_REFRESH_MINUTES} минут. Подождите около {max(wait, 1)} мин."
            )
        for parcel in ready:
            parcel["next_check"] = None
        await self.async_refresh()

    async def _async_update_data(self) -> dict[str, dict]:
        async with self._lock:
            now = dt_util.utcnow()
            due = [
                p for p in self.parcels.values()
                if not p["archived"]
                and p["status"] != Status.DELIVERED
                and (not p["next_check"]
                     or datetime.fromisoformat(p["next_check"]) <= now)
            ]
            found: dict[str, list[Event]] = {p["number"]: [] for p in due}
            answered: set[str] = set()  # parcels at least one source replied for
            down: dict[str, set[str]] = {p["number"]: set() for p in due}
            for key, adapter in self.adapters.items():
                wanted: dict[str, str | None] = {}
                owners: dict[str, str] = {}
                for parcel in due:
                    for code, adapters in targets(parcel):
                        if key in adapters:
                            wanted[code] = parcel.get("phone")
                            owners[code] = parcel["number"]
                if not wanted:
                    continue
                try:
                    results, error = await adapter.fetch_many(wanted)
                except Exception as err:  # one broken adapter must not stop others
                    _LOGGER.exception("Адаптер %s упал", key)
                    results, error = {}, repr(err)
                # Set before the next adapter runs, so the new number is
                # checked in this same cycle.
                for parcel in due:
                    if new := adapter.handoffs.pop(parcel["number"], None):
                        record_handoff(parcel, new, now)
                for code, owner in owners.items():
                    if error and code not in results:
                        down[owner].add(key)
                for code, events in results.items():
                    if code in owners:
                        found[owners[code]].extend(events)
                        answered.add(owners[code])
                self._update_health(key, error, now)

            for parcel in due:
                if self.parcels.get(parcel["number"]) is not parcel:
                    continue  # removed while we were polling
                parcel["unavailable"] = sorted(down[parcel["number"]])
                parcel["polled_at"] = now.isoformat()
                self._apply(parcel, found[parcel["number"]])
                if parcel["number"] in answered:
                    parcel["checked_at"] = now.isoformat()
                base, jitter = (
                    INTERVAL_DELIVERY
                    if parcel["status"] == Status.DELIVERY
                    else INTERVAL_NORMAL
                )
                minutes = base + random.uniform(-jitter, jitter)
                parcel["next_check"] = (now + timedelta(minutes=minutes)).isoformat()

            self._housekeeping(now)
            if self._weekly_at and now - self._weekly_at >= timedelta(days=7):
                await self._weekly_check()
                self._weekly_at = now
            await self._save()
            return self.parcels

    async def _weekly_check(self) -> None:
        """A changed site may answer "nothing" without any error.

        So once a week each source is asked about numbers it knew before. This
        runs here, the numbers go nowhere but to that source.
        """
        for key, adapter in self.adapters.items():
            known: dict[str, str | None] = {}
            for parcel in self.parcels.values():
                if any(e["source"] == key for e in parcel["events"]):
                    for code, adapters in targets(parcel):
                        if key in adapters:
                            known[code] = parcel.get("phone")
            if not known:
                continue
            try:
                results, error = await adapter.fetch_many(dict(list(known.items())[-3:]))
            except Exception:
                _LOGGER.exception("Проверка источника %s не выполнена", key)
                continue
            issue = f"silent_{key}"
            if error or any(results.values()):  # errors have their own notice
                ir.async_delete_issue(self.hass, DOMAIN, issue)
                persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_{issue}")
                continue
            persistent_notification.async_create(
                self.hass,
                f"Источник «{adapter.name}» не отдаёт данные по номерам, которые знал "
                "раньше. Возможно, сайт изменился. Проверьте обновление интеграции.",
                title="Посылки: источник молчит",
                notification_id=f"{DOMAIN}_{issue}",
            )
            ir.async_create_issue(
                self.hass, DOMAIN, issue, is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="adapter_silent",
                translation_placeholders={"name": adapter.name},
            )

    def _apply(self, parcel: dict, new: list[Event]) -> None:
        events = merge((Event.from_dict(e) for e in parcel["events"]), new)
        now = dt_util.utcnow()
        status, stuck = current_status(
            events, datetime.fromisoformat(parcel["added"]), now, self.stuck_days
        )
        parcel["events"] = [e.as_dict() for e in events]
        old = parcel["status"]
        parcel["status"], parcel["stuck"] = status.value, stuck
        if status is Status.DELIVERED and not parcel["delivered_at"]:
            parcel["delivered_at"] = now.isoformat()
        if old == status:
            return
        last = events[-1] if events else None
        self.hass.bus.async_fire(
            EVENT_STATUS_CHANGED,
            {
                "number": parcel["number"],
                "name": parcel["name"],
                "old_status": str(old),
                "new_status": status.value,
                "status_name": STATUS_RU[status],
                "text": russian(last.code, last.text, last.status) if last else "",
                "location": last.location if last else "",
                "stuck": stuck,
            },
        )

    def _housekeeping(self, now: datetime) -> None:
        for parcel in self.parcels.values():
            if parcel["archived"]:
                continue
            if parcel["status"] != Status.DELIVERED:
                self._apply(parcel, [])  # "stuck" depends on time, not on polls
            elif parcel["delivered_at"] and now - datetime.fromisoformat(
                parcel["delivered_at"]
            ) >= timedelta(days=self.archive_days):
                parcel["archived"] = True

    def _update_health(self, key: str, error: str | None, now: datetime) -> None:
        health = self.health[key]
        issue = f"adapter_{key}"
        if error is None:
            health.update(last_success=now, failing_since=None, last_error=None)
            ir.async_delete_issue(self.hass, DOMAIN, issue)
            persistent_notification.async_dismiss(self.hass, f"{DOMAIN}_down_{key}")
            return
        _LOGGER.warning("Источник %s: %s", key, error)
        health["last_error"] = error
        health["failing_since"] = health["failing_since"] or now
        if self.is_failing(key):
            persistent_notification.async_create(
                self.hass,
                f"Источник «{self.adapters[key].name}» больше суток отвечает ошибкой: "
                f"{error}. Проверьте обновление интеграции в Marketplace. Посылки "
                "можно проверить вручную по ссылке на карточке.",
                title="Посылки: источник не отвечает",
                notification_id=f"{DOMAIN}_down_{key}",
            )
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="adapter_failing",
                translation_placeholders={"name": self.adapters[key].name, "error": error},
            )

    def is_failing(self, key: str) -> bool:
        since = self.health[key]["failing_since"]
        return bool(since) and dt_util.utcnow() - since >= timedelta(
            hours=HEALTH_ERROR_HOURS
        )
