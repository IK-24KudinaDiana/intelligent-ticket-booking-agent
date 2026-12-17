import asyncio
import os
import logging
from aiogram import Bot, Dispatcher
from aiogram.types import ErrorEvent
from dotenv import load_dotenv
from app.database import init_db
from app.handlers import commands, callbacks, messages
from app.services.error_feedback import unexpected_error_message
from app.services.payment_timeout import expiry_loop
from app.keyboards import get_main_keyboard

logger = logging.getLogger(__name__)
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    logger.error("Не знайдено BOT_TOKEN у файлі .env")
    raise RuntimeError("Не знайдено BOT_TOKEN у файлі .env")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
dp.include_router(commands.router)
dp.include_router(callbacks.router)
dp.include_router(messages.router)


@dp.errors()
async def global_error_handler(event: ErrorEvent):
    logger.exception("Необроблена помилка бота: %s", event.exception)
    update = event.update

    try:
        if update.message:
            await update.message.answer(
                unexpected_error_message(),
                reply_markup=get_main_keyboard(),
            )
        elif update.callback_query and update.callback_query.message:
            await update.callback_query.message.answer(
                unexpected_error_message(),
                reply_markup=get_main_keyboard(),
            )
    except Exception:
        logger.exception("Не вдалося надіслати повідомлення про помилку")

    return True


async def main():
    init_db()
    print("База даних підключена!")
    sweeper = asyncio.create_task(expiry_loop(bot))
    print("Telegram-бот запущено!")

    try:
        await dp.start_polling(bot)
    finally:
        sweeper.cancel()

        try:
            await sweeper
        except asyncio.CancelledError:
            pass


if __name__ == "__main__":
    asyncio.run(main())
