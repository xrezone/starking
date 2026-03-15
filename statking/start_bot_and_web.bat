@echo off
title SportBot Launcher
echo Запуск бота и веб-интерфейса...
start "Bot" cmd /k python main.py
start "Web" cmd /k python run_web.py
echo Оба процесса запущены. Закройте окна для остановки.