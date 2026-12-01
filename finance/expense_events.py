"""Store manually selected event expenses in a separate Excel workbook."""
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .actuals import HEADER
from .schema import AppError
from .services import now

COLUMNS = [*HEADER, 'selected_at']


def read_events(path):
    if not path.exists():
        return {}
    try:
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = book.active.values
            if list(next(rows, ())) != COLUMNS:
                raise ValueError('invalid event headers')
            return {row[0]: row for row in rows if row[0]}
        finally:
            book.close()
    except (OSError, ValueError, KeyError, BadZipFile, InvalidFileException) as exc:
        raise AppError('이벤트 지출 Excel 파일을 읽을 수 없습니다.', 503, 'event_store_read') from exc


def save_event(path, events, expense, selected):
    source_id = expense['source_id']
    if (source_id in events) == selected:
        return
    if selected:
        events[source_id] = (*[expense[key] for key in HEADER], now())
    else:
        events.pop(source_id)

    book = Workbook()
    sheet = book.active
    sheet.title = 'expense_events'
    sheet.freeze_panes = 'A2'
    sheet.append(COLUMNS)
    for values in events.values():
        sheet.append(values)
        for cell, value in zip(sheet[sheet.max_row], values):
            if isinstance(value, str):
                cell.data_type = 's'
    try:
        with NamedTemporaryFile(dir=path.parent, suffix='.xlsx', delete=False) as temp:
            temp_path = Path(temp.name)
        try:
            book.save(temp_path)
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)
    except (OSError, ValueError) as exc:
        raise AppError('이벤트 지출 Excel 파일을 저장할 수 없습니다.', 503, 'event_store_write') from exc
    finally:
        book.close()
