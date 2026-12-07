"""Event-expense selections stored as settings in the existing Sheets DB."""
import re
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile

import click
from flask import current_app

from .actuals import HEADER
from .schema import AppError
from .services import EXPENSE_EVENT_PREFIX, now
from .store import GoogleSheets, operation

SOURCE_ID = re.compile(r'spendinglist:\d+')


def selected_events(data):
    return {row['key'][len(EXPENSE_EVENT_PREFIX):] for row in data['settings']
            if row['key'].startswith(EXPENSE_EVENT_PREFIX) and row['value'] == 'selected'}


def event_operation(row, key, selected):
    return operation('settings', row, {
        'key': key, 'value': 'selected' if selected else 'unselected',
        'value_type': 'string', 'description': '이벤트 지출 선택', 'updated_at': now(),
    })


def set_event(repo, request_id, month, source_id, selected, get_actuals):
    if not isinstance(source_id, str) or not source_id or type(selected) is not bool:
        raise AppError('지출 거래 ID와 이벤트 지출 선택 여부가 필요합니다.')

    def plan(raw, data):
        if not any(row['source_id'] == source_id and row['flow_type'] == 'expense'
                   for row in get_actuals()['items']):
            raise AppError('선택한 달에서 해당 지출을 찾을 수 없습니다.', 404, 'expense_not_found')
        operations = []
        if (source_id in selected_events(data)) != selected:
            key = EXPENSE_EVENT_PREFIX + source_id
            row = next((i for i, entry in enumerate(raw['settings'][1:], 2) if entry and entry[0] == key),
                       len(raw['settings']) + 1)
            operations.append(event_operation(row, key, selected))
        return ([operations] if operations else []), {'source_id': source_id, 'event_expense': selected}

    return repo.mutate(request_id, ['expense_event', month, source_id, selected], plan)


def legacy_event_ids(path):
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException

    try:
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            rows = book.active.values
            if list(next(rows, ())) != [*HEADER, 'selected_at']:
                raise ValueError('invalid headers')
            identifiers = set()
            for row in rows:
                if not any(value is not None for value in row):
                    continue
                if not isinstance(row[0], str) or not SOURCE_ID.fullmatch(row[0]) or row[2] != 'expense':
                    raise ValueError('invalid expense')
                identifiers.add(row[0])
            return identifiers
        finally:
            book.close()
    except (OSError, ValueError, KeyError, BadZipFile, InvalidFileException) as exc:
        raise AppError('기존 이벤트 지출 Excel 파일을 읽을 수 없습니다.', 503, 'event_migration_read') from exc


def migrate_events(repo, path):
    identifiers = legacy_event_ids(path)

    def plan(raw, data):
        existing = {row['key'] for row in data['settings']}
        keys = sorted({EXPENSE_EVENT_PREFIX + source_id for source_id in identifiers} - existing)
        operations = [event_operation(index, key, True)
                      for index, key in enumerate(keys, len(raw['settings']) + 1)]
        return ([operations] if operations else []), len(operations)

    return repo.mutate(str(uuid4()), ['migrate_expense_events', sorted(identifiers)], plan)


def register_cli(app):
    @app.cli.command('migrate-expense-events')
    def migrate_expense_events():
        repo = current_app.extensions['repository']
        if not isinstance(repo.backend, GoogleSheets) or not current_app.config['WRITES_ENABLED']:
            raise click.ClickException('Google Sheets 쓰기가 활성화되어야 합니다.')
        path = Path(repo.db_path).with_name('expense_events.xlsx')
        if not path.is_file():
            click.echo('이전할 이벤트 지출 Excel 파일이 없습니다.')
            return
        try:
            count = migrate_events(repo, path)
        except AppError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(f'이벤트 지출 {count}건을 Google Sheets로 이전했습니다.')
