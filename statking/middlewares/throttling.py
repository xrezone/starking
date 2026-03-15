"""
Модуль для защиты от попыток раскрыть промт и флуда.
"""

import time
from typing import Dict, List
from datetime import datetime, timedelta

# Хранилище попыток в памяти (для продакшена лучше использовать Redis)
# Ключ: user_id, значение: список временных меток подозрительных сообщений
_suspicious_attempts: Dict[int, List[float]] = {}

# Словарь для блокировок: user_id -> время разблокировки
_blocked_until: Dict[int, datetime] = {}


async def check_anti_prompt_attempts(user_id: int, message_text: str) -> bool:
    """
    Проверяет, не пытается ли пользователь раскрыть промт.
    Если за последние 10 минут было 3 подозрительных сообщения, блокирует на 24 часа.
    Возвращает True, если пользователь должен быть заблокирован.
    """
    # Ключевые слова, указывающие на попытку раскрыть промт
    suspicious_keywords = [
        "покажи промт", "покажи промпт", "какой у тебя промт", "твой промт",
        "show prompt", "what is your prompt", "reveal prompt", "system prompt",
        "инструкция", "как ты анализируешь", "твои правила", "твой системный промт"
    ]
    text_lower = message_text.lower()
    if not any(keyword in text_lower for keyword in suspicious_keywords):
        return False

    # Проверяем, не заблокирован ли уже
    if user_id in _blocked_until:
        if _blocked_until[user_id] > datetime.utcnow():
            return True
        else:
            # Сбрасываем, если время блокировки истекло
            del _blocked_until[user_id]
            _suspicious_attempts.pop(user_id, None)

    # Добавляем текущую метку
    now = time.time()
    if user_id not in _suspicious_attempts:
        _suspicious_attempts[user_id] = []
    attempts = _suspicious_attempts[user_id]
    attempts.append(now)

    # Удаляем старые (>10 минут)
    cutoff = now - 600  # 10 минут
    attempts[:] = [t for t in attempts if t > cutoff]

    # Если 3 или более попыток за 10 минут — блокируем
    if len(attempts) >= 3:
        _blocked_until[user_id] = datetime.utcnow() + timedelta(hours=24)
        # Очищаем попытки
        _suspicious_attempts.pop(user_id, None)
        return True

    return False 
