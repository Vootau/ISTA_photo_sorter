import csv
from datetime import datetime, time
from typing import List, Optional, Dict, Tuple
from pathlib import Path

from photo_sorter.core.models import SurveyObject
from photo_sorter.core.datetime_parser import parse_datetime
from photo_sorter.core.xlsx_parser import XLSXParser
from photo_sorter.utils.helpers import extract_times_from_string, normalize_object_name


class SurveyParser:
    """Парсер файлов обследования (CSV или XLSX)"""
    
    def __init__(self, filepath: str):
        self.filepath = Path(filepath)
        self._headers: List[str] = []
        self._has_header: bool = False
        self._main_date: Optional[datetime] = None
        self._main_name: Optional[str] = None
        
    def parse(self) -> Tuple[Optional[str], Optional[datetime], Dict[str, List[str]]]:
        """
        Парсит файл и возвращает:
            - main_name: общее название (из XLSX) или None
            - main_date: дата обследования (из XLSX) или None
            - objects_dict: {нормализованное_название: [время1, время2, ...]}
        """
        if self.filepath.suffix.lower() in ['.xlsx', '.xls']:
            return self._parse_xlsx()
        else:
            return self._parse_csv()
    
    def _parse_xlsx(self) -> Tuple[Optional[str], Optional[datetime], Dict[str, List[str]]]:
        """Парсит XLSX файл"""
        parser = XLSXParser(str(self.filepath))
        main_name, main_date, objects_dict = parser.parse()
        return main_name, main_date, objects_dict
    
    def _parse_csv(self) -> Tuple[Optional[str], Optional[datetime], Dict[str, List[str]]]:
        """Парсит CSV файл"""
        rows = self._read_csv()
        if not rows:
            return None, None, {}
        
        self._detect_header(rows[0])
        data_rows = rows[1:] if self._has_header and len(rows) > 1 else rows
        
        if not self._headers:
            self._headers = rows[0] if rows else []
        
        objects_dict = self._parse_rows(data_rows)
        
        return self._main_name, self._main_date, objects_dict
    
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
        
        name_keywords = ['название', 'name', 'объект', 'object', 'obj', 'элемент', 'item']
        for i, h in enumerate(header_lower):
            if any(k in h for k in name_keywords):
                name_idx = i
                break
        
        time_keywords = ['время', 'time', 'дата', 'date', 'datetime', 'timestamp']
        for i, h in enumerate(header_lower):
            if any(k in h for k in time_keywords):
                if start_idx is None:
                    start_idx = i
                else:
                    end_idx = i
                    break
        
        end_keywords = ['конец', 'end', 'окончание', 'finish', 'stop', 'до']
        for i, h in enumerate(header_lower):
            if any(k in h for k in end_keywords):
                end_idx = i
                break
        
        if name_idx is None:
            name_idx = 0
        if start_idx is None:
            start_idx = 1 if len(self._headers) > 1 else 0
            
        return name_idx, start_idx, end_idx
    
    def _parse_rows(self, rows: List[List[str]]) -> Dict[str, List[str]]:
        """
        Парсит строки данных из CSV
        Возвращает словарь: {название_объекта: [время1, время2, ...]}
        """
        name_idx, start_idx, end_idx = self._find_column_indices()
        objects_dict = {}
        
        # Пытаемся определить дату из первой строки
        if rows and start_idx is not None and start_idx < len(rows[0]):
            try:
                first_time = parse_datetime(rows[0][start_idx].strip())
                self._main_date = first_time
            except:
                self._main_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        for row in rows:
            if len(row) <= max(name_idx, start_idx, end_idx or 0):
                continue
            
            name = row[name_idx].strip()
            if not name:
                continue
            
            # Нормализуем название
            norm_name = normalize_object_name(name)
            if not norm_name:
                continue
            
            # Парсим время
            time_str = row[start_idx].strip() if start_idx < len(row) else ''
            if not time_str:
                continue
            
            # Извлекаем все времена
            times = extract_times_from_string(time_str)
            if not times:
                continue
            
            # Добавляем в словарь
            if norm_name in objects_dict:
                existing = set(objects_dict[norm_name])
                for t in times:
                    if t not in existing:
                        objects_dict[norm_name].append(t)
            else:
                objects_dict[norm_name] = times
        
        return objects_dict