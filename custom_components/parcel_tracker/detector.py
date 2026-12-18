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
    # Second source behind the first: the number may already be past the border
    (r"LP\d{12,18}", "cainiao", ("cainiao", "uzpost"), ""),
    (r"CNG?\d{10,18}", "cainiao", ("cainiao", "uzpost"), ""),
    (r"JD[A-Z]\d{10,15}", "jd", ("cainiao", "uzpost"), ""),
    (r"4PX\d{10,20}", "fourpx", ("cainiao", "uzpost"), ""),
    (r"1Z[0-9A-Z]{16}", "ups", ("cainiao", "uzpost"), ""),
    (r"[A-Z]{2}\d{9}UZ", "uzpost", ("uzpost",), ""),
    (r"[A-Z]{2}\d{9}CN", "china_post", ("cainiao", "uzpost"), ""),
    (r"E[A-Z]\d{9}[A-Z]{2}", "ems", ("cainiao", "uzpost"), ""),
    (r"[A-Z]{2}\d{9}[A-Z]{2}", "international_post", ("cainiao", "uzpost"), ""),
    (r"SF\d{10,15}", "sf_express", ("cainiao", "uzpost"), DOMESTIC_HINT),
    (r"YT\d{16}", "yunexpress", ("cainiao", "uzpost"), ""),
    (r"\d{10,20}", "china_domestic", ("cainiao", "uzpost"), DOMESTIC_HINT),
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
MANUAL = ("sf", "yunexpress", "ems", "chinapost", "jd", "yanwen", "fourpx", "dhl", "fedex",
          "ups", "aramex", "emu", "bts", "ipost")
CARGO = ("mkexpress", "myeds", "fadcargo", "mandarin", "fargo")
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


_NEVER = r"(?!)"  # no number shape: the page is offered only when picked

# key: (side, name, page of one number, number shape that offers it by itself)
_PAGES = {
    "sf": ("CN", "SF Express",
           "https://www.sf-express.com/chn/en/waybill/waybill-detail/{}",
           r"SF\d{10,15}"),
    "yunexpress": ("CN", "YunExpress",
                   "https://www.yuntrack.com/parcelTracking?id={}",
                   r"YT\d{16}"),
    "ems": ("CN", "EMS",
            "https://items.ems.post/api/publicTracking/track?language=EN&itemId={}",
            r"E[A-Z]\d{9}[A-Z]{2}"),
    "chinapost": ("CN", "China Post", "https://www.ems.com.cn/qps/yjcx/",
                  r"[A-Z]{2}\d{9}CN"),
    "jd": ("CN", "JD Logistics",
           "https://www.jdl.com/orderSearch/?waybillCodes={}",
           r"JD[A-Z]\d{10,15}"),
    # Offered by their number shape only where it is unambiguous, else on choice.
    "yanwen": ("CN", "Yanwen", "https://track.yw56.com.cn/en/querydel?nums={}", _NEVER),
    "fourpx": ("CN", "4PX", "https://track.4px.com/#/result/0/{}", r"4PX\d{10,20}"),
    "dhl": ("мир", "DHL", "https://www.dhl.com/global-en/home/tracking.html?tracking-id={}",
            _NEVER),
    "fedex": ("мир", "FedEx", "https://www.fedex.com/fedextrack/?trknbr={}", _NEVER),
    "ups": ("мир", "UPS", "https://www.ups.com/track?loc=en_US&tracknum={}", r"1Z[0-9A-Z]{16}"),
    "aramex": ("мир", "Aramex", "https://www.aramex.com/track/results?ShipmentNumber={}",
               _NEVER),
    "emu": ("UZ", "EMU Express", "https://emu.uz/en/tracking?id={}", _NEVER),
    "bts": ("UZ", "BTS Express", "https://bts.uz/en/", _NEVER),
    "ipost": ("CN→UZ", "iPost", "https://ipost.uz/en/tracking/{}", _NEVER),
}


def manual_pages(
    number: str, phone: str | None = None, choice: str | None = None
) -> list[dict[str, str]]:
    """Official pages a person can open, but a program is not let into."""
    pages: list[dict[str, str]] = []
    for key, (side, name, url, shape) in _PAGES.items():
        if key != choice and not re.fullmatch(shape, number):
            continue
        page = {"name": name, "url": url.format(number), "side": side}
        if key == "sf":
            digits = re.sub(r"\D", "", phone or "")[-4:]
            page["note"] = "спросит последние 4 цифры телефона" + (
                f": {digits}" if digits else "")
        pages.append(page)
    return pages
