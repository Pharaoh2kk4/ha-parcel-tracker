"""TEMPLATE for a new cargo company or carrier. Not loaded by the integration.

A new source takes four steps, about an hour with the site's own network log:

1. Copy this file to `adapters/<name>.py` and fill in the four places marked TODO.
2. `adapters/__init__.py`: import the class and add it to ADAPTERS.
3. `detector.py`: if the company is asked only when the user picks it (cargo),
   add its id to CARGO. If its numbers have a recognisable shape, add a rule.
4. `frontend/parcel-card.js` (SOURCES) and `services.yaml` (carrier options):
   add the id and the name. Then a test in `tests/test_logic.py` on a saved
   answer, and `tools/check.py NUMBER` to try a real number.

Rules: take data only from the carrier's own public page; never log in, never
use a key, never get around a captcha (see README). If the page asks for one,
raise AdapterError and let the card offer the manual way.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..const import Status
from ..models import Event, parse_time
from ..normalizer import normalize
from .base import Adapter, AdapterError

URL = "https://example.com/api/track/{}"  # TODO: the request the site's own page makes


def parse(payload: Any) -> list[Event]:
    """TODO: the answer of the site -> events. Unknown fields are ignored."""
    if not isinstance(payload, dict):
        raise AdapterError("неожиданный формат ответа")  # a changed site is reported
    events = []
    for row in payload.get("events") or []:
        time = parse_time(row.get("time"))  # epoch ms or ISO; local time = Tashkent
        text = str(row.get("text") or "")
        if time is None or not text:
            continue
        events.append(
            Event(
                time=time,
                text=text,
                source="template",  # TODO: the id below
                location=str(row.get("place") or ""),
                status=normalize("", text),  # or a fixed Status.* when the site has stages
            )
        )
    return events


class TemplateAdapter(Adapter):
    id = "template"  # TODO: short latin id, also used in SOURCES and the card
    name = "Название компании"  # TODO: shown to the user
    page_url = "https://example.com/track?code={}"  # TODO: the company's page, {} = number

    async def fetch(self, number: str, phone: str | None = None) -> list[Event]:
        status, payload = await self.get_json(URL.format(quote(number, safe="")))
        if status == 404:
            return []  # the number is not known there: not an error
        if status != 200:
            raise AdapterError(f"HTTP {status}")
        return parse(payload)


_ = Status  # keep the import for fixed stages
