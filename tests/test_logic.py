"""Pure logic tests with made-up responses in the carriers' formats."""

import asyncio
from datetime import datetime, timedelta, timezone

from custom_components.parcel_tracker.adapters import cainiao, fadcargo, fargo, mandarin, mkexpress, myeds, uzpost
from custom_components.parcel_tracker.detector import manual_pages, targets
from custom_components.parcel_tracker import telegram
from custom_components.parcel_tracker.telegram import Access, Bot
from custom_components.parcel_tracker.manual import parse_pasted
from custom_components.parcel_tracker.translate import russian
from custom_components.parcel_tracker.const import Status
from custom_components.parcel_tracker.detector import detect, targets
from custom_components.parcel_tracker.models import Event
from custom_components.parcel_tracker.normalizer import normalize
from custom_components.parcel_tracker.timeline import (
    current_status,
    merge,
    record_handoff,
    status_history,
)

NOW = datetime(2026, 12, 16, tzinfo=timezone.utc)


def event(days_ago, status, text="x"):
    return Event(NOW - timedelta(days=days_ago), text, "t", status=status)


def test_detector():
    assert detect("lp 001 234 567 890 12").adapters == ("cainiao", "uzpost")
    assert detect("CC123456789UZ").adapters == ("uzpost",)
    assert detect("RB123456789CN").adapters == ("cainiao", "uzpost")
    assert detect("SF1234567890123").carrier == "sf_express"
    assert detect("123456789012").hint


def test_normalizer():
    assert normalize("GTMS_SIGNED", "") is Status.DELIVERED
    assert normalize("", "Send item to customs") is Status.CUSTOMS
    assert normalize("", "Return item from customs") is Status.IN_TRANSIT
    assert normalize("", "到达海关") is Status.CUSTOMS
    assert normalize("", "Unsuccessful delivery") is Status.PROBLEM
    assert normalize("", "Item out for physical delivery") is Status.DELIVERY
    assert normalize("", "Final delivery") is Status.DELIVERED
    assert normalize("", "Posting/collection") is Status.ACCEPTED
    assert normalize("", "Принято в ОПС") is Status.ACCEPTED
    assert normalize("", "qwerty") is None


def test_cainiao_parse():
    assert cainiao.parse({"mailNo": "x", "status": "SELLER_PREPARING",
                          "detailList": []}) == []
    events = cainiao.parse({"detailList": [
        {"time": 1_797_000_000_000, "standerdDesc": "Departed", "actionCode": "LH_DEPART"},
        {"desc": "no time"},
    ]})
    assert [e.status for e in events] == [Status.IN_TRANSIT]


def test_cainiao_latest_trace():
    old = {"time": 1_797_000_000_000, "desc": "Departed", "actionCode": "LH_DEPART"}
    new = {"time": 1_797_100_000_000, "desc": "At station", "actionCode": "GTMS_STA_SIGNED"}
    events = merge([], cainiao.parse({"detailList": [old], "latestTrace": new}))
    assert [e.status for e in events] == [Status.IN_TRANSIT, Status.DELIVERY]
    assert len(merge([], cainiao.parse({"detailList": [old], "latestTrace": old}))) == 1
    assert normalize("GTMS_OE_DEPART", "") is Status.IN_TRANSIT


def test_cainiao_pauses_after_captcha():
    calls = []

    async def captcha_page(url, params=None):
        calls.append(url)
        return 200, None

    adapter = cainiao.CainiaoAdapter(session=None)
    adapter.get_json = captcha_page
    for _ in range(2):
        results, error = asyncio.run(adapter.fetch_many({"LP00123456789012": None}))
        assert (results, error) == ({}, cainiao.CAPTCHA_ERROR)
    assert len(calls) == 1


def test_russian_texts():
    assert russian("LH_DEPART", "Departed from origin country", "in_transit") == (
        "Отправлена из страны отправления")
    assert russian("SC_OUTBOUND_SUCCESS", "[Xiaoshan District] Departed", None) == (
        "Покинула сортировочный центр (Xiaoshan District)")
    assert russian("", "Return item from customs", "in_transit") == "Выпущена таможней"
    assert russian("", "Final delivery", "delivered") == "Вручена получателю"
    assert russian("", "到达海关", "customs") == "Таможенное оформление"
    assert russian("", "qwerty", None) == "Новое событие от перевозчика"
    assert russian("", "Принято в ОПС", "accepted") == "Принято в ОПС"


