"""Events copied by the user from a carrier page that a program cannot read."""

from __future__ import annotations

import re
from datetime import datetime

from .models import TASHKENT, Event
from .normalizer import normalize

_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DATES = (
    # 2026-12-01 10:00[:00], also with slashes (SF, YunExpress, China Post)
    re.compile(r"(?P<y>20\d\d)[-/.](?P<m>\d{1,2})[-/.](?P<d>\d{1,2})"
               r"(?:[ T,]+(?P<H>\d{1,2}):(?P<M>\d\d)(?::\d\d)?)?"),
    # 01.12.2026 10:00
    re.compile(r"(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>20\d\d)"
               r"(?:[ ,]+(?P<H>\d{1,2}):(?P<M>\d\d)(?::\d\d)?)?"),
    # Oct 3, 2025, 1:53 PM (EMS)
    re.compile(r"(?P<mon>[A-Z][a-z]{2})[a-z]* (?P<d>\d{1,2}), (?P<y>20\d\d)"
               r"(?:,? +(?P<H>\d{1,2}):(?P<M>\d\d)(?::\d\d)?(?: ?(?P<half>[AP]M))?)?"),
)


def _find_date(line: str) -> tuple[datetime, str] | None:
    """The date of a line and the line without it."""
    for pattern in _DATES:
        if not (match := pattern.search(line)):
            continue
        part = match.groupdict()
        try:
            month = (_MONTHS.index(part["mon"].lower()) + 1 if part.get("mon")
                     else int(part["m"]))
            hour = int(part["H"] or 0)
            if part.get("half"):
                hour = hour % 12 + (12 if part["half"] == "PM" else 0)
            when = datetime(int(part["y"]), month, int(part["d"]), hour,
                            int(part["M"] or 0), tzinfo=TASHKENT)
        except ValueError:
            continue
        return when, f"{line[:match.start()]}\t{line[match.end():]}"
    return None


def parse_pasted(text: str) -> list[Event]:
    """One event per date. Its text is on the same line or on the next one."""
    events: list[Event] = []
    waiting: datetime | None = None
    for line in text.splitlines():
        if found := _find_date(line):
            waiting, line = found
        if waiting is None:
            continue
        cells = [c.strip(" \t|·-—,") for c in re.split(r"\t|\s{3,}|\|", line)]
        cells = [c for c in cells if c]
        if not cells:
            continue  # the date stood alone, the text follows
        events.append(Event(
            time=waiting,
            text=cells[0][:300],
            source="manual",
            location=" ".join(cells[1:])[:100],
            status=normalize("", cells[0]),
        ))
        waiting = None
    return events
