"""MK Express cargo: the request its own site makes on mkexpress.uz.

It returns only the current stage, so the history builds up from our polls.
Not yet confirmed with a real parcel: the fields were read from the site's code.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..const import Status
from ..models import Event, parse_time
from .base import Adapter, AdapterError

URL = "https://api.mkexpress.uz/common/shipments/{}/"

# The site's own stage names, by the "status" field
STAGES = (
    ("На китайском складе", Status.ACCEPTED),
    ("Упаковывается", Status.ACCEPTED),
    ("Груз в пути", Status.IN_TRANSIT),
    ("На таможне", Status.CUSTOMS),
    ("На главном складе", Status.DELIVERY),
    ("Доставляется в филиал", Status.DELIVERY),
    ("На складе филиала", Status.DELIVERY),
    ("Передан курьеру", Status.DELIVERY),
    ("Доставлен", Status.DELIVERED),
)


def parse(payload: Any) -> list[Event]:
    if not isinstance(payload, dict):
        raise AdapterError("неожиданный формат ответа MK Express")
    stage = payload.get("status")
    time = parse_time(payload.get("updated_at") or payload.get("created_at"))
    if time is None or not str(stage).isdigit() or int(stage) >= len(STAGES):
        return []
    text, status = STAGES[int(stage)]
    branch = payload.get("branch")
    return [
        Event(
            time=time,
            text=text,
            source="mkexpress",
            location=str(branch.get("name_ru") or "") if isinstance(branch, dict) else "",
            status=status,
        )
    ]


class MkExpressAdapter(Adapter):
    id = "mkexpress"
    name = "MK Express"
    side = "CN→UZ"
    page_url = "https://mkexpress.uz/?track={}"

    async def fetch(self, number: str, phone: str | None = None) -> list[Event]:
        status, payload = await self.get_json(URL.format(quote(number, safe="")))
        if status == 404:
            return []
        if status != 200:
            raise AdapterError(f"HTTP {status}")
        return parse(payload)