def test_cainiao_handoff():
    entry = {"mailNo": "LP00123456789012", "realMailNo": "PostNL 3SDFC0123456789",
             "destCpInfo": {"cpName": "PostNL"}}
    assert cainiao.handoff(entry) == {"number": "3SDFC0123456789", "carrier": "PostNL"}
    assert cainiao.handoff({"mailNo": "A", "copyRealMailNo": "RB123456789CN"}) == {
        "number": "RB123456789CN", "carrier": ""}
    assert cainiao.handoff({"mailNo": "RB123456789CN",
                            "copyRealMailNo": "RB123456789CN"}) is None
    assert cainiao.handoff({"mailNo": "LP00123456789012"}) is None
    pairs = dict(targets({"number": "LP00123456789012", "alt_number": "123456789012"}))
    assert pairs["LP00123456789012"] == ("cainiao", "uzpost")
    assert pairs["123456789012"] == ("cainiao", "uzpost")


def test_uzpost_parse_both_shapes():
    ips = [{"OperationalMailitems": {"TMailitemInfoFromScanning": [{"Events": {
        "TMailitemEventScanning": [{
            "LocalDateTime": "2026-12-15T09:40:00",
            "IPSEventType": {"Name": "Final delivery"},
            "EventOffice": {"Name": "Tashkent"},
        }]}}]}}]
    [item] = uzpost.parse(ips)
    assert (item.status, item.location) == (Status.DELIVERED, "Tashkent")
    assert item.time.utcoffset() == timedelta(hours=5)

    local = {"header": None, "gdeposilka": None, "shipox": {"data": {"list": [
        {"date": "2026-12-15T10:00:00Z", "status_ru": "Передано курьеру"}]}}}
    assert [e.status for e in uzpost.parse(local)] == [Status.DELIVERY]
    assert uzpost.parse({"header": None, "shipox": None, "gdeposilka": None}) == []


def test_status_history():
    events = [event(9, Status.ACCEPTED), event(7, Status.IN_TRANSIT),
              event(6, Status.IN_TRANSIT), event(5, None), event(3, Status.DELIVERED),
              event(2, Status.IN_TRANSIT)]
    changes = status_history(events, False, 14)
    assert [c["status"] for c in changes] == ["accepted", "in_transit", "delivered"]
    assert changes[1]["time"] == events[1].time.isoformat()
    stuck = status_history([event(20, Status.CUSTOMS)], True, 14)
    assert [c["status"] for c in stuck] == ["customs", "problem"]
    assert stuck[1]["time"] == (NOW - timedelta(days=6)).isoformat()
    assert status_history([], False, 14) == []


def test_handoff_keeps_old_numbers():
    parcel = {"number": "LP00123456789012"}
    record_handoff(parcel, {"number": "RB123456789CN", "carrier": ""}, NOW)
    record_handoff(parcel, {"number": "RB123456789CN", "carrier": ""}, NOW)
    record_handoff(parcel, {"number": "CC123456789UZ", "carrier": ""}, NOW)
    assert parcel["alt_number"] == "CC123456789UZ"
    assert [(n["previous"], n["number"]) for n in parcel["numbers"]] == [
        ("LP00123456789012", "RB123456789CN"), ("RB123456789CN", "CC123456789UZ")]


def test_cargo_only_when_picked():
    assert targets({"number": "YT2400000000000000"}) == [("YT2400000000000000", ("cainiao", "uzpost"))]
    assert targets({"number": "YT2400000000000000", "source": "mkexpress"}) == [
        ("YT2400000000000000", ("cainiao", "uzpost", "mkexpress"))]
    assert targets({"number": "MYEDS123456"}) == [("MYEDS123456", ("myeds",))]
    assert targets({"number": "AB123456789CN", "source": "uzpost"}) == [
        ("AB123456789CN", ("uzpost",))]


def test_cargo_answers():
    mk = mkexpress.parse({"status": 3, "updated_at": "2026-12-10T12:00:00+05:00",
                          "branch": {"name_ru": "Чиланзар"}})
    assert (mk[0].status, mk[0].location) == (Status.CUSTOMS, "Чиланзар")
    assert mkexpress.parse({"status": None, "updated_at": "2026-12-10T12:00:00"}) == []
    eds = myeds.parse({"success": True, "date": "01.12.2026", "flight": "A12",
                       "is_in_tashkent": True, "tashkent_date": "09.12.2026"})
    assert [e.status for e in eds] == [
        Status.ACCEPTED, Status.IN_TRANSIT, Status.DELIVERY]


