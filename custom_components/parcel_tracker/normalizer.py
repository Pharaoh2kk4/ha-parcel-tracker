"""Translate carrier codes and texts into the seven common statuses."""

from __future__ import annotations

import logging
import re

from .const import Status

_LOGGER = logging.getLogger(__name__)
_reported: set[str] = set()

_CODES: dict[str, Status] = {
    **dict.fromkeys(
        ("GWMS_ACCEPT", "GWMS_PACKAGE", "PRE_READY_TO_SHIP", "CONSIGN"),
        Status.PENDING,
    ),
    **dict.fromkeys(
        ("PU_PICKUP_SUCCESS", "CW_INBOUND", "GWMS_OUTBOUND"), Status.ACCEPTED
    ),
    **dict.fromkeys(
        (
            "CW_OUTBOUND", "CW_COMMON_PROCESSING1", "SC_INBOUND_SUCCESS",
            "SC_OUTBOUND_SUCCESS", "SC_TRANS_INBOUND_SUCCESS",
            "SC_TRANS_OUTBOUND_SUCCESS", "CC_EX_SUCCESS", "LH_HO_IN_SUCCESS",
            "LH_HO_AIRLINE", "LH_DEPART", "LH_ARRIVE", "LH_POST_COLLECTION",
            "COMMON_INTRANSIT", "TD_TRANS_DEPART", "TD_TRANS_ARRIVE",
            "TD_TRANS_ARRIVE_C", "CC_IM_SUCCESS", "CC_HO_OUT_SUCCESS",
            "GTMS_ACCEPT", "GTMS_SC_ARRIVE", "GTMS_SC_DEPART",
            "LAST_MILE_ASN_NOTIFY",
        ),
        Status.IN_TRANSIT,
    ),
    **dict.fromkeys(("CC_EX_START", "CC_HO_IN_SUCCESS", "CC_IM_START"), Status.CUSTOMS),
    **dict.fromkeys(
        (
            "GTMS_OE_DEPART", "GTMS_DO_DEPART", "GSTA_INFORM_BUYER",
            "GTMS_WAIT_SELF_PICK", "GTMS_STA_SIGNED",
        ),
        Status.DELIVERY,
    ),
    "GTMS_SIGNED": Status.DELIVERED,
    **dict.fromkeys(
        ("CC_IM_FAILURE", "CC_IM_EXCEPTION", "GTMS_STA_SIGN_FAILURE", "EXCEPTION"),
        Status.PROBLEM,
    ),
}

# Checked top to bottom, so the specific phrases come before the generic ones.
_TEXT_RULES: tuple[tuple[Status, str], ...] = (
    (Status.PROBLEM,
     r"unsuccessful|failed|return(ed)? to (the )?sender|\bretention\b|lost|"
     r"возврат|неудачн|утер|退回|异常|qaytaril"),
    (Status.IN_TRANSIT,
     r"(return(ed)?|release[d]?|clear(ed|ance)?) (item )?(from|by) customs|"
     r"customs clearance (completed|success)|выпущен[оа]? таможн|"
     r"таможенное оформление (завершено|окончено)|清关完成"),
    (Status.CUSTOMS, r"customs|таможн|海关|清关|bojxona"),
    (Status.DELIVERY,
     r"out for .*delivery|delivery office|ready for (pick|collect)|"
     r"передан[оа]? курьеру|прибыл[оа]? в (отделение|место вручения)|"
     r"готов[оа]? к выдаче|派送|待取件|yetkazib berish"),
    (Status.DELIVERED,
     r"final delivery|\bdelivered\b|вручен|доставлен[оа]?\b|получен[оа]? адресатом|"
     r"签收|topshirildi"),
    (Status.ACCEPTED,
     r"posting|collection|accepted|picked up|принят|приём|прием|揽收|收寄|qabul"),
    (Status.IN_TRANSIT,
     r"transit|depart|arriv|sorting|export|import|send|receive|bag|dispatch|flight|"
     r"отправ|прибы|сортиров|покинул|экспорт|импорт|到达|离开|发往|运输|jo.?natil|keldi"),
)


def normalize(code: str, text: str) -> Status | None:
    """Return a common status, or None when the event is not recognised."""
    if code and (status := _CODES.get(code.strip().upper())):
        return status
    lowered = (text or "").lower()
    for status, pattern in _TEXT_RULES:
        if re.search(pattern, lowered):
            return status
    key = f"{code}|{text}"
    if key not in _reported:
        _reported.add(key)
        _LOGGER.warning("Неизвестный статус: code=%r text=%r", code, text)
    return None
