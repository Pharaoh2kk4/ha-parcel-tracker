"""Base class for carrier adapters. One carrier = one file."""

from __future__ import annotations

import asyncio
import random
from typing import Any

import aiohttp

from ..models import Event

TIMEOUT = aiohttp.ClientTimeout(total=30)


class AdapterError(Exception):
    """The source is unavailable or answered in an unexpected format."""


class Adapter:
    id: str
    name: str
    page_url: str  # the carrier's own page for one number, "{}" = number
    side: str = ""  # where it knows the parcel: CN, UZ or CN→UZ (cargo, both)

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self._session = session
        # {asked number: {"number": new one, "carrier": name}}
        self.handoffs: dict[str, dict[str, str]] = {}

    async def get_json(
        self, url: str, params: dict | None = None, headers: dict | None = None
    ) -> tuple[int, Any]:
        return await self._json("GET", url, params=params, headers=headers)

    async def post_json(self, url: str, body: dict) -> tuple[int, Any]:
        return await self._json("POST", url, json=body)

    async def _json(self, method: str, url: str, **kwargs) -> tuple[int, Any]:
        try:
            async with self._session.request(
                method, url, timeout=TIMEOUT, **kwargs
            ) as resp:
                status = resp.status
                try:
                    payload = await resp.json(content_type=None)
                except ValueError:
                    payload = None
        except (aiohttp.ClientError, TimeoutError) as err:
            raise AdapterError(f"{type(err).__name__}: {err}") from err
        return status, payload

    async def fetch(self, number: str, phone: str | None = None) -> list[Event]:
        """Events for one number. An unknown number gives an empty list."""
        raise NotImplementedError

    async def fetch_many(
        self, numbers: dict[str, str | None]
    ) -> tuple[dict[str, list[Event]], str | None]:
        """Fetch {number: phone}. Returns results and the last error, if any."""
        results: dict[str, list[Event]] = {}
        error = None
        for index, (number, phone) in enumerate(numbers.items()):
            if index:
                await asyncio.sleep(random.uniform(2, 6))  # be polite
            try:
                results[number] = await self.fetch(number, phone)
            except AdapterError as err:
                error = str(err)
        return results, error
