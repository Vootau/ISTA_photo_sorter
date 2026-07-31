from dataclasses import dataclass
from datetime import datetime, time
from typing import Optional, List, Dict, Any

@dataclass
class SurveyObject:
    """Объект из файла обследования"""
    name: str
    time_start: datetime
    time_end: Optional[datetime] = None
    
    def __post_init__(self):
        if self.time_end is None:
            self.time_end = self.time_start

@dataclass
class PhotoFile:
    """Информация о фотофайле"""
    path: str
    dt: datetime
    filename: str
    time_only: Optional[time] = None
   
    
    @property
    def extension(self) -> str:
        import os
        return os.path.splitext(self.path)[1].lower()

@dataclass
class SortJob:
    """Задача на сортировку"""
    job_id: str
    status: str = 'queued'
    total: int = 0
    processed: int = 0
    copied: int = 0
    error: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'status': self.status,
            'total': self.total,
            'processed': self.processed,
            'copied': self.copied,
            'error': self.error
        }

@dataclass
class SortConfig:
    """Конфигурация сортировки"""
    photo_folder: str
    save_path: str
    survey_path: str