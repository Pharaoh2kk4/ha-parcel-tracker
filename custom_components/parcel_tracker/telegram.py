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

import aiohttp

_LOGGER = logging.getLogger(__name__)

API = "https://api.telegram.org/bot{}/{}"
_NUMBER = re.compile(r"(?=[A-Z]*[0-9])[A-Z0-9]{8,30}")
HELP = ("Пришлите трек-номер и, если нужно, название через пробел.\n"
        "/list — мои посылки")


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
    """Who wrote to the bot and who may use it. {chat id: {name, username, denied}}"""

    KEEP = 20  # strangers must not fill the list

    def __init__(self, chats: dict[str, dict], allowed: list[str]) -> None:
        self.chats = chats
        self.allowed = {str(chat) for chat in allowed}

    def seen(self, chat_id: str, name: str, username: str) -> bool:
        """Remember a sender. True if the list changed."""
        old = self.chats.get(chat_id)
        new = {"name": name, "username": username,
               "denied": bool(old and old.get("denied"))}
        if old == new:
            return False
        self.chats.pop(chat_id, None)
        self.chats[chat_id] = new
        strangers = [c for c in self.chats if c not in self.allowed]
        for gone in strangers[: -self.KEEP]:
            del self.chats[gone]
        return True

    def decide(self, chat_id: str, allow: bool) -> None:
        entry = self.chats.setdefault(chat_id, {"name": chat_id, "username": ""})
        entry["denied"] = not allow
        (self.allowed.add if allow else self.allowed.discard)(chat_id)

    def denied(self, chat_id: str) -> bool:
        return bool(self.chats.get(chat_id, {}).get("denied"))

    def listing(self) -> list[dict]:
        """For the card: waiting requests first, refused ones are left out."""
        return sorted(
            (
                {"id": chat, "name": e["name"], "username": e["username"],
                 "allowed": chat in self.allowed}
                for chat, e in self.chats.items()
                if chat in self.allowed or not e.get("denied")
            ),
            key=lambda row: row["allowed"],
        )


class Bot:
    def __init__(
        self,
        session,
        token: str,
        access: Access,
        add: Callable[[str, str], Awaitable[None]],
        listing: Callable[[], str],
        changed: Callable[[str | None], Awaitable[None]],
    ) -> None:
        self._session = session
        self._token = token
        self.access = access
        self._add = add
        self._listing = listing
        self._changed = changed  # called with the id of a new request

    async def reply_to(self, message: dict) -> str | None:
        """The answer to one incoming message, None to stay silent."""
        chat = message.get("chat") or {}
        if chat.get("type") != "private" or not message.get("text"):
            return None
        chat_id = str(chat.get("id"))
        person = " ".join(filter(None, (chat.get("first_name"), chat.get("last_name"))))
        is_new = chat_id not in self.access.chats
        if self.access.seen(chat_id, person or chat_id, chat.get("username") or ""):
            waiting = is_new and chat_id not in self.access.allowed
            await self._changed(chat_id if waiting else None)
        if chat_id not in self.access.allowed:
            if self.access.denied(chat_id):
                return None
            return "Запрос отправлен. Дождитесь разрешения в Home Assistant."
        words = message["text"].split()
        if words and words[0] == "/list":
            return self._listing()
        number = words[0].upper().replace("-", "") if words else ""
        if not _NUMBER.fullmatch(number):
            return HELP
        try:
            await self._add(number, " ".join(words[1:]))
        except Exception as err:  # the user must get an answer either way
            _LOGGER.warning("Telegram: посылка не добавлена: %s", err)
            return f"Не получилось добавить: {err}"
        return f"Добавил посылку {number}"

    async def send(self, chat_id: str, text: str) -> None:
        try:
            await call(self._session, self._token, "sendMessage",
                       {"chat_id": chat_id, "text": text[:4000]})
        except TelegramError as err:
            _LOGGER.warning("Telegram: сообщение не отправлено (%s)", err.code)

    async def broadcast(self, text: str) -> None:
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
                     "allowed_updates": ["message"]},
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
                message = update.get("message")
                if not message:
                    continue
                try:
                    if answer := await self.reply_to(message):
                        await self.send(str(message["chat"]["id"]), answer)
                except Exception:  # one odd message must not stop the bot
                    _LOGGER.exception("Telegram: сообщение не обработано")
