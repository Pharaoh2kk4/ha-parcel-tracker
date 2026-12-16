"""Cainiao (AliExpress, Taobao): the endpoint used by its own tracking page."""

from __future__ import annotations

import asyncio
import random
from typing import Any

from ..models import Event, parse_time
from ..normalizer import normalize
from .base import Adapter, AdapterError

URL = "https://global.cainiao.com/global/detail.json"
BATCH = 10


def parse(entry: dict[str, Any]) -> list[Event]:
    """Only events are trusted: for unknown numbers other fields are filler.

    latestTrace may be newer than detailList; duplicates are removed on merge.
    """
    events = []
    for item in [*(entry.get("detailList") or []), entry.get("latestTrace")]:
        if not isinstance(item, dict):
            continue
        time = parse_time(item.get("time") or item.get("timeStr"))
        text = item.get("standerdDesc") or item.get("desc") or ""  # sic
        code = item.get("actionCode") or ""
        if time is None or not (text or code):
            continue
        events.append(
            Event(
                time=time,
                text=text or code,
                source="cainiao",
                code=code,
                status=normalize(code, text),
            )
        )
    return events


class CainiaoAdapter(Adapter):
    id = "cainiao"
    name = "Cainiao"

    async def fetch_many(self, numbers):
        """One request answers for several numbers at once."""
        results: dict[str, list[Event]] = {}
        codes = list(numbers)
        for start in range(0, len(codes), BATCH):
            if start:
                await asyncio.sleep(random.uniform(2, 6))
            batch = codes[start : start + BATCH]
            try:
                results.update(await self._fetch_batch(batch))
            except AdapterError as err:
                return results, str(err)
        return results, None

    async def _fetch_batch(self, batch: list[str]) -> dict[str, list[Event]]:
        status, payload = await self.get_json(
            URL, {"mailNos": ",".join(batch), "lang": "en-US"}
        )
        if payload is None:
            raise AdapterError(f"HTTP {status}: вместо данных страница (вероятно, капча)")
        if (
            status != 200
            or not isinstance(payload, dict)
            or not payload.get("success")
            or not isinstance(payload.get("module"), list)
        ):
            raise AdapterError(f"HTTP {status}: неожиданный ответ Cainiao")
        return {
            entry["mailNo"]: parse(entry)
            for entry in payload["module"]
            if isinstance(entry, dict) and entry.get("mailNo")
        }
