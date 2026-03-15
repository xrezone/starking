"""
Скрипт для запуска веб-интерфейса администратора.
Использует uvicorn для запуска FastAPI приложения.
"""

import uvicorn
import os
from dotenv import load_dotenv

# Загружаем переменные окружения из .env
load_dotenv()

if __name__ == "__main__":
    # Порт можно задать через переменную окружения или использовать 8000 по умолчанию
    port = int(os.getenv("WEB_PORT", 8000))
    host = os.getenv("WEB_HOST", "127.0.0.1")

    print(f"Запуск веб-интерфейса администратора на http://{host}:{port}")
    uvicorn.run(
        "web.app:app",
        host=host,
        port=port,
        reload=True,  # авто-перезагрузка при изменении кода (удобно для разработки)
        log_level="info"
    ) 