def test_manual_pages():
    sf = manual_pages("SF1234567890123", "+998 90 123-45-67")
    assert sf[0]["note"].endswith("4567") and "SF1234567890123" in sf[0]["url"]
    assert [p["name"] for p in manual_pages("EE123456789CN")] == ["EMS", "China Post"]
    assert manual_pages("LP00123456789012") == []
    assert [p["name"] for p in manual_pages("JDX062031567030")] == ["JD Logistics"]
    assert [p["name"] for p in manual_pages("1Z999AA10123456784")] == ["UPS"]
    assert [p["name"] for p in manual_pages("12345678901", None, "yanwen")] == ["Yanwen"]
    assert [p["name"] for p in manual_pages("LP00123456789012", None, "sf")] == ["SF Express"]
    assert targets({"number": "LP00123456789012", "source": "sf"}) == [
        ("LP00123456789012", ("cainiao", "uzpost"))]


def test_telegram_only_for_allowed():
    added, requests, refreshed = [], [], []
    parcel = {
        "tracking_number": "LP00123456789012", "parcel_name": "Насос",
        "status_name": "В пути", "stuck": False, "archived": False,
        "status_history": [{"time": "2026-12-10T10:00:00+05:00", "status_name": "В пути"}],
        "events": [], "sources": [], "manual": [],
    }

    async def add(number, name, phone=""):
        added.append((number, name))

    async def refresh(number):
        refreshed.append(number)

    async def changed(request):
        requests.append(request)

    access = Access({}, ["1"])
    bot = Bot(None, "token", access, add, lambda: [parcel], refresh, changed, "full")

    def say(chat_id, text, kind="private"):
        chat = {"id": chat_id, "type": kind, "first_name": "Ali", "username": "ali"}
        screen = asyncio.run(bot.reply_to({"chat": chat, "text": text}))
        return screen and screen[0]

    def press(chat_id, data):
        screen = asyncio.run(bot.press(chat_id, data))
        return screen and screen[0]

    # a stranger gets one answer, then silence, and sees nothing
    assert "Запрос отправлен" in say(2, "/start")
    assert say(2, "LP00123456789012") is None and say(2, "📦 Посылки") is None
    assert say(2, "/start") is None  # one request at a time
    assert say(3, "привет") is None and "3" not in access.chats  # only Start counts
    assert press("2", "p:LP00123456789012") is None
    assert [r for r in requests if r] == ["2"]

    assert say(1, "привет").startswith("Пришлите")
    assert say(1, "📦 Посылки") == "Ваши посылки: 1"
    assert say(1, "🗄 Архив") == "Архив пуст"
    assert "Статус: В пути" in press("1", "p:LP00123456789012")
    assert "10.12 10:00 — В пути" in press("1", "h:LP00123456789012")
    press("1", "r:LP00123456789012")
    assert refreshed == ["LP00123456789012"]
    assert say(1, "lp00123456789012 Насос") == "Добавил посылку LP00123456789012"
    assert say(1, "LP00123456789012", "group") is None
    assert added == [("LP00123456789012", "Насос")]

    access.decide("2", False)
    assert say(2, "/start") is None
    assert access.listing()[-1]["denied"]
    access.unblock("2")
    assert not access.listing()[0]["denied"] and not access.listing()[0]["allowed"]
    assert not access.listing()[0]["asked"] and say(2, "/list") is None
    assert "Запрос отправлен" in say(2, "▶️ Старт")
    assert access.waiting("2") and [r for r in requests if r] == ["2", "2"]
    access.decide("2", True)
    assert say(2, "/list") == "Ваши посылки: 1"


def test_fargo_and_fad_answers():
    got = fargo.parse({"data": {"list": [
        {"status": "in_transit", "date": "2026-12-10T10:00:00+05:00"},
        {"status": "update", "date": "2026-12-10T11:00:00+05:00"},
        {"status": "lost", "date": 1796900000},
    ]}})
    assert [e.status for e in got] == [Status.IN_TRANSIT, Status.PROBLEM]
    assert got[1].time.year == 2026

    answer = {"shipments": [
        {"tracking_code": "AB123456789", "status": "Yo'lda",
         "departed_date": "01.12.2026", "updated_at": "2026-12-02 08:00:00"},
        {"tracking_code": "OTHER000001", "arrived_date": "2026-12-05"},
    ], "clientShipments": [{"tracking_code": "OTHER000002"}]}
    got = fadcargo.parse(answer, "AB123456789")
    assert [e.text for e in got] == ["Груз отправлен из Китая", "Yo'lda"]
    first = fadcargo.parse({"chinaWarehouse": True}, "AB123456789")
    later = fadcargo.parse({"chinaWarehouse": True}, "AB123456789")
    assert merge(first, later) == first


