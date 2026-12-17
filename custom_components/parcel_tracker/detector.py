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
    (r"MYEDS[A-Z0-9]{3,20}", "myeds", ("myeds",), ""),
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


# Carriers the user can pick by hand. A cargo company is asked only when picked:
# a number is never sent to a company that may have nothing to do with it.
CHOICES = ("cainiao", "uzpost", "mkexpress", "myeds")
CARGO = ("mkexpress", "myeds")


def _adapters(number: str, choice: str | None) -> tuple[str, ...]:
    found = detect(number).adapters
    if choice in CARGO:
        # The shop's number is followed in China too, up to the cargo warehouse.
        return (choice,) if choice in found else (*found, choice)
    return (choice,) if choice else found


def targets(parcel: dict) -> list[tuple[str, tuple[str, ...]]]:
    """(number, adapters) pairs to check for one parcel.

    A number issued at hand-over is also looked up at Uzbekistan Post, whatever
    it looks like, because that is where the last leg usually goes.
    """
    pairs = [(parcel["number"], _adapters(parcel["number"], parcel.get("source")))]
    if other := parcel.get("alt_number"):
        adapters = detect(other).adapters
        pairs.append((other, adapters if "uzpost" in adapters else (*adapters, "uzpost")))
    return pairs


_EMS = "https://items.ems.post/api/publicTracking/track?language=EN&itemId={}"


def manual_pages(number: str, phone: str | None = None) -> list[dict[str, str]]:
    """Official pages a person can open, but a program is not let into."""
    pages: list[dict[str, str]] = []
    if re.fullmatch(r"SF\d{10,15}", number):
        digits = re.sub(r"\D", "", phone or "")[-4:]
        pages.append({
            "name": "SF Express",
            "url": f"https://www.sf-express.com/chn/en/waybill/waybill-detail/{number}",
            "note": f"спросит последние 4 цифры телефона: {digits}" if digits
                    else "спросит последние 4 цифры телефона",
        })
    if re.fullmatch(r"YT\d{16}", number):
        pages.append({"name": "YunExpress",
                      "url": f"https://www.yuntrack.com/parcelTracking?id={number}"})
    if re.fullmatch(r"E[A-Z]\d{9}[A-Z]{2}", number):
        pages.append({"name": "EMS", "url": _EMS.format(number)})
    if re.fullmatch(r"[A-Z]{2}\d{9}CN", number):
        pages.append({"name": "China Post", "url": "https://www.ems.com.cn/qps/yjcx/"})
    return pages
