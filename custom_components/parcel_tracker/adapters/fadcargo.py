"""FAD Cargo: the request its own site makes on fadcargo.uz.

The answer may carry the client's other shipments and prices; only the row with
the asked number is read, and only its status and dates.
Not yet confirmed with a real parcel: the fields were read from the site's code.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..const import Status
from ..models import TASHKENT, Event, parse_time
from ..normalizer import normalize
from .base import Adapter, AdapterError

URL = "https://fadcargo.uz/api/track"


def _date(value: Any) -> datetime | None:
    text = str(value or "").strip()
    try:
        return datetime.strptime(text, "%d.%m.%Y").replace(tzinfo=TASHKENT)
    except ValueError:
        return parse_time(text)


def _event(time: datetime, text: str, status: Status | None) -> Event:
    return Event(time=time, text=text, source="fadcargo", status=status)


def parse(payload: Any, number: str) -> list[Event]:
    if not isinstance(payload, dict):
        raise AdapterError("неожиданный формат ответа FAD Cargo")
    # Warehouse answers carry no date: the time we first saw it is kept.
    if payload.get("tashkentWarehouse"):
        return [_event(datetime.now(TASHKENT), "Груз на складе в Ташкенте",
                       Status.DELIVERY)]
    if payload.get("chinaWarehouse"):
        return [_event(datetime.now(TASHKENT), "Груз на складе в Китае",
                       Status.ACCEPTED)]
    events = []
    for row in payload.get("shipments") or [payload.get("shipment")]:
        if not isinstance(row, dict):
            continue
        code = str(row.get("tracking_code") or "").replace(" ", "").upper()
        if code != number:
            continue
        if departed := _date(row.get("departed_date")):
            events.append(_event(departed, "Груз отправлен из Китая", Status.IN_TRANSIT))
        if arrived := _date(row.get("arrived_date")):
            events.append(_event(arrived, "Груз прибыл в Ташкент", Status.DELIVERY))
        text = str(row.get("status") or "").strip()
        updated = str(row.get("updated_at") or "")
        time = parse_time(updated, timezone.utc) or datetime.now(TASHKENT)
        if text:
            events.append(_event(time, text, normalize("", text)))
    return events


class FadCargoAdapter(Adapter):
    id = "fadcargo"
    name = "FAD Cargo"
    side = "CN→UZ"
    page_url = "https://fadcargo.uz/#tracking"  # the site takes no number in the link

    async def fetch(self, number: str, phone: str | None = None) -> list[Event]:
        status, payload = await self.post_json(URL, {"code": number})
        if status == 404:
            return []
        if status != 200:
            raise AdapterError(f"HTTP {status}")
        return parse(payload, number)
