"""
Клиент для DeepSeek API с поддержкой ротации ключей, обработкой ошибок и кэшированием.
"""

import asyncio
import logging
import hashlib
from typing import List, Optional, Dict, Any
from openai import AsyncOpenAI, APIConnectionError, RateLimitError, APIStatusError

from config import settings
from utils.cache import cache, make_cache_key


class DeepSeekClient:
    """
    Асинхронный клиент для работы с DeepSeek API.
    Поддерживает ротацию нескольких API-ключей для балансировки нагрузки.
    """

    def __init__(self):
        self.api_keys = self._collect_api_keys()
        self.current_key_index = 0
        self.base_url = settings.DEEPSEEK_API_BASE
        self.model = settings.DEEPSEEK_MODEL
        self._clients: Dict[str, AsyncOpenAI] = {}
        self._lock = asyncio.Lock()

    def _collect_api_keys(self) -> List[str]:
        """Собирает все доступные API-ключи из настроек."""
        keys = [settings.DEEPSEEK_API_KEY]
        if settings.DEEPSEEK_API_KEY_2:
            keys.append(settings.DEEPSEEK_API_KEY_2)
        if settings.DEEPSEEK_API_KEY_3:
            keys.append(settings.DEEPSEEK_API_KEY_3)
        return keys

    def _get_client(self, api_key: str) -> AsyncOpenAI:
        """Возвращает (или создаёт) клиента для указанного ключа."""
        if api_key not in self._clients:
            self._clients[api_key] = AsyncOpenAI(
                api_key=api_key,
                base_url=self.base_url,
                timeout=60.0,
                max_retries=2,
            )
        return self._clients[api_key]

    async def _rotate_key(self) -> str:
        """Переключает на следующий ключ (циклически)."""
        async with self._lock:
            self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
            return self.api_keys[self.current_key_index]

    def _generate_cache_key(self, prompt: str, system_prompt: Optional[str], temperature: float, max_tokens: int, enable_search: bool) -> str:
        """Генерирует уникальный ключ для кэша на основе параметров запроса."""
        content = f"{prompt}||{system_prompt}||{temperature}||{max_tokens}||{enable_search}"
        hash_obj = hashlib.sha256(content.encode())
        return make_cache_key("response", hash_obj.hexdigest())

    async def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 2000,
        enable_search: bool = False,
        use_cache: bool = True,
        **kwargs
    ) -> Optional[str]:
        """
        Отправляет запрос в DeepSeek и возвращает сгенерированный текст.
        Если use_cache=True, сначала проверяет кэш.
        В случае ошибки переключает ключ и повторяет попытку (до 3 раз).
        """
        # Проверка кэша
        if use_cache:
            cache_key = self._generate_cache_key(prompt, system_prompt, temperature, max_tokens, enable_search)
            cached = await cache.get(cache_key)
            if cached is not None:
                logging.debug(f"Cache hit for key {cache_key}")
                return cached

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        # Формируем extra_body для DeepSeek (веб-поиск)
        extra_body = {}
        if enable_search:
            extra_body["enable_web_search"] = True

        attempts = 0
        max_attempts = len(self.api_keys) * 2

        while attempts < max_attempts:
            current_key = self.api_keys[self.current_key_index]
            client = self._get_client(current_key)
            try:
                logging.debug(f"Sending request to DeepSeek with key index {self.current_key_index}, enable_search={enable_search}")
                response = await client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    extra_body=extra_body if extra_body else None,
                    **kwargs
                )
                result = response.choices[0].message.content

                # Сохраняем в кэш (TTL по умолчанию 1 час)
                if use_cache:
                    await cache.set(cache_key, result, ttl=3600)

                return result

            except (APIConnectionError, RateLimitError, APIStatusError) as e:
                logging.warning(f"DeepSeek API error with key index {self.current_key_index}: {e}")
                await self._rotate_key()
                attempts += 1
                if isinstance(e, RateLimitError):
                    await asyncio.sleep(2)
                continue

            except Exception as e:
                logging.error(f"Unexpected DeepSeek client error: {e}", exc_info=True)
                return None

        logging.error("All DeepSeek API keys failed after multiple attempts.")
        return None


deepseek_client = DeepSeekClient()