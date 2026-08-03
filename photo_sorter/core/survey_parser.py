import csv
from datetime import datetime, time
from typing import List, Optional, Dict, Tuple
from pathlib import Path

from photo_sorter.core.models import SurveyObject
from photo_sorter.core.datetime_parser import parse_datetime
from photo_sorter.core.docx_parser import DOCXParser
from photo_sorter.utils.helpers import extract_times_from_string, normalize_object_name


class SurveyParser:
    """Парсер файлов обследования (DOCX или CSV)"""
    
    def __init__(self, filepath: str):
        self.filepath = Path(filepath)
        self._headers: List[str] = []
        self._has_header: bool = False
        self._main_date: Optional[str] = None
        self._main_name: Optional[str] = None
        self._warnings: List[str] = []  # <-- ДОБАВЛЕНО
        
    def parse(self) -> Tuple[Optional[str], Optional[str], List[Dict[str, any]]]:
        """
        Парсит файл и возвращает:
            - main_name: общее название (из DOCX) или None
            - main_date: дата обследования (из DOCX) или None
            - mappings: список словарей {object, label, source_files}
        """
        ext = self.filepath.suffix.lower()
        
        if ext == '.docx':
            return self._parse_docx()
        elif ext == '.csv':
            return self._parse_csv()
        else:
            raise ValueError(f"Неподдерживаемый формат: {ext}. Поддерживаются: .docx, .csv")
    
    def _parse_docx(self) -> Tuple[Optional[str], Optional[str], List[Dict[str, any]]]:
        """Парсит DOCX файл"""
        parser = DOCXParser(str(self.filepath))
        main_name, main_date, mappings = parser.parse()
        
        # Сохраняем предупреждения
        self._warnings = parser.get_warnings()
        
        # Логируем
        for warn in self._warnings:
            print(f"[WARN] {warn}")
        
        return main_name, main_date, mappings
    
    def _parse_csv(self) -> Tuple[Optional[str], Optional[str], List[Dict[str, any]]]:
        """Парсит CSV файл (старая логика, адаптирована под новый формат)"""
        rows = self._read_csv()
        if not rows:
            return None, None, []
        
        self._detect_header(rows[0])
        data_rows = rows[1:] if self._has_header and len(rows) > 1 else rows
        
        if not self._headers:
            self._headers = rows[0] if rows else []
        
        mappings = self._parse_csv_rows(data_rows)
        
        return self._main_name, self._main_date, mappings
    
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
                   'имя файла', 'file', 'filename', 'фото', 'label']
        combined = ' '.join(h.strip().lower() for h in row)
        return any(kw in combined for kw in keywords)
    
    def _find_csv_column_indices(self) -> tuple[Optional[int], Optional[int], Optional[int]]:
        """Находит индексы колонок с названием, именами файлов и подписью"""
        header_lower = [h.strip().lower() for h in self._headers]
        
        name_idx = None
        files_idx = None
        label_idx = None
        
        name_keywords = ['название', 'name', 'объект', 'object', 'obj']
        for i, h in enumerate(header_lower):
            if any(k in h for k in name_keywords):
                name_idx = i
                break
        
        files_keywords = ['имя файла', 'файл', 'file', 'filename']
        for i, h in enumerate(header_lower):
            if any(k in h for k in files_keywords):
                files_idx = i
                break
        
        label_keywords = ['наименование фото', 'фото', 'label', 'подпись']
        for i, h in enumerate(header_lower):
            if any(k in h for k in label_keywords):
                label_idx = i
                break
        
        if name_idx is None:
            name_idx = 0
        if files_idx is None:
            files_idx = 1 if len(self._headers) > 1 else 0
        if label_idx is None:
            label_idx = 2 if len(self._headers) > 2 else 1
            
        return name_idx, files_idx, label_idx
    
    def _parse_csv_rows(self, rows: List[List[str]]) -> List[Dict[str, any]]:
        """Парсит строки данных из CSV"""
        name_idx, files_idx, label_idx = self._find_csv_column_indices()
        mappings = []
        
        for row_idx, row in enumerate(rows, start=1):
            if len(row) <= max(name_idx, files_idx, label_idx):
                continue
            
            object_name = row[name_idx].strip() if name_idx < len(row) else ''
            if not object_name:
                continue
            
            norm_object = normalize_object_name(object_name)
            if not norm_object:
                continue
            
            files_text = row[files_idx].strip() if files_idx < len(row) else ''
            source_files = self._split_filenames(files_text)
            if not source_files:
                continue
            
            label = row[label_idx].strip() if label_idx < len(row) else ''
            label = normalize_object_name(label) or f"{norm_object}_без_названия"
            
            mappings.append({
                'object': norm_object,
                'label': label,
                'source_files': source_files
            })
        
        return mappings
    
    def _split_filenames(self, text: str) -> List[str]:
        """Разбивает строку с именами файлов на список"""
        if not text:
            return []
        
        import re
        parts = re.split(r'[;\t\n\r,]\s*|\s+', text)
        filenames = []
        
        for part in parts:
            part = part.strip()
            if not part:
                continue
            name_without_ext = re.sub(r'\.[^.]+$', '', part)
            if name_without_ext:
                filenames.append(name_without_ext)
        
        return filenames
    
    def get_warnings(self) -> List[str]:
        """Возвращает список предупреждений"""
        return self._warnings