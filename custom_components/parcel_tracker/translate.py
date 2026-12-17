"""Russian text for carrier events. The original text is always kept as is."""

from __future__ import annotations

import re

from .const import Status

# Cainiao action codes
_CODES = {
    "GWMS_ACCEPT": "Заказ принят на складе продавца",
    "GWMS_PACKAGE": "Посылка упакована",
    "PRE_READY_TO_SHIP": "Готовится к отправке",
    "CONSIGN": "Продавец оформил отправку",
    "PU_PICKUP_SUCCESS": "Получена логистической компанией",
    "GWMS_OUTBOUND": "Покинула склад продавца",
    "CW_INBOUND": "Поступила на склад",
    "CW_OUTBOUND": "Покинула склад",
    "CW_COMMON_PROCESSING1": "Обрабатывается на складе",
    "SC_INBOUND_SUCCESS": "Прибыла в сортировочный центр",
    "SC_OUTBOUND_SUCCESS": "Покинула сортировочный центр",
    "SC_TRANS_INBOUND_SUCCESS": "Прибыла в транзитный центр",
    "SC_TRANS_OUTBOUND_SUCCESS": "Покинула транзитный центр",
    "CC_EX_START": "Начато таможенное оформление на вывоз",
    "CC_EX_SUCCESS": "Прошла таможню на вывоз",
    "LH_HO_IN_SUCCESS": "Передана международному перевозчику",
    "LH_HO_AIRLINE": "Передана авиакомпании",
    "LH_DEPART": "Отправлена из страны отправления",
    "LH_ARRIVE": "Прибыла в страну назначения",
    "LH_POST_COLLECTION": "Принята почтовой службой для перевозки",
    "COMMON_INTRANSIT": "В пути",
    "TD_TRANS_DEPART": "Покинула транзитный пункт",
    "TD_TRANS_ARRIVE": "Прибыла в транзитный пункт",
    "TD_TRANS_ARRIVE_C": "Прибыла в транзитный пункт",
    "CC_HO_IN_SUCCESS": "Передана на таможню страны назначения",
    "CC_IM_START": "Начато таможенное оформление на ввоз",
    "CC_IM_SUCCESS": "Прошла таможню",
    "CC_HO_OUT_SUCCESS": "Покинула таможню",
    "CC_IM_FAILURE": "Не прошла таможенное оформление",
    "CC_IM_EXCEPTION": "Проблема на таможне",
    "GTMS_ACCEPT": "Принята местной службой доставки",
    "GTMS_SC_ARRIVE": "Прибыла в местный сортировочный центр",
    "GTMS_SC_DEPART": "Покинула местный сортировочный центр",
    "GTMS_OE_DEPART": "Отправлена на следующий пункт",
    "GTMS_DO_DEPART": "Передана курьеру",
    "LAST_MILE_ASN_NOTIFY": "Местная служба доставки получила данные о посылке",
    "GSTA_INFORM_BUYER": "Готова к выдаче, получатель уведомлён",
    "GTMS_WAIT_SELF_PICK": "Ожидает получателя в пункте выдачи",
    "GTMS_STA_SIGNED": "Прибыла в пункт выдачи",
    "GTMS_SIGNED": "Вручена получателю",
    "GTMS_STA_SIGN_FAILURE": "Не удалось передать в пункт выдачи",
    "EXCEPTION": "Проблема с доставкой",
}

# Usual English phrases of postal services (UPU) and aggregators, first match wins
_PHRASES = (
    (r"unsuccessful .*delivery|delivery failed", "Неудачная попытка вручения"),
    (r"return(ed)? to (the )?sender|return item(?! from)", "Возврат отправителю"),
    (r"(return(ed)?|release[d]?) .*from customs|customs clearance (complete|success)",
     "Выпущена таможней"),
    (r"(send|sent|presented|handed).*to customs", "Передана на таможню"),
    (r"customs", "Таможенное оформление"),
    (r"out for .*delivery", "Передана на доставку"),
    (r"ready for (pick|collect)", "Готова к выдаче"),
    (r"delivery office", "Прибыла в отделение доставки"),
    (r"final delivery|\bdelivered\b", "Вручена получателю"),
    (r"posting|accepted|picked up|received by", "Принята перевозчиком"),
    (r"(send|sent) item abroad|export", "Отправлена за границу"),
    (r"(receive[d]?) item from abroad|import|destination country",
     "Прибыла в страну назначения"),
    (r"into bag|dispatch", "Упакована в почтовый мешок"),
    (r"sorting", "Сортировка"),
    (r"depart", "Покинула пункт"),
    (r"arriv", "Прибыла в пункт"),
)

_BY_STATUS = {
    Status.PENDING: "Ожидает отправки",
    Status.ACCEPTED: "Принята перевозчиком",
    Status.IN_TRANSIT: "В пути",
    Status.CUSTOMS: "Таможенное оформление",
    Status.DELIVERY: "Доставляется",
    Status.DELIVERED: "Вручена получателю",
    Status.PROBLEM: "Проблема с доставкой",
}


def russian(code: str, text: str, status: str | None) -> str:
    """Russian wording of one event; never returns foreign text."""
    text = (text or "").strip()
    if re.search("[а-яё]", text, re.IGNORECASE):
        return text
    result = _CODES.get((code or "").strip().upper())
    if not result:
        lowered = text.lower()
        result = next((ru for pattern, ru in _PHRASES if re.search(pattern, lowered)), None)
    if not result:
        result = _BY_STATUS.get(status, "Новое событие от перевозчика")
    # Cainiao puts the place in brackets: "[Xiaoshan District] Departed ..."
    place = re.match(r"\[([^\]]+)\]", text)
    return f"{result} ({place.group(1)})" if place else result
