"""
Middleware для внедрения сессии БД в каждый апдейт.
"""

import logging
from typing import Callable, Dict, Any, Awaitable
from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession


class DBSessionMiddleware(BaseMiddleware):
    """
    Middleware, которое открывает сессию БД перед обработкой апдейта
    и закрывает её после. Сессия доступна в data['session'].
    """

    def __init__(self, session_pool: async_sessionmaker[AsyncSession]):
        self.session_pool = session_pool

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        async with self.session_pool() as session:
            data["session"] = session
            try:
                return await handler(event, data)
            except Exception as e:
                logging.error(f"Database error in middleware: {e}", exc_info=True)
                await session.rollback()
                raise  # пробрасываем дальше, бот не упадёт благодаря глобальным обработчикам
            finally:
                await session.close() 
