"""Guess the carrier from the shape of the tracking number."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Detection:
    carrier: str
    adapters: tuple[str, ...]
    hint: str = ""


DOMESTIC_HINT = (
    "Похоже на внутренний китайский номер. Если посылка не находится, "
    "запросите у продавца международный трек-номер."
)

# Order matters: the first match wins.
_RULES: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    (r"LP\d{12,18}", "cainiao", ("cainiao",), ""),
    (r"CNG?\d{10,18}", "cainiao", ("cainiao",), ""),
    (r"[A-Z]{2}\d{9}UZ", "uzpost", ("uzpost",), ""),
    (r"[A-Z]{2}\d{9}CN", "china_post", ("cainiao", "uzpost"), ""),
    (r"[A-Z]{2}\d{9}[A-Z]{2}", "international_post", ("cainiao", "uzpost"), ""),
    (r"SF\d{10,15}", "sf_express", ("cainiao",), DOMESTIC_HINT),
    (r"YT\d{16}", "yunexpress", ("cainiao",), ""),
    (r"\d{10,20}", "china_domestic", ("cainiao",), DOMESTIC_HINT),
)


def clean_number(number: str) -> str:
    return re.sub(r"[\s\-]", "", number or "").upper()


def detect(number: str) -> Detection:
    number = clean_number(number)
    for pattern, carrier, adapters, hint in _RULES:
        if re.fullmatch(pattern, number):
            return Detection(carrier, adapters, hint)
    return Detection("unknown", ("cainiao", "uzpost"))


def targets(
    parcel: dict, unanswered: frozenset[str] | set[str] = frozenset()
) -> list[tuple[str, tuple[str, ...]]]:
    """(number, adapters) pairs to check for one parcel.

    A number issued at hand-over is also looked up at Uzbekistan Post, whatever
    it looks like, because that is where the last leg usually goes. So is any
    number in `unanswered`: its first source gave no reply this time.
    """
    numbers = [parcel["number"]]
    if other := parcel.get("alt_number"):
        numbers.append(other)
    pairs = []
    for number in numbers:
        adapters = detect(number).adapters
        if "uzpost" not in adapters and (number != parcel["number"] or number in unanswered):
            adapters = (*adapters, "uzpost")
        pairs.append((number, adapters))
    return pairs
