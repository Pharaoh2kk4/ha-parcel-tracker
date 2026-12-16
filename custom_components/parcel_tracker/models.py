"""Common event shape every adapter returns."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from .const import Status

TASHKENT = timezone(timedelta(hours=5))


@dataclass(slots=True)
class Event:
    time: datetime
    text: str
    source: str
    location: str = ""
    code: str = ""
    status: Status | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "time": self.time.isoformat(),
            "text": self.text,
            "source": self.source,
            "location": self.location,
            "code": self.code,
            "status": self.status.value if self.status else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Event:
        status = data.get("status")
        return cls(
            time=datetime.fromisoformat(data["time"]),
            text=data.get("text", ""),
            source=data.get("source", ""),
            location=data.get("location", ""),
            code=data.get("code", ""),
            status=Status(status) if status else None,
        )


def parse_time(value: Any, default_tz: timezone = TASHKENT) -> datetime | None:
    """Accept epoch milliseconds or an ISO-like string."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        parsed = datetime.fromisoformat(str(value).strip())
    except (ValueError, OverflowError, OSError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=default_tz)
