"""MyEDS cargo: the request its own site makes on myeds.uz.

Road and air shipments are asked for separately. Not yet confirmed with a real
parcel: the fields were read from the site's code.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from ..const import Status
from ..models import TASHKENT, Event, parse_time
from .base import Adapter, AdapterError

URL = "https://myeds.uz/tracking?track_num={}&type={}"


def _date(value: Any) -> datetime | None:
    """The site writes dates as 31.12.2026."""
    try:
        return datetime.strptime(str(value).strip(), "%d.%m.%Y").replace(tzinfo=TASHKENT)
    except ValueError:
        return parse_time(value)


def parse(payload: Any) -> list[Event]:
    if not isinstance(payload, dict) or not payload.get("success"):
        raise AdapterError("неожиданный формат ответа MyEDS")
    events: list[Event] = []

    def add(time: datetime | None, text: str, status: Status) -> None:
        if time:
            events.append(Event(time=time, text=text, source="myeds", status=status))

    received = _date(payload.get("date"))
    add(received, "Принят на складе в Китае", Status.ACCEPTED)
    if flight := str(payload.get("flight") or "").strip():
        # The flight has no date of its own: keep it just after the receipt.
        add(received and received + timedelta(minutes=1),
            f"Принят на рейс {flight}", Status.IN_TRANSIT)
    if payload.get("is_in_tashkent"):
        add(_date(payload.get("tashkent_date")), "Прибыл в Ташкент", Status.DELIVERY)
    if payload.get("is_delivered"):
        add(_date(payload.get("delivered_date")), "Выдан получателю", Status.DELIVERED)
    return events


class MyEdsAdapter(Adapter):
    id = "myeds"
    name = "MyEDS"
    side = "CN→UZ"
    page_url = "https://myeds.uz/ru?track={}#kuzatish"

    async def fetch(self, number: str, phone: str | None = None) -> list[Event]:
        # Numbers are stored without the dash, the company writes MYEDS-123456.
        code = f"MYEDS-{number[5:]}" if number.startswith("MYEDS") else number
        for kind in ("avia", "avto"):
            status, payload = await self.get_json(
                URL.format(quote(code, safe=""), kind),
                # as the site's page does; without it the server fails
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
            if status == 404:
                continue
            if status != 200:
                raise AdapterError(f"HTTP {status}")
            return parse(payload)
        return []
