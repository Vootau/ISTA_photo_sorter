"""
Парсер DOCX файлов обследования
Читает структуру из документа Word:
  - Название объекта (в параграфах до таблицы)
  - Дата обследования (в параграфах)
  - Таблица с колонками: №, Наименование объекта, Имя файла, Наименование фото для ОУ

Возвращает:
  - main_name: общее название объекта
  - main_date: дата обследования в формате ГГГГ-ММ-ДД
  - mappings: список словарей {object, label, source_files}
"""
import re
from pathlib import Path
from datetime import datetime
from typing import List, Optional, Tuple, Dict, Any

try:
    from docx import Document
    from docx.table import Table
except ImportError:
    raise ImportError("Установите python-docx: pip install python-docx")

from photo_sorter.utils.helpers import sanitize_filename, normalize_object_name


class DOCXParserError(Exception):
    """Ошибка парсинга DOCX файла"""
    pass


class DOCXParser:
    """Парсер DOCX файлов обследования"""

    def __init__(self, filepath: str):
        self.filepath = Path(filepath)
        self.document = None
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def parse(self) -> Tuple[str, str, List[Dict[str, Any]]]:
        """
        Парсит DOCX файл и возвращает:
            - main_name: общее название объекта
            - main_date: дата обследования (ГГГГ-ММ-ДД)
            - mappings: [{object, label, source_files}]
        """
        try:
            self.document = Document(self.filepath)
        except Exception as e:
            raise DOCXParserError(f'Не удалось прочитать файл: {e}')

        # 1. Извлекаем текст из параграфов
        full_text = self._extract_paragraphs_text()

        # 2. Находим название объекта
        main_name = self._extract_main_name(full_text)
        if not main_name:
            self.errors.append('Не найдено название объекта')
            raise DOCXParserError('; '.join(self.errors))

        # 3. Находим дату
        main_date = self._extract_date(full_text)
        if not main_date:
            self.errors.append('Не найдена дата обследования')
            raise DOCXParserError('; '.join(self.errors))

        # 4. Парсим таблицы (ОСНОВНОЙ СПОСОБ)
        mappings = self._parse_tables()
        
        # 5. Если таблиц нет — пробуем парсить текст (фолбэк)
        if not mappings:
            mappings = self._parse_text_fallback(full_text)

        if not mappings:
            self.errors.append('В документе не найдено данных для сортировки')
            raise DOCXParserError('; '.join(self.errors))

        return main_name, main_date, mappings

    def _extract_paragraphs_text(self) -> str:
        """Извлекает текст только из параграфов (не таблиц)"""
        text_parts = []
        for paragraph in self.document.paragraphs:
            if paragraph.text.strip():
                text_parts.append(paragraph.text.strip())
        return '\n'.join(text_parts)

    def _extract_main_name(self, text: str) -> Optional[str]:
        """
        Извлекает название объекта из текста
        Ищем: **Наименование ОТИ:** или первую строку до таблицы
        """
        # Паттерны для явного маркера
        patterns = [
            r'\*\*Наименование\s+ОТИ:\*\*\s*(.+?)(?:\n|$)',
            r'Наименование\s+ОТИ:\s*(.+?)(?:\n|$)',
            r'\*\*Наименование\\ОТИ:\*\*\s*(.+?)(?:\n|$)',
            r'Наименование\\ОТИ:\s*(.+?)(?:\n|$)',
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                if name:
                    return sanitize_filename(name)

        # Фолбэк: берём первую непустую строку без даты и без служебных слов
        lines = text.split('\n')
        for line in lines:
            line = line.strip()
            if not line:
                continue
            # Пропускаем дату
            if re.search(r'\d{2}\.\d{2}\.\d{4}', line):
                continue
            # Пропускаем служебные заголовки
            if re.search(r'№{0,2}\s*[пп№]|перечень|объект|имя файла|фото', line, re.IGNORECASE):
                continue
            if len(line) > 3:
                return sanitize_filename(line)

        return None

    def _extract_date(self, text: str) -> Optional[str]:
        """
        Извлекает дату из текста
        Ищем: **Дата обследования:** или паттерн ДД.ММ.ГГГГ
        """
        # Паттерны для явного маркера
        patterns = [
            r'\*\*Дата\s+обследования:\*\*\s*(\d{2})\.(\d{2})\.(\d{4})',
            r'Дата\s+обследования:\s*(\d{2})\.(\d{2})\.(\d{4})',
            r'\*\*Дата\\обследования:\*\*\s*(\d{2})\.(\d{2})\.(\d{4})',
            r'Дата\\обследования:\s*(\d{2})\.(\d{2})\.(\d{4})',
        ]

        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                day, month, year = match.group(1), match.group(2), match.group(3)
                try:
                    dt = datetime(int(year), int(month), int(day))
                    return dt.strftime('%Y-%m-%d')
                except ValueError:
                    continue

        # Фолбэк: ищем любую дату
        date_patterns = [
            r'(\d{2})\.(\d{2})\.(\d{4})',
            r'(\d{4})-(\d{2})-(\d{2})',
            r'(\d{2})/(\d{2})/(\d{4})',
        ]

        for pattern in date_patterns:
            match = re.search(pattern, text)
            if match:
                groups = match.groups()
                if len(groups) == 3:
                    if len(groups[0]) == 4:
                        year, month, day = groups
                    else:
                        day, month, year = groups
                    try:
                        dt = datetime(int(year), int(month), int(day))
                        return dt.strftime('%Y-%m-%d')
                    except ValueError:
                        continue

        return None

    def _parse_tables(self) -> List[Dict[str, Any]]:
        """Парсит ВСЕ таблицы в документе"""
        mappings = []
        
        for table_idx, table in enumerate(self.document.tables):
            table_data = self._extract_table_data(table)
            if len(table_data) < 2:
                continue
            
            # Определяем заголовки
            headers = self._find_headers(table_data)
            
            if not headers:
                headers = self._guess_headers(table_data)
            
            if not headers:
                self.warnings.append(f'Таблица {table_idx + 1}: не удалось определить структуру')
                continue
            
            # Парсим строки данных
            current_object = None
            
            for row_idx, row in enumerate(table_data[1:], start=2):
                if len(row) < 3:
                    continue
                
                object_name = self._get_cell_value(row, headers.get('object'))
                file_names = self._get_cell_value(row, headers.get('files'))
                label = self._get_cell_value(row, headers.get('label'))
                
                # Если объект пустой, используем предыдущий
                if not object_name and current_object:
                    object_name = current_object
                elif object_name:
                    current_object = object_name

                if not object_name or not file_names:
                    continue

                norm_object = normalize_object_name(object_name)
                if not norm_object:
                    self.warnings.append(f'Строка {row_idx}: не удалось нормализовать "{object_name}"')
                    continue

                source_files = self._split_filenames(file_names)
                if not source_files:
                    self.warnings.append(f'Строка {row_idx}: нет имён файлов для "{object_name}"')
                    continue

                norm_label = normalize_object_name(label) if label else f"{norm_object}_без_названия"

                # Добавляем маппинг
                mappings.append({
                    'object': norm_object,
                    'label': norm_label,
                    'source_files': source_files
                })

        return mappings

    def _extract_table_data(self, table: Table) -> List[List[str]]:
        """Извлекает данные из таблицы"""
        data = []
        for row in table.rows:
            row_data = []
            for cell in row.cells:
                text = cell.text.strip()
                row_data.append(text)
            data.append(row_data)
        return data

    def _find_headers(self, table_data: List[List[str]]) -> Dict[str, int]:
        """
        Ищет заголовки по ключевым словам
        Возвращает: {'object': index, 'files': index, 'label': index}
        """
        if not table_data:
            return {}

        header_row = table_data[0]
        headers = {}

        # Точные соответствия для колонок
        for idx, cell in enumerate(header_row):
            cell_lower = cell.lower().strip()
            
            # Наименование объекта
            if any(word in cell_lower for word in ['наименование объекта', 'объект съемки', 'объект']):
                headers['object'] = idx
            # Имя файла
            elif any(word in cell_lower for word in ['имя файла', 'файл', 'имя файлов']):
                headers['files'] = idx
            # Наименование фото
            elif any(word in cell_lower for word in ['наименование фото', 'фото для оу', 'фото']):
                headers['label'] = idx

        # Если не все найдены, пробуем по позициям (стандартная структура)
        if len(headers) < 3:
            # По умолчанию: колонка 1 - объект, 2 - файлы, 3 - фото
            if 'object' not in headers:
                headers['object'] = 1
            if 'files' not in headers:
                headers['files'] = 2
            if 'label' not in headers:
                headers['label'] = 3

        return headers

    def _guess_headers(self, table_data: List[List[str]]) -> Dict[str, int]:
        """Угадывает заголовки по данным"""
        if len(table_data) < 2:
            return {}

        first_row = table_data[0]
        
        # Если в первой строке есть "№" или "п/п"
        if len(first_row) >= 4:
            if re.search(r'№|п/п', first_row[0], re.IGNORECASE):
                return {'object': 1, 'files': 2, 'label': 3}
        
        # Если первая строка содержит текст, похожий на заголовки
        if len(first_row) >= 3:
            return {'object': 0, 'files': 1, 'label': 2}
        
        # По умолчанию
        return {'object': 0, 'files': 1, 'label': 2}

    def _get_cell_value(self, row: List[str], index: Optional[int]) -> str:
        """Безопасно получает значение ячейки"""
        if index is None or index >= len(row):
            return ''
        return row[index].strip()

    def _split_filenames(self, text: str) -> List[str]:
        """
        Разбивает строку с именами файлов на список
        Поддерживает разделители: пробел, табуляция, запятая, точка с запятой
        """
        if not text:
            return []

        parts = re.split(r'[;\t\n\r,]\s*|\s+', text)
        filenames = []

        for part in parts:
            part = part.strip()
            if not part:
                continue
            # Удаляем расширение
            name_without_ext = re.sub(r'\.[^.]+$', '', part)
            if name_without_ext:
                filenames.append(name_without_ext)

        return filenames

    def _parse_text_fallback(self, text: str) -> List[Dict[str, Any]]:
        """
        Фолбэк: парсит текст, если таблицы не найдены
        """
        lines = text.split('\n')
        mappings = []
        current_object = None
        current_files = []
        current_label = None
        in_table = False
        found_separator = False

        # Паттерн для строки с номером и данными
        row_pattern = re.compile(
            r'^\s*(\d+)\s+'
            r'([А-Яа-я0-9№\s\-]+?)\s{2,}'
            r'([А-Яа-я0-9_\s]+?)\s{2,}'
            r'([А-Яа-я0-9№\s\-]+?)$'
        )

        # Паттерн для продолжения файлов
        files_pattern = re.compile(r'^\s*([А-Яа-я0-9_\s]+?)\s*$')

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Пропускаем заголовки
            if re.search(r'№№|п/п|Наименование объекта|Имя файла|Наименование фото|Перечень', line, re.IGNORECASE):
                in_table = True
                continue

            # Пропускаем разделители
            if re.search(r'[-—]{10,}', line):
                found_separator = True
                continue

            if not in_table or not found_separator:
                continue

            # Пробуем распарсить строку с номером
            match = row_pattern.match(line)
            if match:
                if current_object and current_files:
                    mappings.append({
                        'object': current_object,
                        'label': current_label or f"{current_object}_без_названия",
                        'source_files': current_files
                    })

                current_object = normalize_object_name(match.group(2).strip())
                current_files = self._split_filenames(match.group(3).strip())
                current_label = normalize_object_name(match.group(4).strip()) if match.group(4).strip() else current_object
                continue

            # Проверяем продолжение файлов
            if current_object:
                files_match = files_pattern.match(line)
                if files_match and not re.search(r'\d+\.\s', line):
                    additional_files = self._split_filenames(files_match.group(1).strip())
                    if additional_files:
                        current_files.extend(additional_files)
                    continue

                # Проверяем продолжение названия объекта (многострочный)
                if not re.search(r'\d{8}_\d{6}|DSCN', line) and not re.search(r'\d+\.\s', line):
                    if current_object and not current_files:
                        current_object = normalize_object_name(f"{current_object} {line}")
                    continue

        # Сохраняем последний объект
        if current_object and current_files:
            mappings.append({
                'object': current_object,
                'label': current_label or f"{current_object}_без_названия",
                'source_files': current_files
            })

        return mappings

    def get_errors(self) -> List[str]:
        """Возвращает список ошибок"""
        return self.errors

    def get_warnings(self) -> List[str]:
        """Возвращает список предупреждений"""
        return self.warnings


def parse_docx_file(filepath: str) -> Tuple[Optional[str], Optional[str], List[Dict[str, Any]], List[str], List[str]]:
    """
    Утилита для парсинга DOCX с возвратом ошибок и предупреждений

    Returns:
        (main_name, main_date, mappings, errors, warnings)
    """
    parser = DOCXParser(filepath)
    try:
        main_name, main_date, mappings = parser.parse()
        return main_name, main_date, mappings, parser.errors, parser.warnings
    except DOCXParserError as e:
        return None, None, [], [str(e)], parser.warnings

