"""Constants. No Home Assistant imports here so the logic stays testable."""

from enum import StrEnum

DOMAIN = "parcel_tracker"
EVENT_STATUS_CHANGED = f"{DOMAIN}_status_changed"

CONF_STUCK_DAYS = "stuck_days"
CONF_TG_TOKEN = "telegram_token"
CONF_TG_USERNAME = "telegram_username"
CONF_TG_ALLOWED = "telegram_allowed"
CONF_TG_MODE = "telegram_mode"  # "input" (default, the spec) or "full"
CONF_TG_NOTIFY = "telegram_notify"
TG_STORE = f"{DOMAIN}_telegram"  # chats that have written to the bot
CONF_ARCHIVE_DAYS = "archive_days"
DEFAULT_STUCK_DAYS = 14
DEFAULT_ARCHIVE_DAYS = 3

TICK_MINUTES = 15
# (base, jitter) in minutes between two polls of one parcel
INTERVAL_NORMAL = (180, 45)
INTERVAL_DELIVERY = (60, 15)

HEALTH_ERROR_HOURS = 24
MIN_REFRESH_MINUTES = 10  # "Обновить" is not a way to hammer a carrier
EVENTS_IN_ATTRIBUTES = 200


class Status(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    IN_TRANSIT = "in_transit"
    CUSTOMS = "customs"
    DELIVERY = "delivery"
    DELIVERED = "delivered"
    PROBLEM = "problem"


STATUS_RU = {
    Status.PENDING: "Ожидает",
    Status.ACCEPTED: "Принята",
    Status.IN_TRANSIT: "В пути",
    Status.CUSTOMS: "Таможня",
    Status.DELIVERY: "Доставка",
    Status.DELIVERED: "Получена",
    Status.PROBLEM: "Проблема",
}

PROGRESS = {
    Status.PENDING: 5,
    Status.ACCEPTED: 20,
    Status.IN_TRANSIT: 45,
    Status.CUSTOMS: 65,
    Status.DELIVERY: 85,
    Status.DELIVERED: 100,
    Status.PROBLEM: 100,
}
