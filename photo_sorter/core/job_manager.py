from typing import Dict, Optional
import threading

from photo_sorter.core.models import SortJob, SortConfig
from photo_sorter.core.sorter import PhotoSorter


class JobManager:
    """Менеджер задач сортировки"""
    
    def __init__(self):
        self._jobs: Dict[str, SortJob] = {}
    
    def create_job(self, config: SortConfig) -> str:
        """Создает новую задачу"""
        sorter = PhotoSorter(config)
        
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
        """Получает статус задачи"""
        job = self._jobs.get(job_id)
        if job:
            return job.to_dict()
        return None