"""
Точка входа в приложение.
Настраивает логирование, подключает middleware, регистрирует роутеры и запускает бота.
"""

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from config import settings
from middlewares.db import DBSessionMiddleware
from middlewares.maintenance import MaintenanceMiddleware
from utils.logger import setup_logger
from utils.cache import cache
from db.base import async_session, engine
from handlers import (
    start,
    sport,
    search,
    profile,
    admin,
    subscription,
    finance,
    purchase,
)


async def on_startup() -> None:
    """Действия при старте бота: инициализация БД, кэша и пр."""
    from db.base import Base
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logging.info("Database tables created (if not exist).")

    await cache.initialize()
    logging.info("Cache initialized.")


async def on_shutdown() -> None:
    """Действия при остановке бота."""
    await engine.dispose()
    await cache.close()
    logging.info("Engine and cache disposed.")


async def main() -> None:
    """Главная корутина запуска бота."""
    setup_logger(settings.LOG_LEVEL)
    logging.info("Starting bot...")

    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )
    dp = Dispatcher(storage=MemoryStorage())

    # Регистрация middleware
    dp.update.middleware(DBSessionMiddleware(session_pool=async_session))
    dp.update.middleware(MaintenanceMiddleware())

    # Регистрация роутеров
    dp.include_router(start.router)
    dp.include_router(sport.router)
    dp.include_router(search.router)
    dp.include_router(profile.router)
    dp.include_router(admin.router)
    dp.include_router(subscription.router)
    dp.include_router(finance.router)
    dp.include_router(purchase.router)

    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        logging.info("Bot stopped.")


if __name__ == "__main__":
    asyncio.run(main())