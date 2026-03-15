"""
Загрузка конфигурации из переменных окружения с помощью Pydantic Settings.
"""

from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, field_validator
from dotenv import load_dotenv

load_dotenv()


class Settings(BaseSettings):
    """Настройки приложения."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )

    # Telegram
    BOT_TOKEN: str = Field(..., validation_alias="BOT_TOKEN")
    ADMIN_IDS: List[int] = Field(default=[], validation_alias="ADMIN_IDS")
    DEVELOPER_PASSWORD: str = Field(..., validation_alias="DEVELOPER_PASSWORD")

    # DeepSeek API (поддержка нескольких ключей)
    DEEPSEEK_API_KEY: str = Field(..., validation_alias="DEEPSEEK_API_KEY")
    DEEPSEEK_API_KEY_2: Optional[str] = Field(None, validation_alias="DEEPSEEK_API_KEY_2")
    DEEPSEEK_API_KEY_3: Optional[str] = Field(None, validation_alias="DEEPSEEK_API_KEY_3")
    DEEPSEEK_API_BASE: str = "https://api.deepseek.com/v1"
    DEEPSEEK_MODEL: str = "deepseek-reasoner"

    # База данных
    DATABASE_URL: str = Field("sqlite+aiosqlite:///bot.db", validation_alias="DATABASE_URL")

    # Redis (опционально)
    REDIS_URL: Optional[str] = Field(None, validation_alias="REDIS_URL")

    # Логирование
    LOG_LEVEL: str = Field("INFO", validation_alias="LOG_LEVEL")

    # Веб-интерфейс администратора
    ADMIN_USERNAME: str = Field("admin", validation_alias="ADMIN_USERNAME")
    ADMIN_PASSWORD: str = Field("admin", validation_alias="ADMIN_PASSWORD")
    WEB_HOST: str = Field("127.0.0.1", validation_alias="WEB_HOST")
    WEB_PORT: int = Field(8000, validation_alias="WEB_PORT")

    @field_validator("ADMIN_IDS", mode="before")
    @classmethod
    def parse_admin_ids(cls, v):
        """Преобразует входное значение в список целых чисел."""
        if v is None:
            return []
        if isinstance(v, int):
            return [v]
        if isinstance(v, str):
            v = v.strip().strip('"').strip("'")
            if not v:
                return []
            parts = [p.strip() for p in v.split(",") if p.strip()]
            result = []
            for part in parts:
                try:
                    result.append(int(part))
                except ValueError:
                    continue
            return result
        if isinstance(v, list):
            return [int(x) for x in v]
        return []


settings = Settings()