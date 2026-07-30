import csv
from typing import List, Optional
from pathlib import Path

from photo_sorter.core.models import SurveyObject
from photo_sorter.core.datetime_parser import parse_datetime


class SurveyParser:
    """Парсер файлов обследования"""
    
    def __init__(self, filepath: str):
        self.filepath = Path(filepath)
        self._headers: List[str] = []
        self._has_header: bool = False
        
    def parse(self) -> List[SurveyObject]:
        """Парсит файл и возвращает список объектов"""
        rows = self._read_csv()
        if not rows:
            return []
        
        self._detect_header(rows[0])
        data_rows = rows[1:] if self._has_header and len(rows) > 1 else rows
        
        if not self._headers:
            self._headers = rows[0] if rows else []
        
        return self._parse_rows(data_rows)
    
    def _read_csv(self) -> List[List[str]]:
        """Читает CSV файл"""
        with open(self.filepath, 'r', encoding='utf-8-sig') as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample)
            except csv.Error:
                dialect = csv.excel
        
        with open(self.filepath, 'r', encoding='utf-8-sig') as f:
            reader = csv.reader(f, dialect)
            return list(reader)
    
    def _detect_header(self, header_row: List[str]) -> None:
        """Определяет, есть ли в файле заголовок"""
        self._headers = header_row
        self._has_header = self._has_header_keywords(header_row)
    
    def _has_header_keywords(self, row: List[str]) -> bool:
        """Проверяет наличие ключевых слов в заголовке"""
        keywords = ['название', 'name', 'объект', 'object', 'obj',
                   'время', 'time', 'дата', 'date', 'datetime', 'timestamp',
                   'конец', 'end', 'начало', 'start']
        combined = ' '.join(h.strip().lower() for h in row)
        return any(kw in combined for kw in keywords)
    
    def _find_column_indices(self) -> tuple[Optional[int], Optional[int], Optional[int]]:
        """Находит индексы колонок с названием, началом и концом"""
        header_lower = [h.strip().lower() for h in self._headers]
        
        name_idx = None
        start_idx = None
        end_idx = None
        
        # Поиск колонки с названием
        name_keywords = ['название', 'name', 'объект', 'object', 'obj', 'элемент', 'item']
        for i, h in enumerate(header_lower):
            if any(k in h for k in name_keywords):
                name_idx = i
                break
        
        # Поиск колонок с временем
        time_keywords = ['время', 'time', 'дата', 'date', 'datetime', 'timestamp']
        for i, h in enumerate(header_lower):
            if any(k in h for k in time_keywords):
                if start_idx is None:
                    start_idx = i
                else:
                    end_idx = i
                    break
        
        # Поиск колонки с окончанием
        end_keywords = ['конец', 'end', 'окончание', 'finish', 'stop', 'до']
        for i, h in enumerate(header_lower):
            if any(k in h for k in end_keywords):
                end_idx = i
                break
        
        # Значения по умолчанию
        if name_idx is None:
            name_idx = 0
        if start_idx is None:
            start_idx = 1 if len(self._headers) > 1 else 0
            
        return name_idx, start_idx, end_idx
    
    def _parse_rows(self, rows: List[List[str]]) -> List[SurveyObject]:
        """Парсит строки данных"""
        name_idx, start_idx, end_idx = self._find_column_indices()
        objects = []
        
        for row in rows:
            if len(row) <= max(name_idx, start_idx, end_idx or 0):
                continue
            
            name = row[name_idx].strip()
            if not name:
                continue
            
            try:
                dt_start = parse_datetime(row[start_idx].strip())
            except Exception:
                continue
            
            dt_end = None
            if end_idx is not None and end_idx < len(row):
                try:
                    dt_end = parse_datetime(row[end_idx].strip())
                except Exception:
                    dt_end = dt_start
            
            objects.append(SurveyObject(name=name, time_start=dt_start, time_end=dt_end or dt_start))
        
        return objects