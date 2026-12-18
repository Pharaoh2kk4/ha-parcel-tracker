"""The integration's own Telegram bot. No Home Assistant imports: testable.

The token belongs to a bot the user made at @BotFather. Only chats allowed in
the settings can add or see parcels; others are remembered so that the user can
allow them there. The token is part of every URL, so errors are logged by type
only.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime

import aiohttp

from .models import TASHKENT

_LOGGER = logging.getLogger(__name__)

API = "https://api.telegram.org/bot{}/{}"
_NUMBER = re.compile(r"(?=[A-Z]*[0-9])[A-Z0-9]{8,30}")
_PHONE = re.compile(r"\+?\d{9,15}")
HELP_INPUT = ("Пришлите трек-номер, при желании название и телефон через пробел, "
              "например:\nLP00123456789012 Запчасти для насоса\n"
              "Статусы смотрите в Home Assistant.")
HELP_FULL = ("Пришлите трек-номер и, если нужно, название через пробел.\n"
             "Кнопки внизу показывают ваши посылки.")
INPUT_ONLY = "Просмотр посылок в боте выключен. Статусы смотрите в Home Assistant."
MODES = ("input", "full")  # input: only adding (the spec), full: also the menu
WAIT = "Запрос отправлен. Дождитесь разрешения в Home Assistant."

START = "▶️ Старт"
START_KEYBOARD = {"keyboard": [[{"text": START}]], "resize_keyboard": True,
                  "input_field_placeholder": "Нажмите «Старт»"}

PARCELS, ARCHIVE, ADD, HELP_BUTTON = "📦 Посылки", "🗄 Архив", "➕ Добавить", "❓ Помощь"
KEYBOARD = {"keyboard": [[{"text": PARCELS}, {"text": ARCHIVE}],
                         [{"text": ADD}, {"text": HELP_BUTTON}]],
            "resize_keyboard": True, "is_persistent": True}
COMMANDS = [{"command": "list", "description": "Мои посылки"},
            {"command": "archive", "description": "Архив"},
            {"command": "help", "description": "Что умеет бот"}]

# A screen is the text of one message and its buttons.
Screen = tuple[str, dict | None]


def _button(text: str, data: str) -> dict:
    return {"text": text[:60], "callback_data": data}


def _when(value: str | None) -> str:
    if not value:
        return ""
    return datetime.fromisoformat(value).astimezone(TASHKENT).strftime("%d.%m %H:%M")


def list_screen(parcels: list[dict], archived: bool) -> Screen:
    rows = [p for p in parcels if p["archived"] == archived]
    if not rows:
        return ("Архив пуст" if archived else "Посылок нет"), None
    kind = "x" if archived else "a"
    return (
        f"{'Архив' if archived else 'Ваши посылки'}: {len(rows)}",
        {"inline_keyboard": [
            [_button(f"{p['parcel_name']} — {p['status_name']}",
                     f"p:{p['tracking_number']}")]
            for p in rows[:30]
        ] + [[_button("🔄 Показать заново", f"l:{kind}")]]},
    )


def parcel_screen(p: dict) -> Screen:
    number = p["tracking_number"]
    lines = [f"📦 {p['parcel_name']}",
             f"Статус: {'застряла?' if p['stuck'] else p['status_name']}",
             f"Номер: {number}"]
    if p.get("alt_number"):
        lines.append(f"Новый номер: {p['alt_number']}")
    last = " · ".join(filter(None, (
        p.get("location"), p.get("last_event"), _when(p.get("last_event_time")))))
    lines.append(last or p.get("hint") or "Данных пока нет")
    if p.get("unavailable"):
        names = ", ".join(sorted({s["name"] for s in p["unavailable"]}))
        lines.append(f"⚠ Источник недоступен: {names}")
    if p.get("checked_at"):
        lines.append(f"Проверено: {_when(p['checked_at'])}")
    for page in [*p.get("sources", []), *p.get("manual", [])]:
        lines.append(f"{page['name']}: {page['url']}")
    buttons = [[_button("📜 История", f"h:{number}")]]
    if not p["archived"]:
        buttons[0].append(_button("🔄 Обновить", f"r:{number}"))
    buttons.append([_button("⬅️ Назад", "l:x" if p["archived"] else "l:a")])
    return "\n".join(lines), {"inline_keyboard": buttons}


def history_screen(p: dict) -> Screen:
    changes = [f"{_when(h['time'])} — {h['status_name']}" for h in p["status_history"]]
    events = [
        f"{_when(e['time'])} {e.get('text_ru') or e['text']}"
        + (f" ({e['location']})" if e.get("location") else "")
        for e in p["events"]
    ]
    text = "\n".join([
        f"📜 {p['parcel_name']}", "", "Статусы:", *(changes or ["пока нет"]),
        "", "События:", *(events or ["пока нет"]),
    ])
    if len(text) > 3900:  # Telegram's limit; newest come first
        text = text[:3900].rsplit("\n", 1)[0] + "\n…"
    return text, {"inline_keyboard": [[_button("⬅️ Назад", f"p:{p['tracking_number']}")]]}


class TelegramError(Exception):
    def __init__(self, code: int, text: str) -> None:
        super().__init__(text)
        self.code = code


async def call(session, token: str, method: str, data: dict | None = None,
               timeout: int = 20):
    try:
        async with session.post(
            API.format(token, method), json=data or {},
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            payload = await resp.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise TelegramError(0, type(err).__name__) from None
    if not isinstance(payload, dict) or not payload.get("ok"):
        payload = payload if isinstance(payload, dict) else {}
        raise TelegramError(
            int(payload.get("error_code") or 0),
            str(payload.get("description") or "неверный ответ"),
        )
    return payload["result"]


class Access:
    """Who wrote to the bot and who may use it. {chat id: {name, username, denied, asked}}"""

    KEEP = 20  # strangers must not fill the list

    def __init__(self, chats: dict[str, dict], allowed: list[str]) -> None:
        self.chats = chats
        self.allowed = {str(chat) for chat in allowed}

    def waiting(self, chat_id: str) -> bool:
        """Has pressed Start and gets no answer from the administrator yet."""
        entry = self.chats.get(chat_id)
        return bool(entry and entry.get("asked", True) and not entry.get("denied")
                    and chat_id not in self.allowed)

    def seen(self, chat_id: str, name: str, username: str, asks: bool = False) -> bool:
        """Remember a sender. True if the list changed."""
        old = self.chats.get(chat_id)
        new = {"name": name, "username": username,
               "denied": bool(old and old.get("denied")),
               "asked": asks or bool(old and old.get("asked", True))}
        if old == new:
            return False
        self.chats.pop(chat_id, None)
        self.chats[chat_id] = new
        strangers = [c for c, e in self.chats.items()
                     if c not in self.allowed and not e.get("denied")]
        for gone in strangers[: -self.KEEP]:
            del self.chats[gone]
        return True

    def decide(self, chat_id: str, allow: bool) -> None:
        entry = self.chats.setdefault(chat_id, {"name": chat_id, "username": ""})
        entry["denied"] = not allow
        (self.allowed.add if allow else self.allowed.discard)(chat_id)

    def unblock(self, chat_id: str) -> None:
        """No access yet: the person has to press Start again."""
        self.chats[chat_id].update(denied=False, asked=False)
        self.allowed.discard(chat_id)

    def denied(self, chat_id: str) -> bool:
        return bool(self.chats.get(chat_id, {}).get("denied"))

    def listing(self) -> list[dict]:
        """For the card: waiting requests first, blocked chats last."""
        rows = [
            {"id": chat, "name": e["name"], "username": e["username"],
             "allowed": chat in self.allowed,
             "asked": e.get("asked", True),
             "denied": bool(e.get("denied")) and chat not in self.allowed}
            for chat, e in self.chats.items()
        ]
        return sorted(rows, key=lambda r: (r["denied"], r["allowed"]))


class Bot:
    def __init__(
        self,
        session,
        token: str,
        access: Access,
        add: Callable[[str, str, str], Awaitable[None]],
        parcels: Callable[[], list[dict]],
        refresh: Callable[[str], Awaitable[None]],
        changed: Callable[[str | None], Awaitable[None]],
        mode: str = "input",
        notify: bool = True,
    ) -> None:
        self.mode = mode if mode in MODES else "input"
        self.notify = notify  # status changes are pushed to allowed chats
        self._session = session
        self._token = token
        self.access = access
        self._add = add
        self._parcels = parcels
        self._refresh = refresh
        self._changed = changed  # called with the id of a new request

    async def reply_to(self, message: dict) -> Screen | None:
        """The answer to one incoming message, None to stay silent."""
        chat = message.get("chat") or {}
        if chat.get("type") != "private" or not message.get("text"):
            return None
        chat_id = str(chat.get("id"))
        person = " ".join(filter(None, (chat.get("first_name"), chat.get("last_name"))))
        allowed = chat_id in self.access.allowed
        start = message["text"] == START or message["text"].split()[0:1] == ["/start"]
        if not allowed and not start and chat_id not in self.access.chats:
            return None
        asks = (start and not allowed and not self.access.denied(chat_id)
                and not self.access.waiting(chat_id))
        if self.access.seen(chat_id, person or chat_id, chat.get("username") or "", asks):
            await self._changed(chat_id if asks else None)
        if not allowed:
            # Only Start does anything, once per request.
            return (WAIT, {"remove_keyboard": True}) if asks else None
        words = message["text"].split()
        first = words[0] if words else ""
        full = self.mode == "full"
        if message["text"] in (PARCELS, ARCHIVE) or first in ("/list", "/archive"):
            if not full:
                return INPUT_ONLY, {"remove_keyboard": True}
            return list_screen(self._parcels(), message["text"] == ARCHIVE
                               or first == "/archive")
        number = first.upper().replace("-", "")
        keyboard = KEYBOARD if full else {"remove_keyboard": True}
        if message["text"] in (ADD, HELP_BUTTON) or not _NUMBER.fullmatch(number):
            return (HELP_FULL if full else HELP_INPUT), keyboard
        rest = words[1:]
        phone = ""
        if rest and _PHONE.fullmatch(rest[-1]):
            phone = rest.pop()
        try:
            await self._add(number, " ".join(rest), phone)
        except Exception as err:  # the user must get an answer either way
            _LOGGER.warning("Telegram: посылка не добавлена: %s", err)
            return f"Не получилось добавить: {err}", None
        return f"Добавил посылку {number}", keyboard

    async def press(self, chat_id: str, data: str) -> Screen | None:
        """The screen behind an inline button. Only for allowed chats, full mode."""
        if chat_id not in self.access.allowed or self.mode != "full":
            return None
        action, _, value = data.partition(":")
        if action == "l":
            return list_screen(self._parcels(), value == "x")
        if action == "r":
            await self._refresh(value)
        parcel = next(
            (p for p in self._parcels() if p["tracking_number"] == value), None)
        if parcel is None:
            return "Этой посылки больше нет", None
        return history_screen(parcel) if action == "h" else parcel_screen(parcel)

    async def _call(self, method: str, data: dict) -> None:
        try:
            await call(self._session, self._token, method, data)
        except TelegramError as err:
            # "not modified" is normal when a screen is shown again
            if "not modified" not in str(err):
                _LOGGER.warning("Telegram: %s не выполнен (%s)", method, err.code)

    async def welcome(self, chat_id: str, text: str = "Доступ разрешён.") -> None:
        """Allowed, or the mode changed: set up the menu to match."""
        scope = {"type": "chat", "chat_id": chat_id}
        if self.mode == "full":
            await self._call("setMyCommands", {"commands": COMMANDS, "scope": scope})
            await self.send(chat_id, f"{text}\n{HELP_FULL}", KEYBOARD)
        else:
            await self._call("deleteMyCommands", {"scope": scope})
            await self.send(chat_id, f"{text}\n{HELP_INPUT}", {"remove_keyboard": True})

    async def set_mode(self, mode: str, notify: bool) -> None:
        """The administrator's choice. Chats are told only when the menu changes."""
        changed = mode in MODES and mode != self.mode
        if mode in MODES:
            self.mode = mode
        self.notify = notify
        if changed:
            for chat_id in list(self.access.allowed):
                await self.welcome(chat_id, "Режим бота изменён.")

    async def unblocked(self, chat_id: str) -> None:
        await self.send(
            chat_id, "Вас разблокировали. Нажмите «Старт», чтобы запросить доступ.",
            START_KEYBOARD)

    async def close(self, chat_id: str) -> None:
        """Refused or revoked: take the menu away."""
        await self._call("deleteMyCommands",
                         {"scope": {"type": "chat", "chat_id": chat_id}})
        await self.send(chat_id, "Доступ закрыт.", {"remove_keyboard": True})

    async def send(self, chat_id: str, text: str, markup: dict | None = None) -> None:
        data = {"chat_id": chat_id, "text": text[:4000],
                "link_preview_options": {"is_disabled": True}}
        if markup:
            data["reply_markup"] = markup
        await self._call("sendMessage", data)

    async def _handle(self, update: dict) -> None:
        if query := update.get("callback_query"):
            message = query.get("message") or {}
            chat_id = str((message.get("chat") or {}).get("id"))
            await self._call("answerCallbackQuery", {"callback_query_id": query["id"]})
            if screen := await self.press(chat_id, query.get("data") or ""):
                data = {"chat_id": chat_id, "message_id": message.get("message_id"),
                        "text": screen[0],
                        "link_preview_options": {"is_disabled": True}}
                if screen[1]:
                    data["reply_markup"] = screen[1]
                await self._call("editMessageText", data)
        elif message := update.get("message"):
            chat = message.get("chat") or {}
            chat_id = str(chat.get("id"))
            if screen := await self.reply_to(message):
                await self.send(chat_id, *screen)
            elif chat.get("type") == "private" and chat_id not in self.access.allowed:
                # Telegram cannot lock the input field, so the message is removed.
                await self._call("deleteMessage", {
                    "chat_id": chat_id, "message_id": message.get("message_id")})

    async def broadcast(self, text: str) -> None:
        if not self.notify:
            return
        for chat_id in list(self.access.allowed):
            await self.send(chat_id, text)

    async def run(self) -> None:
        """Long polling, so Home Assistant does not have to be reachable."""
        offset = 0
        while True:
            try:
                updates = await call(
                    self._session, self._token, "getUpdates",
                    {"offset": offset, "timeout": 50,
                     "allowed_updates": ["message", "callback_query"]},
                    timeout=70,
                )
            except TelegramError as err:
                if err.code == 401:
                    _LOGGER.error("Telegram: токен не принят, бот остановлен")
                    return
                if err.code == 409:
                    _LOGGER.warning("Telegram: этим ботом уже пользуется другая "
                                    "программа, нужен отдельный бот")
                await asyncio.sleep(30)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    await self._handle(update)
                except Exception:  # one odd update must not stop the bot
                    _LOGGER.exception("Telegram: сообщение не обработано")
