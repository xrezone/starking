"""
Модуль для работы с настройками из БД.
"""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from db.models import Setting


async def get_setting(session: AsyncSession, key: str, default: str = "") -> str:
    """Получает значение настройки по ключу."""
    stmt = select(Setting).where(Setting.key == key)
    result = await session.execute(stmt)
    setting = result.scalar_one_or_none()
    if setting:
        return setting.value
    return default


async def set_setting(session: AsyncSession, key: str, value: str, description: str = "") -> Setting:
    """Устанавливает значение настройки."""
    stmt = select(Setting).where(Setting.key == key)
    result = await session.execute(stmt)
    setting = result.scalar_one_or_none()
    if setting:
        setting.value = value
        setting.description = description or setting.description
    else:
        setting = Setting(key=key, value=value, description=description)
        session.add(setting)
    await session.commit()
    return setting