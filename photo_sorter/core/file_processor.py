import os
import shutil
from datetime import datetime, time
from pathlib import Path
from typing import List, Optional

from PIL import Image
from PIL.ExifTags import TAGS

from photo_sorter.core.models import PhotoFile
from photo_sorter.utils.helpers import is_image_file, get_unique_filename


class FileProcessor:
    """Обработчик файлов изображений"""
    
    @staticmethod
    def get_exif_time(filepath: str) -> Optional[time]:
        """
        Извлекает ТОЛЬКО время из EXIF метаданных (игнорируя дату)
        Возвращает объект time или None
        """
        try:
            img = Image.open(filepath)
            exif_data = img._getexif()
            if exif_data:
                # Сначала ищем DateTimeOriginal
                for tag_id, value in exif_data.items():
                    tag_name = TAGS.get(tag_id, tag_id)
                    if tag_name == 'DateTimeOriginal':
                        dt = datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
                        return dt.time()
                
                # Затем ищем DateTime
                for tag_id, value in exif_data.items():
                    tag_name = TAGS.get(tag_id, tag_id)
                    if tag_name == 'DateTime':
                        dt = datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
                        return dt.time()
        except Exception:
            return None
        return None
    
    @staticmethod
    def get_file_datetime(filepath: str) -> datetime:
        """Получает дату/время из файловой системы"""
        ts = os.path.getmtime(filepath)
        return datetime.fromtimestamp(ts)
    
    @staticmethod
    def get_photo_dt(filepath: str) -> datetime:
        """Получает дату/время фото (сначала EXIF, затем файл)"""
        try:
            img = Image.open(filepath)
            exif_data = img._getexif()
            if exif_data:
                for tag_id, value in exif_data.items():
                    tag_name = TAGS.get(tag_id, tag_id)
                    if tag_name == 'DateTimeOriginal':
                        return datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
                    if tag_name == 'DateTime':
                        return datetime.strptime(value, '%Y:%m:%d %H:%M:%S')
        except Exception:
            pass
        return datetime.fromtimestamp(os.path.getmtime(filepath))
    
    @staticmethod
    def scan_images(folder: str) -> List[PhotoFile]:
        """Сканирует папку и возвращает список фотофайлов с временем"""
        image_files = []
        for root, dirs, files in os.walk(folder):
            for f in files:
                filepath = os.path.join(root, f)
                if is_image_file(filepath):
                    dt = FileProcessor.get_photo_dt(filepath)
                    time_only = FileProcessor.get_exif_time(filepath)
                    image_files.append(PhotoFile(
                        path=filepath,
                        dt=dt,
                        time_only=time_only,
                        filename=f
                    ))
        return image_files
    
    @staticmethod
    def copy_file(
        source: str, 
        dest_folder: str, 
        base_name: str,
        ext: str
    ) -> str:
        """Копирует файл с уникальным именем"""
        os.makedirs(dest_folder, exist_ok=True)
        dest_path = get_unique_filename(dest_folder, base_name, ext)
        shutil.copy2(source, dest_path)
        return dest_path