def test_telegram_input_only_mode():
    added, sent = [], []

    async def add(number, name, phone=""):
        added.append((number, name, phone))

    async def none(*args):
        pass

    async def fake_call(session, token, method, data=None, timeout=20):
        sent.append((method, (data or {}).get("text", "")))
        return {}

    telegram.call = fake_call
    parcel = {"tracking_number": "LP00123456789012", "parcel_name": "Насос",
              "status_name": "В пути", "stuck": False, "archived": False,
              "status_history": [], "events": [], "sources": [], "manual": []}
    bot = Bot(None, "t", Access({}, ["1"]), add, lambda: [parcel], none, none)
    assert bot.mode == "input"  # the spec: the bot only takes numbers

    def say(text):
        chat = {"id": 1, "type": "private", "first_name": "Ali"}
        return asyncio.run(bot.reply_to({"chat": chat, "text": text}))

    assert say("lp00123456789012 Насос +998901234567")[0] == "Добавил посылку LP00123456789012"
    assert added == [("LP00123456789012", "Насос", "+998901234567")]
    assert say("/list")[0].startswith("Просмотр посылок в боте выключен")
    assert asyncio.run(bot.press("1", "l:a")) is None
    assert say("привет")[1] == {"remove_keyboard": True}

    asyncio.run(bot.set_mode("full", True))  # one message per allowed chat
    assert [m for m, _ in sent] == ["setMyCommands", "sendMessage"]
    assert say("/list")[0] == "Ваши посылки: 1"

    bot.notify = False
    sent.clear()
    asyncio.run(bot.broadcast("статус"))
    assert sent == []


def test_manual_carrier_keeps_automatic_sources():
    # Picking a carrier that only a person can open does not stop the programs
    for choice in ("jd", "sf", "dhl", None):
        assert targets({"number": "JDX062031567030", "source": choice}) == [
            ("JDX062031567030", ("cainiao", "uzpost"))]


def test_template_stays_valid():
    from custom_components.parcel_tracker.adapters import _template

    got = _template.parse({"events": [{"time": "2026-12-10T10:00:00", "text": "Arrived"}]})
    assert len(got) == 1 and got[0].status is Status.IN_TRANSIT
    assert _template.TemplateAdapter(None).page_url.format("X")


def test_mandarin_answer():
    got = mandarin.parse({"found": True, "steps": [
        {"step": 1, "status": "available", "updated_at": "2026-12-01T10:00:00"},
        {"step": 2, "status": "pending", "updated_at": None},
        {"step": 3, "status": "nodata", "updated_at": None},
    ]})
    assert [e.status for e in got] == [Status.ACCEPTED, Status.IN_TRANSIT]
    assert mandarin.parse({"found": False, "steps": []}) == []
    assert [p["side"] for p in manual_pages("1Z999AA10123456784")] == ["мир"]


def test_pasted_events():
    events = parse_pasted(
        "Date and time\tStatus of Item\tLocation\n"
        "Oct 3, 2025, 1:53 PM\tArrived at export office\tNew York\n"
        "Feb 26, 2026, 8:44 AM\tPresented to import customs\n"
        "2026-03-01 10:00:00\n快件已签收\n"
        "Feb 30, 2026, 1:00 PM\tнет такой даты\n"
    )
    assert [(e.time.hour, e.time.minute) for e in events] == [(13, 53), (8, 44), (10, 0)]
    assert events[0].location == "New York" and events[0].source == "manual"
    assert events[1].status is Status.CUSTOMS
    assert parse_pasted("просто текст") == []
    assert len(merge(events, parse_pasted("Oct 3, 2025, 1:53 PM\tArrived at export office"))) == 3


def test_timeline():
    old = [event(3, Status.ACCEPTED, "a")]
    merged = merge(old, [event(3, Status.ACCEPTED, "a"), event(1, Status.CUSTOMS, "b")])
    assert len(merged) == 2
    added = NOW - timedelta(days=30)
    assert current_status(merged, added, NOW, 14) == (Status.CUSTOMS, False)
    assert current_status([event(20, Status.IN_TRANSIT)], added, NOW, 14) == (
        Status.PROBLEM, True)
    assert current_status([], NOW, NOW, 14) == (Status.PENDING, False)
    done = [event(40, Status.DELIVERED), event(30, Status.IN_TRANSIT)]
    assert current_status(done, added, NOW, 14) == (Status.DELIVERED, False)
    assert Event.from_dict(merged[0].as_dict()) == merged[0]


def test_carriers_recognised_by_number():
    # At least five carriers are named from the shape of the number alone
    shapes = {"LP00123456789012": "cainiao", "CC123456789UZ": "uzpost",
              "MYEDS123456": "myeds", "SF1234567890123": "sf_express",
              "YT2400000000000000": "yunexpress", "JDX062031567030": "jd",
              "1Z999AA10123456784": "ups", "EE123456789CN": "china_post",
              "4PX1234567890123": "fourpx"}
    for number, carrier in shapes.items():
        assert detect(number).carrier == carrier, number
