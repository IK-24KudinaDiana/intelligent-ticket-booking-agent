from __future__ import annotations

import asyncio

import logging

from aiogram import Bot

logger = logging.getLogger(__name__)
_DELETE_BATCH = 100
_cleanup_tasks: set[asyncio.Task] = set()
_EXPECTED_DELETE_ERRORS = (
    "message can't be deleted",
    "message to delete not found",
    "message identifier is not specified",
    "bad request: message can't be deleted for everyone",
)


def encode_message_ids(message_ids: list[int]) -> str:
    return ",".join(str(item) for item in message_ids if item)


def decode_message_ids(raw: str | None) -> list[int]:
    if not raw:
        return []

    result: list[int] = []

    for part in raw.split(","):
        part = part.strip()

        if part.isdigit():
            result.append(int(part))

    return result


def _is_expected_delete_error(error: Exception) -> bool:
    message = str(error).lower()
    return any(fragment in message for fragment in _EXPECTED_DELETE_ERRORS)


async def delete_messages(bot: Bot, chat_id: int, message_ids: list[int]) -> None:
    for message_id in message_ids:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=message_id)
        except Exception as error:
            if _is_expected_delete_error(error):
                logger.debug(
                    "Пропущено повідомлення %s у чаті %s: %s",
                    message_id,
                    chat_id,
                    error,
                )
            else:
                logger.debug("Не вдалося видалити повідомлення %s: %s", message_id, error)


async def _delete_batch(bot: Bot, chat_id: int, message_ids: list[int]) -> None:
    if not message_ids:
        return

    try:
        await bot.delete_messages(chat_id=chat_id, message_ids=message_ids)
        return
    except Exception as error:
        if not _is_expected_delete_error(error):
            logger.warning(
                "Пакетне видалення %s повідомлень у чаті %s не вдалось: %s",
                len(message_ids),
                chat_id,
                error,
            )

    await delete_messages(bot, chat_id, message_ids)


async def clear_chat_history(
    bot: Bot,
    chat_id: int,
    up_to_message_id: int,
    limit: int = 500,
) -> None:
    if up_to_message_id <= 0 or limit <= 0:
        return

    start_id = max(1, up_to_message_id - limit + 1)
    message_ids = list(range(start_id, up_to_message_id + 1))
    message_ids.reverse()
    batches = [
        message_ids[offset : offset + _DELETE_BATCH]
        for offset in range(0, len(message_ids), _DELETE_BATCH)
    ]

    for batch in batches:
        await _delete_batch(bot, chat_id, batch)
        await asyncio.sleep(0.05)


def schedule_chat_cleanup(
    bot: Bot,
    chat_id: int,
    up_to_message_id: int,
    limit: int = 500,
) -> None:
    task = asyncio.create_task(
        clear_chat_history(bot, chat_id, up_to_message_id, limit=limit)
    )
    _cleanup_tasks.add(task)

    def _log_cleanup_result(done: asyncio.Task) -> None:
        _cleanup_tasks.discard(done)

        try:
            done.result()
        except Exception as error:
            logger.warning("Очищення чату %s не завершилось: %s", chat_id, error)
    task.add_done_callback(_log_cleanup_result)
