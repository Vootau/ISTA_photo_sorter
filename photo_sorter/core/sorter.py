import os
import shutil
import uuid
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, Callable, Optional, List, Any

from photo_sorter.core.models import SortJob, SortConfig
from photo_sorter.core.survey_parser import SurveyParser
from photo_sorter.utils.helpers import (
    sanitize_filename,
    normalize_object_name,
    is_image_file
)


class PhotoSorter:
    """Основной класс для сортировки фотографий"""
    
    def __init__(self, config: SortConfig):
        self.config = config
        self.job = SortJob(job_id=str(uuid.uuid4()))
        self._progress_callback: Optional[Callable] = None
        
        # Данные из DOCX
        self._main_name: Optional[str] = None
        self._main_date: Optional[str] = None
        self._mappings: List[Dict[str, Any]] = []
        
        # Индекс файлов в папке {имя_без_расширения: путь}
        self._file_index: Dict[str, str] = {}
        
        # Результаты
        self._processed_files: List[Dict[str, List[str]]] = []
        self._unprocessed_files: List[Dict[str, str]] = []
        self._not_found: List[Dict[str, str]] = []
        self._conflicts: List[Dict[str, str]] = []
        
    def set_progress_callback(self, callback: Callable) -> None:
        """Устанавливает callback для отслеживания прогресса"""
        self._progress_callback = callback
    
    def run(self) -> SortJob:
        """Запускает процесс сортировки"""
        try:
            self._update_status('scanning')
            
            # 1. Парсим DOCX
            self._parse_survey()
            
            if not self._mappings:
                raise ValueError('Файл обследования не содержит данных')
            
            # 2. Сканируем фото
            self._scan_photos()
            
            if not self._file_index:
                raise ValueError('В указанной папке не найдено изображений')
            
            # 3. Сортируем
            self._sort_photos()
            
            # 4. Сохраняем mapping.json
            self._save_mapping()
            
            self.job.status = 'completed'
            self._update_progress()
            
        except Exception as e:
            self.job.status = 'error'
            self.job.error = str(e)
            self._update_progress()
        
        return self.job
    
    def _parse_survey(self) -> None:
        """Парсит DOCX файл"""
        parser = SurveyParser(self.config.survey_path)
        main_name, main_date, mappings = parser.parse()
        
        self._main_name = main_name
        self._main_date = main_date
        self._mappings = mappings
        
        # Логируем предупреждения
        for warn in parser.get_warnings():
            print(f"[WARN] {warn}")
    
    def _scan_photos(self) -> None:
        """Сканирует папку с фото, строит индекс {имя_без_расширения: путь}"""
        photo_folder = self.config.photo_folder
        self._file_index = {}
        
        for root, dirs, files in os.walk(photo_folder):
            for f in files:
                filepath = os.path.join(root, f)
                if is_image_file(filepath):
                    # Индексируем без расширения и приводим к нижнему регистру
                    name_without_ext = os.path.splitext(f)[0].lower()
                    self._file_index[name_without_ext] = filepath
        
        self.job.total = len(self._file_index)
        self._update_progress()
    
    def _sort_photos(self) -> None:
        """Основная логика сортировки"""
        save_path = Path(self.config.save_path)
        save_path.mkdir(parents=True, exist_ok=True)
        
        # Создаём корневую папку с названием объекта
        root_folder = save_path / sanitize_filename(self._main_name or "Объект")
        root_folder.mkdir(exist_ok=True)
        
        # Создаём папку с датой
        date_folder = root_folder / (self._main_date or datetime.now().strftime('%Y-%m-%d'))
        date_folder.mkdir(exist_ok=True)
        
        # Счётчики
        copied_count = 0
        total_files = sum(len(m['source_files']) for m in self._mappings)
        processed = 0
        
        # Папка для несортированных
        unsorted_folder = save_path / 'unsorted'
        unsorted_folder.mkdir(exist_ok=True)
        
        # Проходим по каждому маппингу из DOCX
        for mapping in self._mappings:
            object_name = mapping['object']
            label = mapping['label']
            source_files = mapping['source_files']
            
            # Создаём папку объекта
            object_folder = date_folder / sanitize_filename(object_name)
            object_folder.mkdir(exist_ok=True)
            
            # Список скопированных файлов для этого объекта
            copied_for_object = []
            
            for source_name in source_files:
                # Ищем файл в индексе (без учёта регистра и расширения)
                source_key = source_name.lower()
                source_path = self._file_index.get(source_key)
                
                if not source_path:
                    self._not_found.append({
                        'original_name': source_name,
                        'object': object_name,
                        'label': label
                    })
                    processed += 1
                    self.job.processed = processed
                    self._update_progress()
                    continue
                
                # Определяем расширение исходного файла
                ext = os.path.splitext(source_path)[1].lower()
                
                # Формируем новое имя файла (label + расширение)
                new_filename = f"{sanitize_filename(label)}{ext}"
                
                # Проверяем конфликт имён в папке объекта
                dest_path = object_folder / new_filename
                counter = 1
                
                while dest_path.exists():
                    # Добавляем индекс
                    name_without_ext = sanitize_filename(label)
                    new_filename = f"{name_without_ext}_{counter}{ext}"
                    dest_path = object_folder / new_filename
                    counter += 1
                
                if counter > 1:
                    self._conflicts.append({
                        'original_name': source_name,
                        'new_name': new_filename,
                        'object': object_name,
                        'label': label,
                        'index': counter - 1
                    })
                
                # Копируем файл
                try:
                    shutil.copy2(source_path, dest_path)
                    copied_count += 1
                    copied_for_object.append(str(dest_path))
                except Exception as e:
                    self.job.error = f'Ошибка копирования {source_name}: {e}'
                
                processed += 1
                self.job.processed = processed
                self.job.copied = copied_count
                self._update_progress()
            
            # Сохраняем результат для объекта
            if copied_for_object:
                self._processed_files.append({
                    object_name: copied_for_object
                })
        
        # Несортированные файлы (есть в папке, но нет в DOCX)
        all_source_names = set()
        for m in self._mappings:
            all_source_names.update(name.lower() for name in m['source_files'])
        
        for name, path in self._file_index.items():
            if name not in all_source_names:
                try:
                    shutil.copy2(path, unsorted_folder / os.path.basename(path))
                    self._unprocessed_files.append({name: path})
                except Exception as e:
                    print(f"Ошибка копирования {name} в unsorted: {e}")
        
        # Финальный отчёт
        self.job.copied = copied_count
        self.job.processed = processed
        
        print(f"\n[RESULT] Скопировано: {copied_count} из {total_files}")
        print(f"[RESULT] Не найдено в папке: {len(self._not_found)}")
        print(f"[RESULT] Несортированных (нет в DOCX): {len(self._unprocessed_files)}")
        print(f"[RESULT] Конфликтов имён: {len(self._conflicts)}")
    
    def _save_mapping(self) -> None:
        """Сохраняет mapping.json в корневой папке"""
        save_path = Path(self.config.save_path)
        
        mapping_data = {
            'main_name': self._main_name,
            'date': self._main_date,
            'objects': self._processed_files,
            'unmapped': self._unprocessed_files,
            'not_found': self._not_found,
            'conflicts': self._conflicts,
            'statistics': {
                'total_files_in_survey': sum(len(m['source_files']) for m in self._mappings),
                'files_copied': self.job.copied,
                'files_not_found': len(self._not_found),
                'files_unmapped': len(self._unprocessed_files),
                'conflicts': len(self._conflicts),
                'objects_processed': len(self._processed_files)
            }
        }
        
        mapping_path = save_path / 'mapping.json'
        with open(mapping_path, 'w', encoding='utf-8') as f:
            json.dump(mapping_data, f, ensure_ascii=False, indent=2)
        
        print(f"[INFO] Mapping сохранён: {mapping_path}")
    
    def _update_status(self, status: str) -> None:
        """Обновляет статус задачи"""
        self.job.status = status
        self._update_progress()
    
    def _update_progress(self) -> None:
        """Отправляет обновление прогресса"""
        if self._progress_callback:
            self._progress_callback(self.job.to_dict())