import logging

from aiogram import Bot

from app.config import settings

logger = logging.getLogger("booking.notify")

_bot: Bot | None = None


def _get_bot() -> Bot | None:
    global _bot
    if not settings.BOT_TOKEN:
        return None
    if _bot is None:
        _bot = Bot(token=settings.BOT_TOKEN)
    return _bot


async def send_message(chat_id: str, text: str) -> bool:
    """Send a Telegram message. No-op (returns False) if BOT_TOKEN is empty.

    Errors are logged and never propagate to the caller.
    """
    bot = _get_bot()
    if bot is None:
        return False
    try:
        await bot.send_message(chat_id=int(chat_id), text=text)
        return True
    except Exception:  # noqa: BLE001 - Telegram must never break the API
        logger.exception("Failed to send Telegram message to %s", chat_id)
        return False


async def notify_master_new_booking(
    chat_id: str | None, client_name: str, start_at_iso: str
) -> None:
    if not chat_id:
        return
    await send_message(chat_id, f"Новая бронь: {client_name} на {start_at_iso}")


async def notify_booking_reminder(
    master_chat_id: str | None,
    client_contact: str,
    client_name: str,
    start_at_iso: str,
) -> None:
    text = f"Напоминание: запись на {start_at_iso}"
    if master_chat_id:
        await send_message(master_chat_id, f"Напоминание мастеру — {text}")
    if client_contact.startswith("@"):
        await send_message(client_contact, f"{client_name}, {text}")
