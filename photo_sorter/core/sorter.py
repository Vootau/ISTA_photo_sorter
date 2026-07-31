import os
import threading
import uuid
from pathlib import Path
from datetime import datetime, time
from typing import Dict, Callable, Optional, List, Tuple

from photo_sorter.core.models import SortJob, SortConfig, SurveyObject
from photo_sorter.core.file_processor import FileProcessor
from photo_sorter.core.xlsx_parser import XLSXParser
from photo_sorter.core.survey_parser import SurveyParser
from photo_sorter.utils.helpers import (
    sanitize_filename, 
    normalize_object_name,
    format_time_for_filename,
    format_date_for_filename,
    parse_time_only,
    time_to_minutes,
    extract_times_from_string
)


class PhotoSorter:
    """Основной класс для сортировки фотографий"""
    
    def __init__(self, config: SortConfig):
        self.config = config
        self.job = SortJob(job_id=str(uuid.uuid4()))
        self._progress_callback: Optional[Callable] = None
        
        # Словари для отслеживания
        self._objects_dict: Dict[str, List[str]] = {}  # {объект: [время1, время2]}
        self._photos_dict: Dict[str, str] = {}         # {filename: EXIF-время_ЧЧ:ММ:СС}
        self._main_date: Optional[datetime] = None     # дата из таблицы
        self._main_name: Optional[str] = None          # общее название
        
        # Результаты
        self._processed_files: List[Dict[str, List[str]]] = []  # [{объект: [file1, file2]}]
        self._unprocessed_files: List[Dict[str, str]] = []      # [{filename: EXIF-время}]
        
    def set_progress_callback(self, callback: Callable) -> None:
        """Устанавливает callback для отслеживания прогресса"""
        self._progress_callback = callback
    
    def run(self) -> SortJob:
        """Запускает процесс сортировки"""
        try:
            self._update_status('scanning')
            
            # 1. Парсим файл обследования
            self._parse_survey_file()
            
            if not self._objects_dict:
                raise ValueError('Файл обследования не содержит данных')
            
            # 2. Сканируем фото
            self._scan_photos()
            
            if not self._photos_dict:
                raise ValueError('В указанной папке не найдено изображений')
            
            self.job.total = len(self._photos_dict)
            self._update_status('processing')
            
            # 3. Сортируем
            self._sort_photos()
            
            self.job.status = 'completed'
            self._update_progress()
            
        except Exception as e:
            self.job.status = 'error'
            self.job.error = str(e)
            self._update_progress()
        
        return self.job
    
    def _parse_survey_file(self) -> None:
        """Парсит файл обследования (XLSX или CSV)"""
        filepath = self.config.survey_path
        ext = os.path.splitext(filepath)[1].lower()
        
        if ext in ['.xlsx', '.xls']:
            parser = XLSXParser(filepath)
            main_name, main_date, objects_dict = parser.parse()
            self._main_name = main_name
            self._main_date = main_date
            self._objects_dict = objects_dict
            
            # Логируем предупреждения
            for warn in parser.get_warnings():
                print(f"[WARN] {warn}")
        
        else:
            # CSV — пока оставляем старую логику (будет адаптирована позже)
            parser = SurveyParser(filepath)
            objects = parser.parse()
            
            # Конвертируем в словарь
            self._objects_dict = {}
            for obj in objects:
                name = normalize_object_name(obj.name)
                if name:
                    time_str = obj.time_start.strftime('%H:%M')
                    if name in self._objects_dict:
                        if time_str not in self._objects_dict[name]:
                            self._objects_dict[name].append(time_str)
                    else:
                        self._objects_dict[name] = [time_str]
            
            if objects:
                self._main_date = objects[0].time_start
                self._main_name = "Объект"
    
    def _scan_photos(self) -> None:
        """Сканирует папку с фото, строит словарь {filename: EXIF-время}"""
        photo_folder = self.config.photo_folder
        photos = FileProcessor.scan_images(photo_folder)
        
        self._photos_dict = {}
        for photo in photos:
            if photo.time_only is not None:
                # Форматируем время как ЧЧ:ММ:СС
                time_str = photo.time_only.strftime('%H:%M:%S')
                self._photos_dict[photo.filename] = time_str
            else:
                # Нет EXIF — помечаем как unsorted
                self._photos_dict[photo.filename] = None
        
        # Обновляем прогресс
        self.job.total = len(self._photos_dict)
        self._update_progress()
    
    def _sort_photos(self) -> None:
        """Основная логика сортировки"""
        save_path = Path(self.config.save_path)
        save_path.mkdir(parents=True, exist_ok=True)
        
        # Папка для несортированных
        unsorted_folder = save_path / 'unsorted'
        unsorted_folder.mkdir(exist_ok=True)
        
        # Копируем словари для модификации
        objects_dict = dict(self._objects_dict)
        photos_dict = dict(self._photos_dict)
        
        # Счётчики
        copied_count = 0
        total_files = len(photos_dict)
        processed = 0
        
        # Проходим по каждому объекту
        for obj_name, times in objects_dict.items():
            # Нормализуем имя для папки
            folder_name = sanitize_filename(obj_name)
            obj_folder = save_path / folder_name
            obj_folder.mkdir(exist_ok=True)
            
            # Список файлов для этого объекта
            obj_files = []
            
            # Проходим по каждому времени для этого объекта
            for table_time in times:
                # Ищем файлы с таким временем
                matching_files = []
                
                for filename, exif_time in list(photos_dict.items()):
                    if exif_time is None:
                        continue
                    
                    # Обрезаем EXIF-время до ЧЧ:ММ для сравнения
                    exif_hhmm = exif_time[:5]  # "11:50:23" -> "11:50"
                    
                    if exif_hhmm == table_time:
                        matching_files.append((filename, exif_time))
                        # Удаляем из словаря, чтобы не обрабатывать повторно
                        del photos_dict[filename]
                
                # Копируем найденные файлы
                for filename, exif_time in matching_files:
                    # Ищем исходный файл
                    source_path = self._find_file_in_folder(filename)
                    if not source_path:
                        continue
                    
                    # Формируем имя файла
                    if self._main_date:
                        date_str = format_date_for_filename(self._main_date)
                    else:
                        date_str = datetime.now().strftime('%Y-%m-%d')
                    
                    time_for_name = exif_time.replace(':', '-')
                    base_name = f"{folder_name}_{date_str}_{time_for_name}"
                    ext = os.path.splitext(filename)[1].lower()
                    
                    # Проверяем уникальность имени (добавляем номер только при конфликте)
                    counter = 1
                    dest_path = os.path.join(str(obj_folder), f"{base_name}{ext}")
                    while os.path.exists(dest_path):
                        dest_path = os.path.join(str(obj_folder), f"{base_name}_{counter}{ext}")
                        counter += 1
                    
                    # Копируем
                    try:
                        shutil.copy2(source_path, dest_path)
                        obj_files.append(filename)
                        copied_count += 1
                    except Exception as e:
                        self.job.error = f'Ошибка копирования {filename}: {e}'
                    
                    processed += 1
                    self.job.processed = processed
                    self.job.copied = copied_count
                    self._update_progress()
            
            # Сохраняем результат для этого объекта
            if obj_files:
                self._processed_files.append({obj_name: obj_files})
        
        # Необработанные файлы — в unsorted
        for filename, exif_time in photos_dict.items():
            source_path = self._find_file_in_folder(filename)
            if source_path:
                try:
                    # Копируем без изменения имени
                    dest_path = unsorted_folder / filename
                    import shutil
                    shutil.copy2(source_path, dest_path)
                    self._unprocessed_files.append({filename: exif_time})
                except Exception as e:
                    print(f"Ошибка копирования {filename} в unsorted: {e}")
        
        # Финальный отчёт
        self.job.copied = copied_count
        self.job.processed = total_files
        
        # Логируем результат
        print(f"\n[RESULT] Скопировано: {copied_count} из {total_files}")
        print(f"[RESULT] Не сопоставлено: {len(photos_dict)}")
        
        if self._processed_files:
            print("[RESULT] Обработанные объекты:")
            for item in self._processed_files:
                for name, files in item.items():
                    print(f"  - {name}: {len(files)} файлов")
        
        if self._unprocessed_files:
            print("[RESULT] Необработанные файлы:")
            for item in self._unprocessed_files[:10]:
                for name, time in item.items():
                    print(f"  - {name} (EXIF: {time})")
    
    def _find_file_in_folder(self, filename: str) -> Optional[str]:
        """Ищет файл в папке с фото"""
        photo_folder = self.config.photo_folder
        for root, dirs, files in os.walk(photo_folder):
            if filename in files:
                return os.path.join(root, filename)
        return None
    
    def _update_status(self, status: str) -> None:
        """Обновляет статус задачи"""
        self.job.status = status
        self._update_progress()
    
    def _update_progress(self) -> None:
        """Отправляет обновление прогресса"""
        if self._progress_callback:
            self._progress_callback(self.job.to_dict())