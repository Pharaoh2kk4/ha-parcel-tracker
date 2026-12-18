"""Cainiao (AliExpress, Taobao): the endpoint used by its own tracking page."""

from __future__ import annotations

import asyncio
import random
import re
import time as clock
from typing import Any

from ..models import Event, parse_time
from ..normalizer import normalize
from .base import Adapter, AdapterError

URL = "https://global.cainiao.com/global/detail.json"
BATCH = 10
# After a captcha we stop asking for a while instead of trying to get around it.
CAPTCHA_PAUSE = 12 * 3600
CAPTCHA_ERROR = "Cainiao показал капчу, запросы приостановлены на 12 часов"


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


# "PostNL 3SDFC0123456789": the token with digits is the number, not the name.
_NUMBER = re.compile(r"(?<![A-Z0-9])(?=[A-Z0-9]*[0-9])[A-Z0-9]{8,30}(?![A-Z0-9])")


def handoff(entry: dict[str, Any]) -> dict[str, str] | None:
    """The new number and carrier, if Cainiao reports a hand-over."""
    number = str(entry.get("copyRealMailNo") or "").strip().upper()
    if not _NUMBER.fullmatch(number):
        match = _NUMBER.search(str(entry.get("realMailNo") or ""))
        number = match.group(0) if match else ""
    if not number or number == str(entry.get("mailNo") or "").upper():
        return None
    info = entry.get("destCpInfo")
    carrier = info.get("cpName") if isinstance(info, dict) else None
    return {"number": number, "carrier": str(carrier or "")}


class CainiaoAdapter(Adapter):
    id = "cainiao"
    name = "Cainiao"
    side = "CN"
    page_url = "https://global.cainiao.com/detail.htm?mailNoList={}"
    _paused_until = 0.0

    async def fetch_many(self, numbers):
        """One request answers for several numbers at once."""
        results: dict[str, list[Event]] = {}
        if clock.monotonic() < self._paused_until:
            return results, CAPTCHA_ERROR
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
            self._paused_until = clock.monotonic() + CAPTCHA_PAUSE
            raise AdapterError(CAPTCHA_ERROR)
        if (
            status != 200
            or not isinstance(payload, dict)
            or not payload.get("success")
            or not isinstance(payload.get("module"), list)
        ):
            raise AdapterError(f"HTTP {status}: неожиданный ответ Cainiao")
        for entry in payload["module"]:
            if isinstance(entry, dict) and (new := handoff(entry)):
                self.handoffs[entry.get("mailNo")] = new
        return {
            entry["mailNo"]: parse(entry)
            for entry in payload["module"]
            if isinstance(entry, dict) and entry.get("mailNo")
        }
