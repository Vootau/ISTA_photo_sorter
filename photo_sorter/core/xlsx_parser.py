"""
DEPRECATED: Этот модуль устарел и будет удалён в будущих версиях.
Используйте DOCXParser для работы с файлами обследования.
Поддержка XLSX больше не осуществляется.
"""

"""
Парсер XLSX файлов обследования
Читает структуру:
  - B3: общее название объекта (например, "Морской порт Санкт-Петербург")
  - K3: дата обследования
  - B9-B38: список объектов
  - K9-K38: время съемки каждого объекта (может быть несколько значений через разделители)

Возвращает:
  - main_name: общее название объекта (B3)
  - main_date: дата обследования (K3)
  - objects_dict: {нормализованное_название_объекта: [время1, время2, ...]}
"""
import openpyxl
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import List, Optional, Tuple, Dict

from photo_sorter.core.datetime_parser import parse_datetime
from photo_sorter.utils.helpers import extract_times_from_string, normalize_object_name


class XLSXParserError(Exception):
    """Ошибка парсинга XLSX файла"""
    pass


class XLSXParser:
    """Парсер XLSX файлов обследования"""
    
    def __init__(self, filepath: str):
        self.filepath = Path(filepath)
        self.workbook = None
        self.sheet = None
        self.errors: List[str] = []
        self.warnings: List[str] = []
        
    def parse(self) -> Tuple[str, datetime, Dict[str, List[str]]]:
        """
        Парсит XLSX файл и возвращает:
            - main_name: общее название объекта (B3)
            - main_date: дата обследования (K3)
            - objects_dict: {название_объекта: [время1, время2, ...]}
        """
        try:
            self.workbook = openpyxl.load_workbook(self.filepath, data_only=True)
            self.sheet = self.workbook.active
        except Exception as e:
            raise XLSXParserError(f'Не удалось прочитать файл: {e}')
        
        result = self._parse_sheet()
        self.workbook.close()
        
        if not result:
            if self.errors:
                raise XLSXParserError('; '.join(self.errors))
            else:
                raise XLSXParserError('В файле не найдено данных для обработки')
        
        return result
    
    def _parse_sheet(self) -> Optional[Tuple[str, datetime, Dict[str, List[str]]]]:
        """Парсит активный лист"""
        # 1. Берём название объекта из B3
        main_name_cell = self.sheet.cell(row=3, column=2).value
        main_name = str(main_name_cell).strip() if main_name_cell else None
        
        if not main_name:
            self.errors.append('Не найдено название объекта в ячейке B3')
            return None
        
        # 2. Берём дату обследования из K3
        main_date_cell = self.sheet.cell(row=3, column=11).value
        if main_date_cell:
            try:
                if isinstance(main_date_cell, datetime):
                    main_date = main_date_cell
                else:
                    main_date = parse_datetime(str(main_date_cell))
            except Exception:
                self.errors.append('Не удалось распознать дату в ячейке K3')
                return None
        else:
            self.errors.append('Не найдена дата обследования в ячейке K3')
            return None
        
        # 3. Собираем объекты из таблицы (B9-B38, K9-K38)
        objects_dict = {}
        
        for row_idx in range(9, self.sheet.max_row + 1):
            name_cell = self.sheet.cell(row=row_idx, column=2).value  # B
            time_cell = self.sheet.cell(row=row_idx, column=11).value  # K
            
            # Пропускаем пустые строки
            if not name_cell:
                continue
            
            name = str(name_cell).strip()
            if not name:
                # Безымянный объект — предупреждение, пропускаем
                self.warnings.append(f'Строка {row_idx}: пропущен объект без названия')
                continue
            
            # Нормализуем название объекта
            norm_name = normalize_object_name(name)
            if not norm_name:
                self.warnings.append(f'Строка {row_idx}: не удалось нормализовать название "{name}"')
                continue
            
            # Парсим время
            if time_cell is None:
                # Нет времени — пропускаем (объект будет в unsorted)
                self.warnings.append(f'Строка {row_idx}: объект "{name}" без времени, будет помещён в unsorted')
                continue
            
            # Преобразуем в строку
            if isinstance(time_cell, datetime):
                time_str = time_cell.strftime('%H:%M')
            elif isinstance(time_cell, (int, float)):
                # Excel time as number
                seconds_in_day = 24 * 60 * 60
                total_seconds = int(time_cell * seconds_in_day)
                hours = total_seconds // 3600
                minutes = (total_seconds % 3600) // 60
                time_str = f"{hours:02d}:{minutes:02d}"
            else:
                time_str = str(time_cell).strip()
            
            # Извлекаем все времена из строки (через RegExp)
            times = extract_times_from_string(time_str)
            
            if not times:
                self.warnings.append(f'Строка {row_idx}: не удалось распарсить время "{time_str}"')
                continue
            
            # Добавляем в словарь (объединяем, если имя уже есть)
            if norm_name in objects_dict:
                existing = set(objects_dict[norm_name])
                for t in times:
                    if t not in existing:
                        objects_dict[norm_name].append(t)
            else:
                objects_dict[norm_name] = times
        
        if not objects_dict:
            self.errors.append('В таблице не найдено объектов с указанным временем съемки')
            return None
        
        return main_name, main_date, objects_dict
    
    def get_errors(self) -> List[str]:
        """Возвращает список ошибок"""
        return self.errors
    
    def get_warnings(self) -> List[str]:
        """Возвращает список предупреждений"""
        return self.warnings


def parse_xlsx_file(filepath: str) -> Tuple[Optional[str], Optional[datetime], Dict[str, List[str]], List[str], List[str]]:
    """
    Утилита для парсинга XLSX с возвратом ошибок и предупреждений
    
    Returns:
        (main_name, main_date, objects_dict, errors, warnings)
    """
    parser = XLSXParser(filepath)
    try:
        main_name, main_date, objects_dict = parser.parse()
        return main_name, main_date, objects_dict, parser.errors, parser.warnings
    except XLSXParserError as e:
        return None, None, {}, [str(e)], parser.warnings