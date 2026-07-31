import re
import os
from pathlib import Path
from datetime import time
from typing import Set, Optional, List

SUPPORTED_EXTENSIONS: Set[str] = {
    '.jpg', '.jpeg', '.tiff', '.tif', '.png', 
    '.webp', '.bmp', '.dng', '.cr2', '.nef', '.arw'
}

def sanitize_filename(name: str) -> str:
    """Очищает имя файла от недопустимых символов"""
    return re.sub(r'[\\/*?:"<>|]', '_', name).strip()

def is_image_file(filepath: str) -> bool:
    """Проверяет, является ли файл изображением"""
    ext = os.path.splitext(filepath)[1].lower()
    return ext in SUPPORTED_EXTENSIONS

def get_unique_filename(directory: str, base_name: str, ext: str) -> str:
    """Генерирует уникальное имя файла в директории"""
    dest_path = os.path.join(directory, f'{base_name}{ext}')
    counter = 1
    while os.path.exists(dest_path):
        dest_path = os.path.join(directory, f'{base_name}_{counter}{ext}')
        counter += 1
    return dest_path

def parse_time_only(time_str: str) -> Optional[time]:
    """
    Парсит строку как время (ЧЧ:ММ или ЧЧ:ММ:СС)
    Возвращает объект time или None
    """
    if not time_str:
        return None
    
    time_str = time_str.strip()
    
    if ':' not in time_str:
        return None
    
    try:
        parts = time_str.split(':')
        if len(parts) == 2:
            hour = int(parts[0])
            minute = int(parts[1])
            return time(hour=hour, minute=minute, second=0)
        elif len(parts) == 3:
            hour = int(parts[0])
            minute = int(parts[1])
            second = int(parts[2])
            return time(hour=hour, minute=minute, second=second)
    except (ValueError, TypeError):
        return None
    
    return None

def extract_times_from_string(text: str) -> List[str]:
    """
    Извлекает все времена из строки в формате ЧЧ:ММ или ЧЧ:ММ:СС
    Использует регулярное выражение для поиска всех паттернов времени.
    Поддерживает любые разделители: ; , / | пробел и т.д.
    
    Примеры:
        "11:50;11:53" -> ["11:50", "11:53"]
        "10:00, 10:30, 11:00" -> ["10:00", "10:30", "11:00"]
        "11:48 / 11:50" -> ["11:48", "11:50"]
        "11:50:23;11:52" -> ["11:50:23", "11:52"]
    
    Args:
        text: Строка с временами
    
    Returns:
        Список уникальных времён в формате ЧЧ:ММ (секунды отбрасываются)
    """
    if not text or not isinstance(text, str):
        return []
    
    # Ищем все паттерны ЧЧ:ММ или ЧЧ:ММ:СС
    # \b — граница слова, чтобы не захватывать части чисел
    pattern = r'\b(\d{1,2}:\d{2}(?::\d{2})?)\b'
    matches = re.findall(pattern, text.strip())
    
    if not matches:
        return []
    
    # Приводим к формату ЧЧ:ММ (секунды отбрасываем)
    result = []
    seen = set()
    for m in matches:
        # Обрезаем до ЧЧ:ММ
        parts = m.split(':')
        time_str = f"{parts[0]}:{parts[1]}"
        if time_str not in seen:
            seen.add(time_str)
            result.append(time_str)
    
    return result

def time_to_minutes(t: time) -> int:
    """
    Преобразует время в минуты с начала дня
    Используется для сравнения времени (ЧЧ:ММ)
    """
    return t.hour * 60 + t.minute

def minutes_to_time(minutes: int) -> time:
    """
    Преобразует минуты в объект time
    """
    hour = minutes // 60
    minute = minutes % 60
    return time(hour=hour, minute=minute, second=0)

def format_time_for_filename(t: time) -> str:
    """
    Форматирует время для имени файла: ЧЧ-ММ-СС
    Если секунды = 0, всё равно выводит ЧЧ-ММ-00
    """
    return t.strftime('%H-%M-%S')

def format_date_for_filename(dt) -> str:
    """
    Форматирует дату для имени файла: ГГГГ-ММ-ДД
    """
    from datetime import datetime
    if isinstance(dt, datetime):
        return dt.strftime('%Y-%m-%d')
    return str(dt)

def normalize_object_name(name: str) -> str:
    """
    Нормализует название объекта для использования в имени папки
    Удаляет пробелы в начале/конце, заменяет недопустимые символы
    """
    if not name:
        return None
    name = name.strip()
    return sanitize_filename(name)