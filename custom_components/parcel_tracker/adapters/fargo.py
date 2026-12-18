"""Fargo courier: the request its own page fargo.uz/track makes.

Not yet confirmed with a real parcel: the fields were read from the site's code.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..const import Status
from ..models import Event, parse_time
from .base import Adapter, AdapterError

URL = "https://fargo.tezbor.uz/api/v1/public/order/{}/history_items"

_GROUPS = {
    "new": Status.PENDING, "accept": Status.ACCEPTED, "pickup": Status.ACCEPTED,
    "picked": Status.ACCEPTED, "transit": Status.IN_TRANSIT,
    "delivery": Status.DELIVERY, "done": Status.DELIVERED,
}

# The site's own list: code -> (group, Russian name)
STAGES = {
    "created": ("new", "Заказ создан"),
    "unassigned": ("new", "Заказ ожидает назначения курьера"),
    "pending_assign_to_courier": ("new", "Ожидается назначение курьера"),
    "driver_unassigned": ("new", "Водитель не назначен"),
    "collection_arranged_or_requested": ("new", "Запрос на сбор оформлен"),
    "future_pickup_requested": ("new", "Запрошен будущий вывоз"),
    "future_delivery_requested": ("new", "Запрошена будущая доставка"),
    "assigned_to_courier": ("accept", "Заказ назначен курьеру"),
    "accepted": ("accept", "Заказ принят"),
    "pickup_confirmed": ("accept", "Вывоз подтвержден"),
    "delivery_scheduled": ("accept", "Доставка запланирована"),
    "dispatched": ("transit", "Отправлено"),
    "in_sorting_facility": ("transit", "В сортировочном центре"),
    "in_different_warehouse": ("transit", "На другом складе"),
    "on_his_way": ("pickup", "Водитель в пути"),
    "ready_for_pickup": ("pickup", "Готов к вывозу"),
    "arrived": ("pickup", "Водитель прибыл"),
    "picked_up": ("picked", "Заказ забран"),
    "picked_up_auto": ("picked", "Заказ забран автоматически"),
    "partially_in_sorting_facility": ("transit", "Частично в сортировочном центре"),
    "in_transit": ("transit", "В пути"),
    "in_transit_to_supplier": ("transit", "В пути к поставщику"),
    "transited_to_supplier": ("transit", "Доставлено поставщику"),
    "prepared_for_transit": ("transit", "Подготовлено к отправке"),
    "arrived_at_border": ("transit", "Прибыло на границу"),
    "clearing_customs": ("transit", "Проходит таможню"),
    "released_by_customs": ("transit", "Выпущено таможней"),
    "out_for_delivery": ("delivery", "Выдано для доставки"),
    "ready_for_issue": ("delivery", "Готово к выдаче"),
    "pick_up_attempt": ("pickup", "Попытка вывоза"),
    "first_pickup_attempt": ("pickup", "Первая попытка вывоза"),
    "second_pickup_attempt": ("pickup", "Вторая попытка вывоза"),
    "third_pickup_attempt": ("pickup", "Третья попытка вывоза"),
    "other_pickup_attempt": ("pickup", "Другая попытка вывоза"),
    "delivery_attempt": ("delivery", "Попытка доставки"),
    "first_delivery_attempt": ("delivery", "Первая попытка доставки"),
    "second_delivery_attempt": ("delivery", "Вторая попытка доставки"),
    "third_delivery_attempt": ("delivery", "Третья попытка доставки"),
    "other_delivery_attempt": ("delivery", "Другая попытка доставки"),
    "arrived_to_delivery_address": ("delivery", "Прибыло на адрес доставки"),
    "completed": ("done", "Заказ выполнен"),
    "delivered_to_locker": ("done", "Доставлено в локер"),
    "issued": ("done", "Выдано"),
    "cod_transferred": ("done", "Наложенный платеж переведен"),
    "partial_complete": ("done", "Заказ частично выполнен"),
    "delivery_failed": ("failed", "Доставка не удалась"),
    "pick_up_failed": ("failed", "Вывоз не удался"),
    "all_failed": ("failed", "Все попытки неудачны"),
    "delivery_rejected": ("failed", "Доставка отклонена"),
    "bad_sender_address": ("issue", "Неверный адрес отправителя"),
    "bad_recipient_address": ("issue", "Неверный адрес получателя"),
    "overdue": ("issue", "Просрочено"),
    "lost": ("lost", "Утеряно"),
    "damaged": ("lost", "Повреждено"),
    "lost_or_damaged": ("lost", "Утеряно или повреждено"),
    "lost_or_damaged_closed": ("lost", "Утеряно или повреждено (закрыто)"),
    "to_be_returned": ("return", "Подлежит возврату"),
    "out_for_return": ("return", "Выдано на возврат"),
    "returning_to_origin": ("return", "Возвращается отправителю"),
    "returned_to_origin": ("return", "Возвращено отправителю"),
    "to_be_returned_to_wing": ("return", "Подлежит возврату в Wing"),
    "returning_to_wing": ("return", "Возвращается в Wing"),
    "returned_to_wing": ("return", "Возвращено в Wing"),
    "returned_by_customs": ("return", "Возвращено таможней"),
    "dispatch_for_return": ("return", "Отправлено на возврат"),
    "sender_not_available": ("issue", "Отправитель недоступен"),
    "parcel_not_ready": ("issue", "Посылка не готова"),
    "sender_mobile_switched_off": ("issue", "Телефон отправителя выключен"),
    "sender_mobile_wrong": ("issue", "Неверный номер телефона отправителя"),
    "sender_mobile_no_response": ("issue", "Отправитель не отвечает"),
    "sender_address_change_requested": ("issue", "Отправитель запросил смену адреса"),
    "sender_name_missing": ("issue", "Имя отправителя отсутствует"),
    "out_of_pickup_area": ("issue", "Вне зоны вывоза"),
    "unable_to_access_sender_premises": ("issue", "Нет доступа к помещению отправителя"),
    "pickup_delay_due_to_late_booking": ("issue", "Вывоз задержан из-за позднего заказа"),
    "bad_weather_during_pickup": ("issue", "Плохая погода во время вывоза"),
    "recipient_not_available": ("issue", "Получатель недоступен"),
    "recipient_mobile_switched_off": ("issue", "Телефон получателя выключен"),
    "recipient_mobile_wrong": ("issue", "Неверный номер телефона получателя"),
    "recipient_mobile_no_response": ("issue", "Получатель не отвечает"),
    "recipient_address_change_requested": ("issue", "Получатель запросил смену адреса"),
    "recipient_name_missing": ("issue", "Имя получателя отсутствует"),
    "out_of_delivery_area": ("issue", "Вне зоны доставки"),
    "unable_to_access_recipient_premises": ("issue", "Нет доступа к помещению получателя"),
    "delivery_delay_due_to_late_booking": ("issue", "Доставка задержана из-за позднего заказа"),
    "no_time_for_delivery": ("issue", "Нет времени на доставку"),
    "no_capacity": ("issue", "Нет вместимости"),
    "no_capacity_for_delivery": ("issue", "Нет вместимости для доставки"),
    "bad_weather_during_delivery": ("issue", "Плохая погода во время доставки"),
    "cod_not_ready": ("issue", "Наложенный платеж не готов"),
    "recipient_wants_inspect_item": ("issue", "Получатель хочет осмотреть товар"),
    "wrong_shipment": ("issue", "Неверная отправка"),
    "incomplete_parcel": ("issue", "Неполная посылка"),
    "incorrect_packing": ("issue", "Неверная упаковка"),
    "prohibited_items": ("issue", "Запрещенные предметы"),
    "id_or_document_required_missing": ("issue", "Отсутствует ID или необходимый документ"),
    "no_awb_printed": ("issue", "AWB не распечатан"),
    "other_reason": ("issue", "Другая причина"),
    "mis_routed": ("issue", "Неверно маршрутизировано"),
    "cancelled": ("cancelled", "Заказ отменен"),
    "destroyed_on_customer_request": ("cancelled", "Уничтожено по запросу клиента"),
    "duty_declined": ("cancelled", "Пошлина отклонена"),
    "driver_cancelled": ("cancelled", "Отменено водителем"),
    "driver_rejected": ("issue", "Отклонено водителем"),
    "pickup_rejected": ("issue", "Вывоз отклонен"),
    "rejected_by_customs": ("cancelled", "Отклонено таможней"),
    "cancelled_due_to_out_of_delivery_area": ("cancelled", "Отменено из-за выхода за зону доставки"),
    "on_hold": ("hold", "В ожидании"),
    "pickup_on_hold": ("hold", "Вывоз в ожидании"),
    "office_closed": ("hold", "Офис закрыт"),
    "check_address": ("hold", "Проверить адрес"),
}


def parse(payload: Any) -> list[Event]:
    data = payload.get("data") if isinstance(payload, dict) else None
    items = data.get("list") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise AdapterError("неожиданный формат ответа Fargo")
    events = []
    for item in items:
        if not isinstance(item, dict):
            continue
        value = item.get("date")
        if isinstance(value, (int, float)) and value < 1e11:
            value *= 1000  # seconds, parse_time expects milliseconds
        time = parse_time(value)
        code = str(item.get("status") or "")
        group, text = STAGES.get(code, ("", ""))
        text = text or str(item.get("status_desc") or code)
        if time is None or not text or code == "update":
            continue
        status = _GROUPS.get(group, Status.PROBLEM) if group else None
        events.append(Event(time=time, text=text, source="fargo", status=status))
    return events


class FargoAdapter(Adapter):
    id = "fargo"
    name = "Fargo"
    side = "UZ"
    page_url = "https://fargo.uz/ru/track?id={}"

    async def fetch(self, number: str, phone: str | None = None) -> list[Event]:
        status, payload = await self.get_json(
            URL.format(quote(number, safe="")), headers={"Accept": "application/json"}
        )
        if status == 404:
            return []
        if status != 200:
            raise AdapterError(f"HTTP {status}")
        return parse(payload)
