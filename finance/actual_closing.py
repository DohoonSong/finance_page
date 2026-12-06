"""Freeze the inputs of the monthly budget-to-actual comparison by revision."""
import hashlib
import json
from uuid import uuid4

from .actuals import monthly_actuals
from .expense_events import selected_events
from .schema import AppError
from .services import (CLOSING_ACCOUNT_DETAIL, assets_summary, budget_rows, close_preview, closing_balance_rows,
                       closing_account_details, closing_loan_detail, closing_loan_total, month_end, now)
from .store import operation, row_for

SNAPSHOT_TYPE = 'actual_comparison'
CHUNK_SIZE = 20000


def saved_comparison(details, closing_id):
    chunks = [row for row in details if row['closing_id'] == closing_id and row['item_type'] == SNAPSHOT_TYPE]
    if not chunks:
        return None
    return json.loads(''.join(row['source_ref'] for row in sorted(chunks, key=lambda row: int(row['item_id']))))


def comparison_snapshot(data, book, month):
    actuals = monthly_actuals(book, month)
    if not actuals['filename']:
        raise AppError('설정에서 실제 거래 백업을 먼저 가져오세요.', 422, 'actuals_missing')
    selected = selected_events(data)
    totals = {}
    for row in actuals['items']:
        if row['flow_type'] not in ('income', 'expense'):
            continue
        event = row['flow_type'] == 'expense' and row['source_id'] in selected
        key = (row['flow_type'], row['category'], row['subcategory'], event)
        if key not in totals:
            totals[key] = dict(zip(('flow_type', 'category', 'subcategory', 'event_expense'), key),
                               amount=0, transaction_count=0)
        totals[key]['amount'] += row['amount']
        totals[key]['transaction_count'] += 1

    fields = ('category', 'category_2', 'category_3', 'item', 'amount', 'flow_type')
    return {'budget_rows': [{key: row[key] for key in fields} for row in budget_rows(data, month)],
            'actual_rows': list(totals.values())}


def current_closing(data, month):
    return max((row for row in data['monthly_closings'] if row['month'] == month),
               key=lambda row: int(row['revision']), default=None)


def actual_preview(data, book, month):
    snapshot = comparison_snapshot(data, book, month)
    revision = current_closing(data, month)
    assets = assets_summary(data, month_end(month))
    loans = closing_loan_total(data, month, assets)
    accounts = closing_account_details(data, month, assets)
    digest = hashlib.sha256(json.dumps([snapshot, assets['by_currency'], loans, accounts], sort_keys=True).encode()).hexdigest()
    return {'month': month, 'revision': int(revision['revision']) if revision else 0,
            'snapshot': snapshot, 'assets_total': assets['by_currency']['KRW']['assets_total'],
            'closing_loans': loans, 'account_details': accounts, 'data_hash': digest}


def save_actual_closing(repo, rid, month, payload, *, memo_only=False):
    memo = payload.get('memo', '')
    if not isinstance(memo, str) or len(memo) > 1000:
        raise AppError('월별 메모는 1000자 이내로 입력하세요.')

    def plan(raw, data):
        current = current_closing(data, month)
        version = int(current['revision']) if current else 0
        if type(payload.get('expected_version')) is not int or payload['expected_version'] != version:
            raise AppError('월마감 리비전이 변경되었습니다.', 409)
        if memo_only:
            if not current or current['status'] != 'closed':
                raise AppError('저장된 월마감을 찾을 수 없습니다.', 404)
            snapshot = saved_comparison(data['closing_details'], current['closing_id'])
            if snapshot is None:
                raise AppError('예산 대비 지출을 먼저 마감해 주세요.', 409)
            digest = current['data_hash']
            closing = current.copy()
            accounts = [row for row in data['closing_details'] if row['closing_id'] == current['closing_id']
                        and row['item_type'] == CLOSING_ACCOUNT_DETAIL]
            loans = closing_balance_rows([current], data['closing_details'])[0]['closing_loans']
        else:
            preview = actual_preview(data, repo.backend.book, month)
            if payload.get('data_hash') != preview['data_hash']:
                raise AppError('미리보기 이후 데이터가 바뀌었습니다. 미리보기를 갱신하세요.', 409)
            snapshot, digest = preview['snapshot'], preview['data_hash']
            closing = close_preview(data, month)['summary']
            loans = preview['closing_loans']
            accounts = preview['account_details']
        reuse_open = current and current['status'] == 'open'
        identifier = current['closing_id'] if reuse_open else str(uuid4())
        revision = version if reuse_open else version + 1
        stamp = now()
        closing.update(closing_id=identifier, month=month, revision=revision, status='closed',
                       data_hash=digest, created_at=current['created_at'] if reuse_open else stamp, closed_at=stamp)
        row = row_for(raw, 'monthly_closings', identifier) if reuse_open else len(raw['monthly_closings']) + 1
        encoded = json.dumps({**snapshot, 'memo': memo.strip()}, ensure_ascii=False, separators=(',', ':'))
        chunks = [operation('closing_details', len(raw['closing_details']) + index + 1, {
            'closing_id': identifier, 'revision': revision, 'item_type': SNAPSHOT_TYPE,
            'item_id': str(index), 'amount': 0, 'as_of_date': month_end(month),
            'source_ref': encoded[start:start + CHUNK_SIZE],
        }) for index, start in enumerate(range(0, len(encoded), CHUNK_SIZE))]
        loan = operation('closing_details', len(raw['closing_details']) + len(chunks) + 1,
                         {'closing_id': identifier, 'revision': revision, **closing_loan_detail(month, loans)})
        account_ops = [operation('closing_details', index, {**detail, 'closing_id': identifier, 'revision': revision})
                       for index, detail in enumerate(accounts, len(raw['closing_details']) + len(chunks) + 2)]
        return [[*chunks, loan, *account_ops, operation('monthly_closings', row, closing)]], closing

    return repo.mutate(rid, ['actual_closing', month, memo_only, payload], plan)
