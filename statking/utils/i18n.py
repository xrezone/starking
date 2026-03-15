"""
Модуль для интернационализации (i18n) – загрузка переводов и получение текста на нужном языке.
"""

import json
import logging
import os
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from db.models import User

logger = logging.getLogger(__name__)

# Глобальный кэш переводов: {language_code: {key: translation}}
_translations = {}

# Языки по умолчанию
DEFAULT_LANGUAGE = "en"

# Поддерживаемые языки (список можно расширить)
SUPPORTED_LANGUAGES = ["ru", "en", "uk", "ar", "de", "es", "fr", "it", "pt", "tr", "zh", "ja", "ko"]


def load_translations(locales_dir: str = "locales"):
    """Загружает все файлы переводов из папки locales."""
    global _translations
    if not os.path.exists(locales_dir):
        logger.warning(f"Locales directory '{locales_dir}' not found.")
        return

    for filename in os.listdir(locales_dir):
        if filename.endswith(".json"):
            lang = filename[:-5]  # отрезаем .json
            filepath = os.path.join(locales_dir, filename)
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    _translations[lang] = json.load(f)
                logger.info(f"Loaded translations for '{lang}'")
            except Exception as e:
                logger.error(f"Failed to load translations for '{lang}': {e}")

    if DEFAULT_LANGUAGE not in _translations:
        logger.warning(f"Default language '{DEFAULT_LANGUAGE}' translations not found.")


def get_text(lang: str, key: str, **kwargs) -> str:
    """
    Возвращает текст на заданном языке по ключу.
    Если язык не найден, используется DEFAULT_LANGUAGE.
    Если ключ не найден, возвращается сам ключ (для отладки).
    """
    translations = _translations.get(lang)
    if translations is None:
        translations = _translations.get(DEFAULT_LANGUAGE, {})
    text = translations.get(key, key)
    if kwargs:
        try:
            text = text.format(**kwargs)
        except KeyError as e:
            logger.error(f"Missing placeholder {e} in key '{key}' for lang '{lang}'")
    return text


async def get_user_language(session: AsyncSession, user_id: int) -> str:
    """Получает язык пользователя из БД."""
    stmt = select(User.language).where(User.telegram_id == user_id)
    result = await session.execute(stmt)
    lang = result.scalar_one_or_none()
    return lang or DEFAULT_LANGUAGE


def get_language_name(lang_code: str) -> str:
    """Возвращает название языка на этом же языке."""
    names = {
        "ru": "Русский",
        "en": "English",
        "uk": "Українська",
        "ar": "العربية",
        "de": "Deutsch",
        "es": "Español",
        "fr": "Français",
        "it": "Italiano",
        "pt": "Português",
        "tr": "Türkçe",
        "zh": "中文",
        "ja": "日本語",
        "ko": "한국어",
    }
    return names.get(lang_code, lang_code)


# Инициализация при импорте
load_translations()