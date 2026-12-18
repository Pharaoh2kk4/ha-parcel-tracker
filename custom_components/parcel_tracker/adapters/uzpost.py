"""Uzbekistan Post: the endpoint used by the uz.post tracking page.

The path contains "test", so it may change without notice. The response shapes
below were read from the site's own JavaScript and still have to be confirmed
with real tracking numbers.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..models import Event, parse_time
from ..normalizer import normalize
from .base import Adapter, AdapterError

URL = "https://tracking.pochta.uz/api/v1/public/test/{}/"
_TEXT_KEYS = ("Name", "status_ru", "status_desc", "LocalName_ru", "name", "title",
              "description")


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    value = _dict(value)
    return next((str(value[k]) for k in _TEXT_KEYS if value.get(k)), "")


def _event(time: Any, status_obj: Any, location: Any) -> Event | None:
    when = parse_time(time)
    # English name is matched first, the Russian one is shown to the user.
    info = _dict(status_obj)
    text = info.get("LocalName_ru") or info.get("status_ru") or _text(status_obj)
    if when is None or not text:
        return None
    return Event(
        time=when,
        text=str(text),
        source="uzpost",
        location=str(location or ""),
        status=normalize("", f"{_text(status_obj)} | {text}"),
    )


def parse(payload: Any) -> list[Event]:
    events: list[Event | None] = []
    if isinstance(payload, list):  # international items (IPS)
        for item in _list(payload):
            infos = _dict(item.get("OperationalMailitems")).get(
                "TMailitemInfoFromScanning"
            )
            for info in _list(infos):
                for raw in _list(_dict(info.get("Events")).get("TMailitemEventScanning")):
                    events.append(
                        _event(
                            raw.get("LocalDateTime"),
                            raw.get("IPSEventType"),
                            _dict(raw.get("EventOffice")).get("Name"),
                        )
                    )
    elif isinstance(payload, dict):
        warehouse = [
            *_list(payload.get("data")),
            *_list(_dict(_dict(payload.get("shipox")).get("data")).get("list")),
        ]
        for raw in warehouse:
            events.append(
                _event(
                    raw.get("date"),
                    raw.get("IPSEventType") or raw,
                    _dict(raw.get("warehouse")).get("name"),
                )
            )
        checkpoints = _dict(_dict(payload.get("gdeposilka")).get("data"))
        for raw in _list(checkpoints.get("checkpoints")):
            events.append(
                _event(raw.get("time"), raw, raw.get("location_translated"))
            )
    else:
        raise AdapterError("неожиданный формат ответа UzPost")
    return [e for e in events if e]


class UzPostAdapter(Adapter):
    id = "uzpost"
    name = "Почта Узбекистана"
    side = "UZ"
    page_url = "https://uz.post/ru/tracking/{}"

    async def fetch(self, number: str, phone: str | None = None) -> list[Event]:
        status, payload = await self.get_json(URL.format(quote(number, safe="")))
        if status == 404 or (
            isinstance(payload, dict) and payload.get("code") == "order_not_found"
        ):
            return []
        if status != 200:
            raise AdapterError(f"HTTP {status}")
        return parse(payload)
