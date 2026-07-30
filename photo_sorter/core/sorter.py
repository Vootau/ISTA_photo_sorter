import os
import threading
import uuid
from pathlib import Path
from datetime import datetime
from typing import Dict, Callable, Optional

from photo_sorter.core.models import SortJob, SortConfig, SurveyObject, PhotoFile
from photo_sorter.core.survey_parser import SurveyParser
from photo_sorter.core.file_processor import FileProcessor
from photo_sorter.utils.helpers import sanitize_filename


class PhotoSorter:
    """Основной класс для сортировки фотографий"""
    
    def __init__(self, config: SortConfig):
        self.config = config
        self.job = SortJob(job_id=str(uuid.uuid4()))
        self._progress_callback: Optional[Callable] = None
    
    def set_progress_callback(self, callback: Callable) -> None:
        """Устанавливает callback для отслеживания прогресса"""
        self._progress_callback = callback
    
    def run(self) -> SortJob:
        """Запускает процесс сортировки"""
        try:
            self._update_status('scanning')
            
            # Парсим файл обследования
            survey_objects = self._parse_survey()
            if not survey_objects:
                raise ValueError('Файл обследования не содержит данных')
            
            # Сканируем фото
            photos = FileProcessor.scan_images(self.config.photo_folder)
            if not photos:
                raise ValueError('В указанной папке не найдено изображений')
            
            self.job.total = len(photos)
            self._update_status('processing')
            
            # Сортируем фото
            self._sort_photos(photos, survey_objects)
            
            self.job.status = 'completed'
            self._update_progress()
            
        except Exception as e:
            self.job.status = 'error'
            self.job.error = str(e)
            self._update_progress()
        
        return self.job
    
    def _parse_survey(self) -> list:
        """Парсит файл обследования"""
        parser = SurveyParser(self.config.survey_path)
        return parser.parse()
    
    def _sort_photos(self, photos: list, survey_objects: list) -> None:
        """Сортирует фото по объектам"""
        save_path = Path(self.config.save_path)
        save_path.mkdir(parents=True, exist_ok=True)
        
        for photo in photos:
            matched_obj = self._find_matching_object(photo, survey_objects)
            
            if matched_obj is None:
                self.job.processed += 1
                self._update_progress()
                continue
            
            # Создаем папку для объекта
            obj_name = sanitize_filename(matched_obj.name)
            obj_folder = save_path / obj_name
            obj_folder.mkdir(exist_ok=True)
            
            # Генерируем имя файла
            dt_str = photo.dt.strftime('%Y-%m-%d_%H-%M-%S')
            base_name = f'{obj_name}_{dt_str}'
            ext = photo.extension
            
            # Копируем файл
            FileProcessor.copy_file(
                source=photo.path,
                dest_folder=str(obj_folder),
                base_name=base_name,
                ext=ext
            )
            
            self.job.copied += 1
            self.job.processed += 1
            self._update_progress()
    
    def _find_matching_object(self, photo: PhotoFile, survey_objects: list) -> Optional[SurveyObject]:
        """Находит объект, соответствующий фото по времени"""
        for obj in survey_objects:
            if obj.time_start <= photo.dt <= obj.time_end:
                return obj
        return None
    
    def _update_status(self, status: str) -> None:
        """Обновляет статус задачи"""
        self.job.status = status
        self._update_progress()
    
    def _update_progress(self) -> None:
        """Отправляет обновление прогресса"""
        if self._progress_callback:
            self._progress_callback(self.job.to_dict())