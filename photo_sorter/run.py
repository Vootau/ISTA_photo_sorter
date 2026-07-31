#!/usr/bin/env python3
"""
Точка входа для запуска Flask-приложения из папки photo_sorter
"""
import sys
from pathlib import Path

# Добавляем РОДИТЕЛЬСКУЮ папку (корень проекта) в PYTHONPATH
root_dir = Path(__file__).resolve().parent.parent  # Поднимаемся на уровень выше
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

# Теперь photo_sorter виден как модуль
from photo_sorter.web.app import app

if __name__ == '__main__':
    print("📸 Photo Sorter (новая версия) запущен!")
    print("🌐 Откройте: http://127.0.0.1:5001")
    app.run(debug=True, host='127.0.0.1', port=5001, use_reloader=False)