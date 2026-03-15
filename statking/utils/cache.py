"""
Модуль для работы с кэшем (Redis) с асинхронным интерфейсом.
"""

import json
import logging
from typing import Any, Optional, Union
from datetime import timedelta

try:
    from redis.asyncio import Redis, ConnectionPool
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logging.warning("redis.asyncio not installed, cache will use in-memory fallback.")

from config import settings


class Cache:
    """
    Асинхронный кэш с поддержкой Redis или in-memory хранилища.
    """

    def __init__(self, redis_url: Optional[str] = None, default_ttl: int = 3600):
        self.default_ttl = default_ttl
        self._redis: Optional[Redis] = None
        self._memory: dict = {}
        self._redis_url = redis_url or settings.REDIS_URL

    async def initialize(self):
        """Инициализирует подключение к Redis, если доступно."""
        if not REDIS_AVAILABLE or not self._redis_url:
            logging.info("Cache: using in-memory fallback (Redis not available or not configured).")
            return

        try:
            pool = ConnectionPool.from_url(self._redis_url, decode_responses=True)
            self._redis = Redis(connection_pool=pool)
            await self._redis.ping()
            logging.info("Cache: Redis connected successfully.")
        except Exception as e:
            logging.error(f"Cache: Redis connection failed: {e}. Falling back to in-memory.")
            self._redis = None

    async def close(self):
        """Закрывает соединение с Redis."""
        if self._redis:
            await self._redis.close()
            self._redis = None

    async def get(self, key: str) -> Optional[Any]:
        """Получает значение по ключу."""
        if self._redis:
            try:
                data = await self._redis.get(key)
                if data:
                    return json.loads(data)
                return None
            except Exception as e:
                logging.error(f"Cache redis get error: {e}")
                return None
        else:
            if key in self._memory:
                value, expiry = self._memory[key]
                if expiry is None or expiry > __import__('time').time():
                    return value
                else:
                    del self._memory[key]
            return None

    async def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[Union[int, timedelta]] = None
    ) -> bool:
        """Сохраняет значение по ключу с опциональным TTL."""
        if ttl is None:
            ttl = self.default_ttl
        elif isinstance(ttl, timedelta):
            ttl = int(ttl.total_seconds())

        try:
            data = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            logging.error(f"Cache: cannot serialize value for key {key}: {e}")
            return False

        if self._redis:
            try:
                if ttl:
                    await self._redis.setex(key, ttl, data)
                else:
                    await self._redis.set(key, data)
                return True
            except Exception as e:
                logging.error(f"Cache redis set error: {e}")
                return False
        else:
            expiry = (__import__('time').time() + ttl) if ttl else None
            self._memory[key] = (value, expiry)
            return True

    async def delete(self, key: str) -> bool:
        """Удаляет ключ из кэша."""
        if self._redis:
            try:
                await self._redis.delete(key)
                return True
            except Exception as e:
                logging.error(f"Cache redis delete error: {e}")
                return False
        else:
            self._memory.pop(key, None)
            return True

    async def exists(self, key: str) -> bool:
        """Проверяет существование ключа."""
        if self._redis:
            try:
                return await self._redis.exists(key) > 0
            except Exception as e:
                logging.error(f"Cache redis exists error: {e}")
                return False
        else:
            return key in self._memory

    async def clear(self) -> bool:
        """Очищает весь кэш (осторожно!)."""
        if self._redis:
            try:
                await self._redis.flushdb()
                return True
            except Exception as e:
                logging.error(f"Cache redis flush error: {e}")
                return False
        else:
            self._memory.clear()
            return True

    # Специальные методы для техобслуживания
    async def set_maintenance(self, enabled: bool) -> bool:
        """Устанавливает режим техобслуживания (без TTL)."""
        return await self.set("maintenance_mode", enabled, ttl=None)

    async def get_maintenance(self) -> bool:
        """Возвращает True, если режим техобслуживания включён."""
        val = await self.get("maintenance_mode")
        return bool(val)

    # Методы для сохранения последнего поиска пользователя
    async def set_last_search(self, user_id: int, search_data: dict, ttl: int = 86400) -> bool:
        """
        Сохраняет данные последнего поиска пользователя (TTL по умолчанию 24 часа).
        """
        key = f"last_search:{user_id}"
        return await self.set(key, search_data, ttl=ttl)

    async def get_last_search(self, user_id: int) -> Optional[dict]:
        """
        Возвращает данные последнего поиска пользователя, если они есть.
        """
        key = f"last_search:{user_id}"
        return await self.get(key)

    async def clear_last_search(self, user_id: int) -> bool:
        """
        Очищает сохранённые данные последнего поиска.
        """
        key = f"last_search:{user_id}"
        return await self.delete(key)


cache = Cache()

def make_cache_key(*parts, prefix: str = "ds") -> str:
    """Создаёт ключ для кэша из частей, разделённых двоеточием."""
    return f"{prefix}:" + ":".join(str(p) for p in parts)