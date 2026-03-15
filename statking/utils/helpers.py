"""
Вспомогательные функции.
"""

import hashlib
import random
import string
from typing import Dict, Any


def generate_referral_code(telegram_id: int, length: int = 8) -> str:
    seed = str(telegram_id) + str(random.getrandbits(32))
    hash_obj = hashlib.sha256(seed.encode())
    return hash_obj.hexdigest()[:length]


def split_text(text: str, max_len: int = 4096) -> list[str]:
    """
    Разбивает длинный текст на части для отправки в Telegram.
    """
    return [text[i:i + max_len] for i in range(0, len(text), max_len)]


def format_html_response(response: str, match_data: Dict[str, Any]) -> str:
    """
    Оборачивает ответ нейросети в готовый HTML-шаблон с визуализацией.
    Пока просто возвращает исходный ответ, но можно расширить.
    """
    # Здесь можно создать красивый HTML с карточками команд, счётом и т.д.
    # Пока просто возвращаем ответ как есть.
    return response