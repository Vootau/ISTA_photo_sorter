from datetime import datetime
from typing import List, Optional

DATETIME_FORMATS: List[str] = [
    '%Y-%m-%d %H:%M:%S',
    '%Y-%m-%d %H:%M',
    '%Y-%m-%dT%H:%M:%S',
    '%Y/%m/%d %H:%M:%S',
    '%Y/%m/%d %H:%M',
    '%d.%m.%Y %H:%M:%S',
    '%d.%m.%Y %H:%M',
    '%Y:%m:%d %H:%M:%S',
    '%Y%m%d_%H%M%S',
    '%Y-%m-%d',
    '%d.%m.%Y',
]

def parse_datetime(s: str) -> datetime:
    """
    Парсит строку в datetime, пробуя различные форматы
    
    Args:
        s: Строка с датой/временем
        
    Returns:
        datetime объект
        
    Raises:
        ValueError: если не удалось распарсить
    """
    s = s.strip()
    for fmt in DATETIME_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f'Cannot parse datetime: {s}')