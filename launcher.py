#!/usr/bin/env python3
"""
Photo Sorter — локальный запуск через браузер
"""
import sys
import webbrowser
import threading
from pathlib import Path

# Добавляем текущую папку в PYTHONPATH
sys.path.insert(0, str(Path(__file__).parent))

from photo_sorter.web.app import app


def open_browser():
    """Открывает браузер после запуска сервера"""
    webbrowser.open('http://127.0.0.1:5000')


if __name__ == '__main__':
    print("=" * 50)
    print("📸 Photo Sorter")
    print("=" * 50)
    print("🌐 Сервер запущен: http://127.0.0.1:5000")
    print("🔄 Открывается браузер...")
    print("⏹️  Для остановки нажмите Ctrl+C")
    print("=" * 50)
    
    # Открываем браузер через 0.5 секунды
    threading.Timer(0.5, open_browser).start()
    
    # Запускаем Flask
    app.run(debug=False, host='127.0.0.1', port=5000)