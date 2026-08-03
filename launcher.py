#!/usr/bin/env python3
"""
Photo Sorter — локальный запуск через браузер
Автоматически находит свободный порт
"""
import sys
import webbrowser
import threading
import socket
import time
from pathlib import Path

# Добавляем пути
root_dir = Path(__file__).parent
sys.path.insert(0, str(root_dir))
sys.path.insert(0, str(root_dir / 'photo_sorter'))


def find_free_port(start_port=5000, max_attempts=100):
    """
    Находит свободный порт, начиная с start_port
    """
    for port in range(start_port, start_port + max_attempts):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(('127.0.0.1', port))
            sock.close()
            return port
        except OSError:
            continue
    raise RuntimeError(f"Не найден свободный порт в диапазоне {start_port}-{start_port + max_attempts}")


# Импортируем приложение
try:
    from photo_sorter.web.app import app
except ImportError as e:
    print(f"❌ Ошибка импорта: {e}")
    print("📁 Убедитесь, что photo_sorter/web/app.py существует")
    sys.exit(1)

# Переопределяем пути к шаблонам и статике
template_folder = root_dir / 'photo_sorter' / 'web' / 'templates'
static_folder = root_dir / 'photo_sorter' / 'web' / 'static'

if not template_folder.exists():
    print(f"❌ Папка с шаблонами не найдена: {template_folder}")
    sys.exit(1)

if not static_folder.exists():
    print(f"❌ Папка со статикой не найдена: {static_folder}")
    sys.exit(1)

app.template_folder = str(template_folder)
app.static_folder = str(static_folder)


def open_browser(port):
    """Открывает браузер после запуска сервера"""
    time.sleep(1.5)
    url = f'http://127.0.0.1:{port}'
    print(f"🌐 Открываем: {url}")
    webbrowser.open(url)


if __name__ == '__main__':
    # Находим свободный порт
    try:
        port = find_free_port()
    except RuntimeError as e:
        print(f"❌ {e}")
        sys.exit(1)

    print("=" * 50)
    print("📸 Photo Sorter")
    print("=" * 50)
    print(f"📁 Корень: {root_dir}")
    print(f"📁 Шаблоны: {app.template_folder}")
    print(f"📁 Статика: {app.static_folder}")
    print(f"🌐 Сервер: http://127.0.0.1:{port}")
    print("⏹️  Для остановки нажмите Ctrl+C")
    print("=" * 50)

    # Запускаем браузер в отдельном потоке
    threading.Thread(target=open_browser, args=(port,), daemon=True).start()

    # Запускаем Flask
    try:
        app.run(debug=False, host='127.0.0.1', port=port)
    except OSError as e:
        print(f"❌ Ошибка запуска сервера: {e}")
        print("💡 Попробуйте запустить с правами администратора")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n⏹️  Сервер остановлен")
        sys.exit(0)