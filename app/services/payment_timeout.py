from __future__ import annotations
import asyncio
import logging
from datetime import datetime, timedelta
from aiogram import Bot
from app.database import expire_due_reservations
from app.database_models import ExpiredReservation

logger = logging.getLogger(__name__)
PAYMENT_TIMEOUT_SECONDS = 5 * 60
SWEEP_INTERVAL_SECONDS = 10
_tasks: dict[int, asyncio.Task] = {}


def reservation_expires_at() -> str:
    return (datetime.now() + timedelta(seconds=PAYMENT_TIMEOUT_SECONDS)).isoformat(
        timespec="seconds"
    )


def cancel_payment_timer(order_id: int) -> None:
    task = _tasks.pop(order_id, None)

    if task and not task.done():
        task.cancel()


async def notify_expired(bot: Bot, expired: list[ExpiredReservation]) -> None:
    for item in expired:
        if not item.chat_id:
            continue

        try:
            await bot.send_message(
                item.chat_id,
                f"Резерв за замовленням №{item.order_id} закінчився. "
                "Місце знову вільне, оберіть рейс ще раз.",
            )
        except Exception as error:
            logger.debug(
                "Не вдалося надіслати повідомлення про прострочення: %s",
                error,
            )


def schedule_payment_timeout(
    bot: Bot,
    chat_id: int,
    user_id: int,
    order_id: int,
    expires_at: str | None = None,
) -> None:
    _ = (chat_id, user_id)
    cancel_payment_timer(order_id)

    if expires_at:
        delay = max(
            (
                datetime.fromisoformat(expires_at) - datetime.now()
            ).total_seconds(),
            0,
        )
    else:
        delay = float(PAYMENT_TIMEOUT_SECONDS)

    async def _run() -> None:
        try:
            await asyncio.sleep(delay)
            expired = [
                item
                for item in expire_due_reservations()
                if item.order_id == order_id
            ]
            await notify_expired(bot, expired)
        except asyncio.CancelledError:
            return
        finally:
            _tasks.pop(order_id, None)
    _tasks[order_id] = asyncio.create_task(_run())


async def expiry_loop(bot: Bot) -> None:
    while True:
        try:
            expired = expire_due_reservations()
            await notify_expired(bot, expired)
        except Exception:
            logger.exception("Не вдалося перевірити прострочені резерви")

        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
