"""
Middleware для блокировки запросов во время техобслуживания.
"""

from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery, TelegramObject
from typing import Callable, Dict, Any, Awaitable
from utils.cache import cache
from db.models import User, UserRole
import logging


class MaintenanceMiddleware(BaseMiddleware):
    """
    Если включён режим техобслуживания, все запросы от обычных пользователей
    отклоняются с соответствующим сообщением. Администраторы пропускаются.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        # Проверяем состояние техобслуживания
        maintenance = await cache.get_maintenance()
        if not maintenance:
            # Режим выключен — пропускаем
            return await handler(event, data)

        # Режим включён — проверяем, является ли пользователь администратором
        # Получаем сессию БД из data (должна быть от DBSessionMiddleware)
        session = data.get("session")
        if session and hasattr(event, "from_user") and event.from_user:
            user = await session.get(User, event.from_user.id)
            if user and user.role == UserRole.ADMIN:
                # Администратор пропускается
                return await handler(event, data)

        # Не админ — блокируем
        if isinstance(event, Message):
            await event.answer("🔧 Бот временно находится на техническом обслуживании. Попробуйте позже.")
        elif isinstance(event, CallbackQuery):
            await event.answer("🔧 Техобслуживание", show_alert=True)

        # Не вызываем handler