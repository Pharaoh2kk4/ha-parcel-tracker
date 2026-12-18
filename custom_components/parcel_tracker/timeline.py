"""Merge events from several sources and derive the parcel status."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta

from .const import Status
from .models import Event


ONCE = ("fadcargo", "mandarin")


def merge(old: Iterable[Event], new: Iterable[Event]) -> list[Event]:
    """Union of both lists, oldest first. Stored events are never dropped."""
    unique: dict[tuple, Event] = {}
    for event in (*old, *new):
        minute = int(event.time.timestamp() // 60)
        if event.source in ONCE:  # no reliable time: the first sighting stays
            unique.setdefault((None, event.source, event.text.strip().lower()), event)
        else:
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


def status_history(events: list[Event], stuck: bool, stuck_days: int) -> list[dict]:
    """When the status changed and to what, oldest first.

    Times are the carrier's own event times, not the time of our poll.
    `events` must be sorted oldest first.
    """
    changes: list[dict] = []
    for event in events:
        if event.status is None:
            continue
        if not changes or changes[-1]["status"] != event.status.value:
            changes.append({
                "time": event.time.isoformat(),
                "status": event.status.value,
                "location": event.location,
                "source": event.source,
            })
        if event.status is Status.DELIVERED:
            break  # later scans do not take "delivered" back
    if stuck and events:
        changes.append({
            "time": (events[-1].time + timedelta(days=stuck_days)).isoformat(),
            "status": Status.PROBLEM.value,
            "location": "",
            "source": "",
        })
    return changes


def record_handoff(parcel: dict, new: dict[str, str], now: datetime) -> None:
    """Switch to the new number, keeping every earlier one in the history."""
    current = parcel.get("alt_number") or parcel["number"]
    if new["number"] in (current, parcel["number"]):
        return
    parcel.setdefault("numbers", []).append(
        {**new, "previous": current, "at": now.isoformat()}
    )
    parcel["alt_number"] = new["number"]
    parcel["handoff"] = new
