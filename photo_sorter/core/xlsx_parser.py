"""
Парсер XLSX файлов обследования
Читает структуру:
  - B3: общее название объекта (например, "Морской порт Санкт-Петербург")
  - K3: дата обследования
  - B9-B38: список объектов
  - K9-K38: время съемки каждого объекта (только время, ЧЧ:ММ или ЧЧ:ММ:СС)
Интервалы формируются: время из текущей строки → время из следующей строки
"""
import openpyxl
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import List, Optional, Tuple

from photo_sorter.core.models import SurveyObject
from photo_sorter.core.datetime_parser import parse_datetime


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
        
    def parse(self) -> List[SurveyObject]:
        """Парсит XLSX файл и возвращает список объектов"""
        try:
            self.workbook = openpyxl.load_workbook(self.filepath, data_only=True)
            self.sheet = self.workbook.active
        except Exception as e:
            raise XLSXParserError(f'Не удалось прочитать файл: {e}')
        
        objects = self._parse_sheet()
        self.workbook.close()
        
        if not objects:
            if self.errors:
                raise XLSXParserError('; '.join(self.errors))
            else:
                raise XLSXParserError('В файле не найдено данных для обработки')
        
        return objects
    
    def _parse_sheet(self) -> List[SurveyObject]:
        """Парсит активный лист"""
        # 1. Берём название объекта из B3
        main_name_cell = self.sheet.cell(row=3, column=2).value
        main_name = str(main_name_cell).strip() if main_name_cell else None
        
        if not main_name:
            self.errors.append('Не найдено название объекта в ячейке B3')
            return []
        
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
                return []
        else:
            self.errors.append('Не найдена дата обследования в ячейке K3')
            return []
        
        # 3. Собираем строки с данными из таблицы (B9-B38, K9-K38)
        rows = []
        for row_idx in range(9, self.sheet.max_row + 1):
            name_cell = self.sheet.cell(row=row_idx, column=2).value  # B
            time_cell = self.sheet.cell(row=row_idx, column=11).value  # K
            
            if not name_cell:
                continue
            
            name = str(name_cell).strip()
            if not name:
                continue
            
            # Парсим время (только время, без даты)
            parsed_time = None
            if time_cell is not None:
                try:
                    if isinstance(time_cell, datetime):
                        # Если это полная дата — берём только время
                        parsed_time = time_cell.time()
                    elif isinstance(time_cell, (int, float)):
                        # Excel time as number (дробная часть дня)
                        seconds_in_day = 24 * 60 * 60
                        total_seconds = int(time_cell * seconds_in_day)
                        hours = total_seconds // 3600
                        minutes = (total_seconds % 3600) // 60
                        seconds = total_seconds % 60
                        parsed_time = time(hour=hours, minute=minutes, second=seconds)
                    else:
                        time_str = str(time_cell).strip()
                        if ':' in time_str and len(time_str) <= 8:
                            # Только время (например, "11:48" или "11:48:00")
                            parts = time_str.split(':')
                            hour = int(parts[0])
                            minute = int(parts[1]) if len(parts) > 1 else 0
                            second = int(parts[2]) if len(parts) > 2 else 0
                            parsed_time = time(hour=hour, minute=minute, second=second)
                        else:
                            # Полная дата — берём только время
                            dt = parse_datetime(time_str)
                            parsed_time = dt.time()
                except Exception as e:
                    self.warnings.append(f'Строка {row_idx}: неверный формат времени "{time_cell}", строка пропущена')
                    continue
            else:
                self.warnings.append(f'Строка {row_idx}: не указано время съемки, строка пропущена')
                continue
            
            if parsed_time is None:
                self.warnings.append(f'Строка {row_idx}: не удалось распарсить время, строка пропущена')
                continue
            
            # Сохраняем название и время
            rows.append({
                'name': name,
                'time': parsed_time,  # ← теперь это time, а не datetime
                'row_idx': row_idx
            })
        
        if not rows:
            self.errors.append('В таблице не найдено объектов с указанным временем съемки')
            return []
        
        # 4. Формируем объекты с интервалами
        objects = []
        for i, row in enumerate(rows):
            # Время начала = дата из K3 + время из текущей строки
            start_dt = datetime.combine(main_date.date(), row['time'])
            
            # Время окончания = дата из K3 + время из следующей строки
            if i + 1 < len(rows):
                end_dt = datetime.combine(main_date.date(), rows[i + 1]['time'])
            else:
                # Для последнего объекта — конец дня (23:59:59)
                end_dt = start_dt.replace(hour=23, minute=59, second=59)
            
            # Формируем полное название
            full_name = f"{main_name} — {row['name']}"
            
            objects.append(SurveyObject(
                name=full_name,
                time_start=start_dt,
                time_end=end_dt
            ))
        
        return objects
    
    def get_errors(self) -> List[str]:
        """Возвращает список ошибок"""
        return self.errors
    
    def get_warnings(self) -> List[str]:
        """Возвращает список предупреждений"""
        return self.warnings


def parse_xlsx_file(filepath: str) -> Tuple[List[SurveyObject], List[str], List[str]]:
    """
    Утилита для парсинга XLSX с возвратом ошибок и предупреждений
    
    Returns:
        (objects, errors, warnings)
    """
    parser = XLSXParser(filepath)
    try:
        objects = parser.parse()
        return objects, parser.errors, parser.warnings
    except XLSXParserError as e:
        return [], [str(e)], parser.warnings