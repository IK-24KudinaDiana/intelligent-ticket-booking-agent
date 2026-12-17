import asyncio
import logging

from app.bot import main as bot_main

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def main():
    logger.info("Запуск Intelligent Ticket Booking Agent...")

    try:
        asyncio.run(bot_main())
    except Exception as e:
        logger.error(f"Критична помилка при запуску бота: {e}", exc_info=True)


if __name__ == "__main__":
    main()
