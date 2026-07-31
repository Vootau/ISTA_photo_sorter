import csv
from datetime import datetime, time
from typing import List, Optional
from pathlib import Path

from photo_sorter.core.models import SurveyObject
from photo_sorter.core.datetime_parser import parse_datetime
from photo_sorter.core.xlsx_parser import XLSXParser


class SurveyParser:
    """Парсер файлов обследования (CSV или XLSX)"""
    
    def __init__(self, filepath: str):
        self.filepath = Path(filepath)
        self._headers: List[str] = []
        self._has_header: bool = False
        self._table_date: Optional[datetime] = None   # ← НОВОЕ: дата из таблицы
        
    def parse(self) -> List[SurveyObject]:
        """Парсит файл и возвращает список объектов"""
        if self.filepath.suffix.lower() in ['.xlsx', '.xls']:
            return self._parse_xlsx()
        else:
            return self._parse_csv()
    
    def _parse_xlsx(self) -> List[SurveyObject]:
        """Парсит XLSX файл"""
        parser = XLSXParser(str(self.filepath))
        objects = parser.parse()
        if objects:
            self._table_date = objects[0].time_start
        return objects
    
    def _parse_csv(self) -> List[SurveyObject]:
        """Парсит CSV файл"""
        rows = self._read_csv()
        if not rows:
            return []
        
        self._detect_header(rows[0])
        data_rows = rows[1:] if self._has_header and len(rows) > 1 else rows
        
        if not self._headers:
            self._headers = rows[0] if rows else []
        
        objects = self._parse_rows(data_rows)
        
        if objects:
            self._table_date = objects[0].time_start
        
        return objects
    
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
    
    def _parse_rows(self, rows: List[List[str]]) -> List[SurveyObject]:
        """
        Парсит строки данных из CSV
        Время читается как ЧЧ:ММ или ЧЧ:ММ:СС, склеивается с датой
        Интервалы: время из текущей строки → время из следующей
        """
        name_idx, start_idx, end_idx = self._find_column_indices()
        
        # Сначала собираем строки с временем (как time)
        parsed_rows = []
        for row in rows:
            if len(row) <= max(name_idx, start_idx, end_idx or 0):
                continue
            
            name = row[name_idx].strip()
            if not name:
                continue
            
            # Парсим время начала
            time_str = row[start_idx].strip()
            if not time_str:
                continue
            
            try:
                # Парсим только время (ЧЧ:ММ или ЧЧ:ММ:СС)
                if ':' in time_str:
                    parts = time_str.split(':')
                    hour = int(parts[0])
                    minute = int(parts[1]) if len(parts) > 1 else 0
                    second = int(parts[2]) if len(parts) > 2 else 0
                    parsed_time = time(hour=hour, minute=minute, second=second)
                else:
                    # Если не похоже на время — пробуем полный парсинг
                    dt = parse_datetime(time_str)
                    parsed_time = dt.time()
            except Exception:
                continue
            
            parsed_rows.append({
                'name': name,
                'time': parsed_time,
                'row': row
            })
        
        if not parsed_rows:
            return []
        
        # Определяем дату (берём из первого объекта или текущую)
        if self._table_date is None:
            # Пробуем извлечь дату из первой строки (если там полная дата)
            try:
                first_time = parse_datetime(rows[0][start_idx].strip())
                self._table_date = first_time
            except:
                self._table_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        main_date = self._table_date
        
        # Формируем объекты с интервалами
        objects = []
        for i, row in enumerate(parsed_rows):
            # Время начала = дата + время из текущей строки
            start_dt = datetime.combine(main_date.date(), row['time'])
            
            # Время окончания = дата + время из следующей строки
            if i + 1 < len(parsed_rows):
                end_dt = datetime.combine(main_date.date(), parsed_rows[i + 1]['time'])
            else:
                end_dt = start_dt.replace(hour=23, minute=59, second=59)
            
            objects.append(SurveyObject(
                name=row['name'],
                time_start=start_dt,
                time_end=end_dt
            ))
        
        return objects