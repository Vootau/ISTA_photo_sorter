from typing import Dict, Optional
import threading

from photo_sorter.core.models import SortJob, SortConfig
from photo_sorter.core.sorter import PhotoSorter


class JobManager:
    """Менеджер задач сортировки"""
    
    def __init__(self):
        self._jobs: Dict[str, SortJob] = {}
        self._sorter_instances: Dict[str, PhotoSorter] = {}
        
    def create_job(self, config: SortConfig) -> str:
        """Создает новую задачу"""
        sorter = PhotoSorter(config)
        self._sorter_instances[sorter.job.job_id] = sorter
        
        def on_progress(data):
            self._jobs[sorter.job.job_id] = sorter.job
        
        sorter.set_progress_callback(on_progress)
        
        # Запускаем в отдельном потоке
        thread = threading.Thread(
            target=sorter.run,
            daemon=True
        )
        thread.start()
        
        self._jobs[sorter.job.job_id] = sorter.job
        return sorter.job.job_id
    
    def get_job(self, job_id: str) -> Optional[SortJob]:
        """Получает задачу по ID"""
        return self._jobs.get(job_id)
    
    def get_job_status(self, job_id: str) -> Optional[dict]:
        """Получает статус задачи с дополнительной информацией"""
        job = self._jobs.get(job_id)
        if not job:
            return None
        
        data = job.to_dict()
        
        # Добавляем информацию о результатах сортировки
        sorter = self._sorter_instances.get(job_id)
        if sorter:
            # Добавляем processed_files и unprocessed_files, если они есть
            if hasattr(sorter, '_processed_files') and sorter._processed_files:
                data['processed_files'] = sorter._processed_files
            if hasattr(sorter, '_unprocessed_files') and sorter._unprocessed_files:
                data['unprocessed_files'] = sorter._unprocessed_files[:10]  # первые 10
        
        return data