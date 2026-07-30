import re
import os
from pathlib import Path
from typing import Set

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