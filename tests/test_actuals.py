import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest

from finance.actuals import HEADER, TAB, last_imported_backup, monthly_actuals, newest_backup, publish, read_backup
from finance.schema import AppError


def test_read_clevmoney_snapshot_with_signed_amounts_and_transfer(tmp_path):
    path = tmp_path / 'backup.db'
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE spendinglist (_id INTEGER PRIMARY KEY, s_date, s_price, s_cate, s_subcate, s_where, s_memo, s_card);
            CREATE TABLE earninglist (_id INTEGER PRIMARY KEY, e_date, e_price, e_cate, e_subcate, e_where, e_memo, e_card);
            CREATE TABLE catelist (_id INTEGER PRIMARY KEY, c_name);
            CREATE TABLE ecatelist (_id INTEGER PRIMARY KEY, ec_name);
            CREATE TABLE cardlist (_id INTEGER PRIMARY KEY, d_name);
            INSERT INTO catelist VALUES (1, '생활'), (2, '계좌 이체');
            INSERT INTO ecatelist VALUES (1, '급여');
            INSERT INTO cardlist VALUES (1, '현금');
            INSERT INTO spendinglist VALUES (1, '2026-11-02', '-300', '1', '0', '=2+2', '', '1'),
                (2, '2026-10-50', '100', '2', '0', '', '', '0');
            INSERT INTO earninglist VALUES (1, '2026-11-03', '500', '1', '0', '', '', '0');
        """)
    rows = read_backup(path)
    assert [row[:4] for row in rows] == [
        ['earninglist:1', '2026-11-03', 'income', 500],
        ['spendinglist:1', '2026-11-02', 'expense', -300],
        ['spendinglist:2', '2026-10-50', 'transfer', 100],
    ]
    assert rows[1][6:] == ['=2+2', '', '현금']


def test_latest_backup_skips_other_files_and_follows_next_page():
    drive = Mock()
    backup = {'name': 'clevmoney_261124_233950_auto.db', 'capabilities': {'canDownload': True}}
    drive.get.side_effect = [
        Mock(**{'json.return_value': {'files': [{'name': 'unrelated.db'}], 'nextPageToken': 'next'}}),
        Mock(**{'json.return_value': {'files': [backup]}}),
    ]
    assert newest_backup(drive, 'folder_id') == backup
    assert drive.get.call_args.kwargs['params']['pageToken'] == 'next'


def test_publish_is_idempotent_and_monthly_read_uses_index():
    book = Mock()
    book.fetch_sheet_metadata.return_value = {'sheets': [{'properties': {
        'title': TAB, 'gridProperties': {'rowCount': 100},
    }}]}
    book.values_get.return_value = {}
    source = {'id': 'backup1', 'modifiedTime': '2026-11-24T14:39:52Z', 'name': 'backup.db'}
    income = ['earninglist:1', '2026-11-04', 'income', 100, '', '', '', '', '']
    expense = ['spendinglist:1', '2026-11-01', 'expense', 30, '', '', '=2+2', '', '']
    transfer = ['spendinglist:2', '2026-10-11', 'transfer', 20, '', '', '', '', '']
    assert last_imported_backup(book) is None
    source['name'] = 'clevmoney_261124_233950_auto.db'
    published = publish(book, source, [income, expense, transfer])
    assert published['changed']
    assert published['backup_date'] == '2026-11-24'
    payload = book.values_batch_update.call_args.args[0]
    assert payload['valueInputOption'] == 'RAW'
    marker = payload['data'][0]['values'][0]
    book.values_get.return_value = {'values': [marker, HEADER]}
    assert last_imported_backup(book) == {key: value for key, value in published.items() if key != 'changed'}
    assert publish(book, source, []) == {**published, 'changed': False}
    with pytest.raises(AppError, match='더 최신'):
        publish(book, {**source, 'modifiedTime': '2026-11-23T14:39:52Z'}, [])
    assert book.values_batch_update.call_count == 1
    book.values_get.side_effect = [{'values': [marker, HEADER]}, {'values': [income, expense]}]
    result = monthly_actuals(book, '2026-11')
    assert result['totals'] == {'income': 100, 'expense': 30, 'transfer': 0}
    assert book.values_get.call_args.args[0] == "'actual_transactions'!A3:I4"

    book.values_get.side_effect = None
    new_source = {**source, 'id': 'backup2', 'modifiedTime': '2026-11-25T14:39:52Z'}
    assert publish(book, new_source, [income])['count'] == 1
    assert book.values_batch_update.call_args.args[0]['data'][0]['values'][-2:] == [[''] * 9] * 2


def test_expense_events_persist_separately_from_import(app, client, send, monkeypatch):
    from pathlib import Path

    from openpyxl import Workbook

    from finance.store import GoogleSheets, MemorySheets

    repo = app.extensions['repository']
    repo.backend = GoogleSheets('test-book', 'not-used')
    repo.backend._book = Mock()
    sheets = MemorySheets()
    monkeypatch.setattr(repo.backend, 'read', sheets.read)
    monkeypatch.setattr(repo.backend, 'apply', sheets.apply)
    app.config['CLEV_BACKUP_FOLDER_ID'] = 'test_folder'
    expense = dict(zip(HEADER, ['spendinglist:1', '2026-11-02', 'expense', 300,
                                '식비', '외식', '=2+2', '', '카드']))
    income = {**expense, 'source_id': 'earninglist:1', 'flow_type': 'income'}
    monkeypatch.setattr('finance.api.monthly_actuals', lambda book, month: {
        'month': month, 'items': [expense.copy(), income.copy()],
        'totals': {'expense': 300, 'income': 300, 'transfer': 0}, 'filename': 'backup.db',
    })
    download = Mock(return_value=({}, []))
    publish_snapshot = Mock(return_value={'changed': True})
    monkeypatch.setattr('finance.api.download_latest', download)
    monkeypatch.setattr('finance.api.publish', publish_snapshot)
    endpoint = '/actual-transactions?month=2026-11'
    path = Path(repo.db_path).with_name('expense_events.xlsx')

    assert send(endpoint, {'source_id': income['source_id'], 'selected': True}, 'PATCH').status_code == 404
    assert not path.exists()
    payload = {'source_id': expense['source_id'], 'selected': True}
    assert send(endpoint, payload, 'PATCH').json['data']['event_expense'] is True
    assert not path.exists()
    assert send(endpoint, payload, 'PATCH').status_code == 200
    assert send('/actual-transactions', {'confirm': True}).status_code == 200
    publish_snapshot.assert_called_once()
    repo.backend.book.values_batch_update.assert_not_called()
    assert sheets.cells['settings'][1][:2] == ['expense_event/spendinglist:1', 'selected']
    result = client.get('/api/v1' + endpoint).json['data']
    assert [row['event_expense'] for row in result['items']] == [True, False]
    assert result['totals']['expense'] == 300

    assert send(endpoint, {**payload, 'selected': False}, 'PATCH').status_code == 200
    workbook = Workbook()
    workbook.active.append([*HEADER, 'selected_at'])
    workbook.active.append([*[expense[key] for key in HEADER], '2026-11-03'])
    workbook.active.append(['spendinglist:2', *[expense[key] for key in HEADER[1:]], '2026-11-03'])
    workbook.save(path)
    workbook.close()
    original = path.read_bytes()
    runner = app.test_cli_runner()
    migrated = runner.invoke(args=['migrate-expense-events'])
    assert migrated.exit_code == 0, migrated.output
    assert '1건' in migrated.output
    assert '0건' in runner.invoke(args=['migrate-expense-events']).output
    assert path.read_bytes() == original
    assert not client.get('/api/v1' + endpoint).json['data']['items'][0]['event_expense']
    assert sheets.cells['settings'][1][:2] == ['expense_event/spendinglist:1', 'unselected']
    assert sheets.cells['settings'][2][:2] == ['expense_event/spendinglist:2', 'selected']
    assert not any(row['key'].startswith('expense_event/')
                   for row in client.get('/api/v1/settings').json['data']['items'])


def test_actual_month_closing_versions_snapshot_and_memo(app, client, send, monkeypatch):
    from finance.store import GoogleSheets, MemorySheets

    repo = app.extensions['repository']
    repo.backend = GoogleSheets('test-book', 'not-used')
    repo.backend._book = Mock()
    sheets = MemorySheets()
    monkeypatch.setattr(repo.backend, 'read', sheets.read)
    monkeypatch.setattr(repo.backend, 'apply', sheets.apply)
    assert send('/budgets', {'expected_version': 0, 'month': '2026-11', 'category': '생활/소비',
                             'category_2': '식비', 'item': '식비', 'amount': 1000,
                             'flow_type': 'expense'}).status_code == 201
    lines = [
        {'source_id': f'spendinglist:{index}', 'flow_type': 'expense', 'category': '식비',
         'subcategory': '외식', 'amount': 100}
        for index in range(2)
    ]
    monkeypatch.setattr('finance.actual_closing.monthly_actuals', lambda book, month: {
        'items': lines, 'filename': 'backup.db',
    })
    path = '/closings/2026-11'
    preview = send(path + '/actual-preview', {}).json['data']
    assert preview['snapshot']['actual_rows'][0]['transaction_count'] == 2
    assert preview['snapshot']['budget_rows'][0]['category_2'] == '식비'
    payload = {'expected_version': 0, 'data_hash': preview['data_hash'], 'memo': '첫 메모'}
    lines[0]['amount'] = 200
    assert send(path + '/actual-finalize', payload).status_code == 409
    preview = send(path + '/actual-preview', {}).json['data']
    result = send(path + '/actual-finalize', {**payload, 'data_hash': preview['data_hash']}).json['data']
    assert result['revision'] == 1
    assert result['status'] == 'closed'

    lines[0]['amount'] = 400
    memo = send(path + '/memo', {'expected_version': 1, 'memo': '메모 수정'}, 'PATCH').json['data']
    assert memo['revision'] == 2
    assert send(path + '/memo', {'expected_version': 1, 'memo': '오래된 화면'}, 'PATCH').status_code == 409
    snapshots = client.get('/api/v1' + path).json['data']['snapshots']
    assert snapshots[result['closing_id']]['memo'] == '첫 메모'
    assert snapshots[memo['closing_id']]['memo'] == '메모 수정'
    assert snapshots[memo['closing_id']]['actual_rows'][0]['amount'] == 300

    preview = send(path + '/actual-preview', {}).json['data']
    updated = send(path + '/actual-finalize', {
        'expected_version': 2, 'data_hash': preview['data_hash'], 'memo': '새 비교',
    }).json['data']
    assert updated['revision'] == 3
    snapshots = client.get('/api/v1' + path).json['data']['snapshots']
    assert snapshots[updated['closing_id']]['actual_rows'][0]['amount'] == 500
    assert len(snapshots) == 3
