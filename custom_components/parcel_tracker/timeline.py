"""Merge events from several sources and derive the parcel status."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from .const import Status
from .models import Event


def merge(old: Iterable[Event], new: Iterable[Event]) -> list[Event]:
    """Union of both lists, oldest first. Stored events are never dropped."""
    unique: dict[tuple, Event] = {}
    for event in (*old, *new):
        minute = int(event.time.timestamp() // 60)
        unique[(minute, event.source, event.text.strip().lower())] = event
    return sorted(unique.values(), key=lambda e: e.time)


def current_status(
    events: list[Event], added: datetime, now: datetime, stuck_days: int
) -> tuple[Status, bool]:
    """Return (status, stuck). `events` must be sorted oldest first."""
    if any(e.status is Status.DELIVERED for e in events):
        return Status.DELIVERED, False
    status = next((e.status for e in reversed(events) if e.status), None)
    if status is None:
        status = Status.IN_TRANSIT if events else Status.PENDING
    last_movement = events[-1].time if events else added
    if (now - last_movement).days >= stuck_days:
        return Status.PROBLEM, True
    return status, False
