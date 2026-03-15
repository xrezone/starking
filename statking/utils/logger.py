"""
Настройка логирования с ротацией файлов и выводом в консоль.
"""

import sys
import logging
from loguru import logger


class InterceptHandler(logging.Handler):
    """Перенаправляет стандартные логи в loguru."""

    def emit(self, record):
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        frame, depth = logging.currentframe(), 2
        while frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def setup_logger(level: str = "INFO"):
    """Конфигурирует loguru: вывод в консоль и файл с ротацией."""
    logger.remove()  # удаляем стандартный stderr handler

    # Консольный вывод (цветной)
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level=level,
        colorize=True,
    )

    # Файловый вывод с ротацией (10 MB, храним 5 файлов)
    logger.add(
        "logs/bot_{time:YYYY-MM-DD}.log",
        rotation="10 MB",
        retention=5,
        compression="zip",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level=level,
        enqueue=True,  # асинхронная запись
    )

    # Перенаправляем стандартное логирование (aiogram, sqlalchemy) в loguru
    logging.basicConfig(handlers=[InterceptHandler()], level=0, force=True)

    logger.info("Logging configured successfully.") 
