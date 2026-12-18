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
# These let only a person in: picking one adds its page to the parcel.
MANUAL = ("sf", "yunexpress", "ems", "chinapost")
CARGO = ("mkexpress", "myeds", "fadcargo", "fargo")
CHOICES = ("cainiao", "uzpost", *CARGO, *MANUAL)


def _adapters(number: str, choice: str | None) -> tuple[str, ...]:
    found = detect(number).adapters
    if choice in MANUAL:
        return found  # the programs still try, in case one of them knows it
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


# key: (name, page of one number, number shape that offers it by itself)
_PAGES = {
    "sf": ("SF Express",
           "https://www.sf-express.com/chn/en/waybill/waybill-detail/{}",
           r"SF\d{10,15}"),
    "yunexpress": ("YunExpress",
                   "https://www.yuntrack.com/parcelTracking?id={}",
                   r"YT\d{16}"),
    "ems": ("EMS",
            "https://items.ems.post/api/publicTracking/track?language=EN&itemId={}",
            r"E[A-Z]\d{9}[A-Z]{2}"),
    "chinapost": ("China Post", "https://www.ems.com.cn/qps/yjcx/",
                  r"[A-Z]{2}\d{9}CN"),
}


def manual_pages(
    number: str, phone: str | None = None, choice: str | None = None
) -> list[dict[str, str]]:
    """Official pages a person can open, but a program is not let into."""
    pages: list[dict[str, str]] = []
    for key, (name, url, shape) in _PAGES.items():
        if key != choice and not re.fullmatch(shape, number):
            continue
        page = {"name": name, "url": url.format(number)}
        if key == "sf":
            digits = re.sub(r"\D", "", phone or "")[-4:]
            page["note"] = "спросит последние 4 цифры телефона" + (
                f": {digits}" if digits else "")
        pages.append(page)
    return pages
