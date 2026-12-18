"""Mandarin Cargo: the request its own site makes on mandarincargo.uz.

Six stages, some without a date: the first time a stage is seen is kept.
Not yet confirmed with a real parcel: the fields were read from the site's code.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import quote

from ..const import Status
from ..models import TASHKENT, Event, parse_time
from .base import Adapter, AdapterError

URL = "https://bot.webmandarin.uz/api/v1/public/track/{}"

# The site's six stages, in its order
STAGES = (
    ("На складе в Китае", Status.ACCEPTED),
    ("В пути", Status.IN_TRANSIT),
    ("В очереди на таможню", Status.CUSTOMS),
    ("На сортировке", Status.IN_TRANSIT),
    ("Готово к выдаче", Status.DELIVERY),
    ("Получено", Status.DELIVERED),
)


def parse(payload: Any) -> list[Event]:
    if not isinstance(payload, dict) or not isinstance(payload.get("steps"), list):
        raise AdapterError("неожиданный формат ответа Mandarin Cargo")
    if not payload.get("found"):
        return []
    events = []
    for step in payload["steps"]:
        if not isinstance(step, dict) or step.get("status") not in ("available", "pending"):
            continue
        index = step.get("step")
        if not isinstance(index, int) or not 1 <= index <= len(STAGES):
            continue
        text, status = STAGES[index - 1]
        time = parse_time(step.get("updated_at")) or datetime.now(TASHKENT)
        events.append(Event(time=time, text=text, source="mandarin", status=status))
    return events


class MandarinAdapter(Adapter):
    id = "mandarin"
    name = "Mandarin Cargo"
    side = "CN→UZ"
    page_url = "https://www.mandarincargo.uz/uz/#track"  # the site takes no number in the link

    async def fetch(self, number: str, phone: str | None = None) -> list[Event]:
        status, payload = await self.get_json(
            URL.format(quote(number, safe="")), headers={"Accept": "application/json"}
        )
        if status == 400:
            return []  # too short for them
        if status == 429:
            raise AdapterError("Mandarin Cargo просит подождать")
        if status != 200:
            raise AdapterError(f"HTTP {status}")
        return parse(payload)
