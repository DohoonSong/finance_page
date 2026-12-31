import calendar
import hashlib
import json
import re
from collections import defaultdict
from datetime import date, datetime, timezone
from uuid import uuid4

from pydantic import ValidationError

from .models import MODELS
from .schema import AppError, SCHEMA
from .store import operation, row_for


TOSS_CATEGORIES = ('기타주식', '미국배당주', '워렌버핏', '주간배당', '테크빅', 'ETF', '켄피셔')
CATEGORY_TABLES = ('holdings', 'dividends', 'realized_gains')
CATEGORY_PREFIX = 'investment_category/'

BUDGET_CATEGORY_PREFIX = 'budget_category/'
BUDGET_CATEGORY_FIELDS = ('category_2', 'category_3')
DIVIDEND_GROUPS = ('토스증권', 'ISA')
DIVIDEND_GROUP_PREFIX = 'dividend_group/'
RECURRING_SOURCE_PREFIX = 'recurring_source/'
EXPENSE_EVENT_PREFIX = 'expense_event/'
MAPLE_BOSS_PREFIX = 'maple_boss/'
SALARY_SNAPSHOT_PREFIX = 'salary_estimate/'
LOAN_REPAYMENT_PREFIX = 'loan_repayment/'


def visible_settings(data):
    return [row for row in data['settings']
            if not str(row['key']).startswith((CATEGORY_PREFIX, BUDGET_CATEGORY_PREFIX, DIVIDEND_GROUP_PREFIX, RECURRING_SOURCE_PREFIX, EXPENSE_EVENT_PREFIX, MAPLE_BOSS_PREFIX, SALARY_SNAPSHOT_PREFIX, LOAN_REPAYMENT_PREFIX))]


def budget_categories(data):
    categories = {}
    for row in data['settings']:
        key = str(row['key'])
        if key.startswith(BUDGET_CATEGORY_PREFIX):
            try:
                values = json.loads(row['value'])
            except (ValueError, TypeError):
                continue
            if isinstance(values, list) and len(values) == 2 and all(isinstance(value, str) for value in values):
                categories[key.removeprefix(BUDGET_CATEGORY_PREFIX)] = tuple(values)
    return categories


def budget_rows(data, month):
    categories = budget_categories(data)
    return [{**row, **dict(zip(BUDGET_CATEGORY_FIELDS, categories.get(row['budget_id'], ('', ''))))}
            for row in data['budget_items'] if row['month'] == month]


def recurring_rows(data):
    categories = budget_categories(data)
    metadata = recurring_sources(data)
    return [{**row, **dict(zip(BUDGET_CATEGORY_FIELDS, categories.get(row['recurring_id'], ('', '')))),
             'note': metadata.get(row['recurring_id'], {}).get('note', '')}
            for row in data['recurring_items']]


def lease_budget(data, month):
    names = {'전세대출': 'lease_loan', '전세상환금': 'lease_repayment'}
    totals = dict.fromkeys(names.values())
    for row in budget_rows(data, month):
        for field in ('category_3', 'category_2', 'item', 'category'):
            key = names.get(re.sub(r'\s+', '', str(row.get(field) or '')))
            if key:
                totals[key] = (totals[key] or 0) + int(row['amount'])
                break
    loan = totals['lease_loan']
    repayment = totals['lease_repayment']
    if repayment is not None:
        # Historical budgets can use a negative sign for repayments.
        repayment = abs(repayment)
    totals['lease_repayment'] = repayment
    totals['lease_total'] = loan - (repayment or 0) if loan is not None else None
    return totals


def budget_category_operation(row, identifier, values, stamp):
    fields = {
        'key': BUDGET_CATEGORY_PREFIX + identifier,
        'value': json.dumps(values, ensure_ascii=False),
        'value_type': 'json',
        'description': '예산 하위 분류',
        'updated_at': stamp,
    } if any(values) else {}
    return operation('settings', row, fields)


def is_toss(account):
    return any('토스' in str(account[field]) or 'toss' in str(account[field]).lower()
               for field in ('name', 'institution'))


def is_isa(account):
    return bool(re.search(r'(?<![A-Z])ISA(?![A-Z])', str(account['name']).upper()))


def category_key(table, identifier):
    return f'{CATEGORY_PREFIX}{table}/{identifier}'


def category_values(data):
    return {row['key']: row['value'] for row in data['settings']
            if row['key'].startswith(CATEGORY_PREFIX)}


def investment_rows(data, table):
    categories = category_values(data)
    groups = {str(row['key']).removeprefix(DIVIDEND_GROUP_PREFIX): row['value']
              for row in data['settings'] if str(row['key']).startswith(DIVIDEND_GROUP_PREFIX)}
    toss_ids = {row['account_id'] for row in data['accounts'] if is_toss(row)}
    rows = []
    for row in data[table]:
        group = categories.get(category_key(table, row[SCHEMA[table][0]]), '')
        result = {**row, 'investment_category': group if row['account_id'] in toss_ids else ''}
        if table == 'holdings':
            result['portfolio_group'] = group
        if table == 'dividends':
            result['dividend_group'] = groups.get(row['dividend_id'], '')
        rows.append(result)
    return rows


def matches_investment(row, account_id, category):
    return (not account_id or row['account_id'] == account_id) and (
        not category or row.get('investment_category') == category)


def now():
    return datetime.now(timezone.utc).isoformat()


def month_value(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', value):
        raise AppError('월은 YYYY-MM 형식이어야 합니다.', 400)
    try:
        date.fromisoformat(value + '-01')
    except ValueError as exc:
        raise AppError('유효하지 않은 월입니다.', 400) from exc
    return value


def date_value(value):
    try:
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError()
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise AppError('날짜는 YYYY-MM-DD 형식이어야 합니다.', 400) from exc


def month_end(month):
    y, m = map(int, month_value(month).split('-'))
    return f'{month}-{calendar.monthrange(y, m)[1]:02d}'


def active(row):
    return row.get('active') in (True, 'TRUE', 'true', 1)


def latest(rows, keys, cutoff, date_key='date'):
    found = {}
    for r in rows:
        if r[date_key] <= cutoff:
            key = tuple(r[k] for k in keys)
            if key not in found or r[date_key] > found[key][date_key]:
                found[key] = r
    return list(found.values())


def budget_summary(data, month, category=None):
    totals = {k: 0 for k in ('income', 'expense', 'investment', 'transfer', 'debt_principal')}
    for row in data['budget_items']:
        if row['month'] == month and (category is None or row['category'] == category):
            totals[row['flow_type']] += int(row['amount'])
    return {'month': month, 'currency': 'KRW', **totals, 'budget_balance': totals['income'] - totals['expense'] - totals['investment'] - totals['debt_principal']}


def portfolio_summary(data, cutoff='9999-12-31', *, account_id=None, category=None):
    accounts = {a['account_id']: a for a in data['accounts']}
    grouped = {}
    for table, date_key in (('holdings', 'date'), ('dividends', 'payment_date'), ('realized_gains', 'trade_date')):
        source = investment_rows(data, table) if category else data[table]
        rows = latest(source, ('account_id', 'symbol'), cutoff) if table == 'holdings' else [r for r in source if r[date_key] <= cutoff]
        for r in rows:
            if table == 'holdings' and category:
                r = {**r, 'investment_category': r['portfolio_group']}
            if not matches_investment(r, account_id, category):
                continue
            key = r['account_id']
            if key not in grouped:
                grouped[key] = {'account_id': key, 'name': accounts[key]['name'], 'currency': accounts[key]['currency'], 'cost_basis': 0, 'market_value': 0, 'dividend_total': 0, 'realized_profit': 0}
            p = grouped[key]
            for src, dest in ({'cost_basis': 'cost_basis', 'market_value': 'market_value'} if table == 'holdings' else {'net_amount': 'dividend_total'} if table == 'dividends' else {'profit': 'realized_profit'}).items():
                p[dest] += int(r[src])
    for p in grouped.values():
        p['unrealized_profit'] = p['market_value'] - p['cost_basis']
        p['total_profit'] = p['unrealized_profit'] + p['dividend_total'] + p['realized_profit']
        p['simple_return_pct'] = round(p['total_profit'] / p['cost_basis'] * 100, 4) if p['cost_basis'] else None
    return list(grouped.values())


def repayment_account(account):
    return account['type'] == 'other' and re.sub(r'\s+', '', account['name']) in (
        '상환금', '상환금(원본자산항목)',
    )


def asset_item_rows(data):
    repayment_accounts = {row['account_id'] for row in data['accounts'] if repayment_account(row)}
    loans = {row['loan_id']: row['name'] for row in data['liabilities']}
    links = {row['key'].removeprefix(LOAN_REPAYMENT_PREFIX): row['value']
             for row in data['settings'] if row['key'].startswith(LOAN_REPAYMENT_PREFIX)}
    result = []
    for item in data['asset_items']:
        if item['account_id'] in repayment_accounts:
            name = re.sub(r'\s+', '', item['name'])
            target = '전세대출' if name == '전세상환금' else name
            matches = [identifier for identifier, label in loans.items() if re.sub(r'\s+', '', label) == target]
            loan_id = links.get(item['asset_id'], matches[0] if len(matches) == 1 else '')
            item = {**item, 'loan_id': loan_id, 'name': loans.get(loan_id, item['name']), 'repayment': True}
        result.append(item)
    return result


def repayment_link_operation(index, asset_id, loan_id, stamp):
    return operation('settings', index, {
        'key': LOAN_REPAYMENT_PREFIX + asset_id, 'value': loan_id, 'value_type': 'string',
        'description': '자산 상환금과 대출 연결', 'updated_at': stamp,
    })


def loan_repayment_rows(data, cutoff):
    items = {row['asset_id']: row.get('loan_id') for row in asset_item_rows(data) if row.get('repayment')}
    result = {}
    for row in sorted(latest(data['asset_snapshots'], ('asset_id',), cutoff),
                      key=lambda item: (item['date'], item['snapshot_id'])):
        loan_id = items.get(row['asset_id'])
        if loan_id:
            result[loan_id] = row
    return result


def assets_summary(data, cutoff):
    accounts = {a['account_id']: a for a in data['accounts']}
    items = {a['asset_id']: a for a in data['asset_items']}
    repayments = loan_repayment_rows(data, cutoff)
    groups = defaultdict(lambda: {'assets_total': 0, 'liabilities_total': 0, 'net_worth': 0})
    details = []
    for r in latest(data['asset_snapshots'], ('asset_id',), cutoff):
        item = items[r['asset_id']]
        account = accounts[item['account_id']]
        if account['type'] in ('brokerage', 'retirement') or repayment_account(account):
            continue
        groups[account['currency']]['assets_total'] += int(r['amount'])
        details.append({'item_type': 'asset', 'item_id': r['asset_id'], 'amount': r['amount'], 'as_of_date': r['date'], 'source_ref': 'asset_snapshots/' + r['snapshot_id']})
    for r in latest(data['holdings'], ('account_id', 'symbol'), cutoff):
        groups[r['currency']]['assets_total'] += int(r['market_value'])
        details.append({'item_type': 'holding', 'item_id': r['holding_id'], 'amount': r['market_value'], 'as_of_date': r['date'], 'source_ref': 'holdings/' + r['holding_id']})
    for r in latest(data['liability_snapshots'], ('loan_id',), cutoff):
        if r['loan_id'] in repayments:
            continue
        groups['KRW']['liabilities_total'] += int(r['balance'])
        details.append({'item_type': 'liability', 'item_id': r['loan_id'], 'amount': r['balance'], 'as_of_date': r['date'], 'source_ref': 'liability_snapshots/' + r['snapshot_id']})
    for loan in data['liabilities']:
        loan_id = loan['loan_id']
        if loan_id in repayments:
            payment = repayments[loan_id]
            balance = max(0, int(loan['original_principal']) - abs(int(payment['amount'])))
            groups['KRW']['liabilities_total'] += balance
            details.append({'item_type': 'liability', 'item_id': loan_id, 'amount': balance,
                            'as_of_date': payment['date'], 'source_ref': 'asset_snapshots/' + payment['snapshot_id']})
    groups['KRW']  # Empty-state base currency.
    for group in groups.values():
        group['net_worth'] = group['assets_total'] - group['liabilities_total']
    return {'date': cutoff, 'by_currency': dict(groups), 'details': details,
            'loan_repayments': {loan_id: abs(int(row['amount'])) for loan_id, row in repayments.items()}}


DEPOSIT_NAMES = ('주택청약저축', '신한운동화적금')


def deposit_assets(data):
    accounts = {row['account_id']: row for row in data['accounts']}
    records = []
    for item in data['asset_items']:
        account = accounts[item['account_id']]
        if account['type'] in ('brokerage', 'retirement') or repayment_account(account):
            continue
        name = str(item['name'])
        label = re.sub(r'\s+', '', f"{account['institution']}{name} {account['name']}")
        known = next((full for full, short in zip(DEPOSIT_NAMES, ('주택청약', '신한운동화')) if short in label), None)
        if item['category'] == 'deposit' or known:
            records.append({'asset_id': item['asset_id'], 'name': name,
                            'group_name': known or name, 'currency': account['currency'], 'active': active(item)})
    return records


def asset_balance_groups(data, cutoff):
    accounts = {row['account_id']: row for row in data['accounts']}
    items = {row['asset_id']: row for row in deposit_assets(data)}
    investment_names = ('토스증권', 'ISA', '연금저축')
    investment, deposits = defaultdict(int), defaultdict(int)

    for row in latest(data['holdings'], ('account_id', 'symbol'), cutoff):
        account = accounts[row['account_id']]
        name = str(account['name'])
        if is_isa(account):
            name = 'ISA'
        elif account['type'] == 'retirement' or '연금저축' in re.sub(r'\s+', '', name) or 'IRP' in name.upper():
            name = '연금저축'
        elif is_toss(account):
            name = '토스증권'
        investment[name, row['currency']] += int(row['cost_basis'])

    for row in latest(data['asset_snapshots'], ('asset_id',), cutoff):
        item = items.get(row['asset_id'])
        if item:
            deposits[item['group_name'], item['currency']] += int(row['amount'])

    result = []
    for kind, names, balances in (('투자 원금', investment_names, investment), ('예적금 잔액', (), deposits)):
        keys = set(balances)
        if kind == '예적금 잔액':
            keys.update((item['group_name'], item['currency']) for item in items.values() if item['active'])
        for name in (*names, *sorted({name for name, _ in keys} - set(names))):
            currencies = sorted(currency for label, currency in keys if label == name)
            if currencies:
                result.extend({'kind': kind, 'name': name, 'currency': currency,
                               'amount': balances.get((name, currency))} for currency in currencies)
            else:
                result.append({'kind': kind, 'name': name, 'currency': '', 'amount': None})
    return result


def dividend_summary(data, year, *, account_id=None, category=None, month=None, symbol=None, dividend_group=None):
    groups = defaultdict(lambda: {'gross_amount': 0, 'tax_amount': 0, 'net_amount': 0,
                                  'toss_gross_amount': 0, 'isa_gross_amount': 0})
    account_fields = {}
    for account in data['accounts']:
        if is_isa(account):
            account_fields[account['account_id']] = 'isa_gross_amount'
        elif is_toss(account):
            account_fields[account['account_id']] = 'toss_gross_amount'
    rows = investment_rows(data, 'dividends') if category or dividend_group else data['dividends']
    for r in rows:
        if (r['payment_date'][:4] == year
                and (not month or r['payment_date'][:7] == month)
                and (not symbol or r['symbol'] == symbol)
                and (not dividend_group or r['dividend_group'] == dividend_group)
                and matches_investment(r, account_id, category)):
            p = groups[(r['payment_date'][:7], r['currency'])]
            for key in ('gross_amount', 'tax_amount', 'net_amount'):
                p[key] += int(r[key])
            group_field = account_fields.get(r['account_id'])
            if group_field:
                p[group_field] += int(r['gross_amount'])
    return [{'month': month, 'currency': currency, **v} for (month, currency), v in sorted(groups.items())]


def validate_record(table, payload, data, existing=None):
    try:
        validated = MODELS[table].model_validate(payload).model_dump(mode='json')
    except ValidationError as exc:
        message = '; '.join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise AppError(message) from exc
    if 'account_id' in validated:
        account = next((r for r in data['accounts'] if r['account_id'] == validated['account_id']), None)
        if not account or not active(account):
            raise AppError('활성 계좌를 선택하세요.')
        if 'currency' in validated and validated['currency'] != account['currency']:
            raise AppError('거래 통화와 계좌 통화가 다릅니다.')
        if table == 'asset_items' and account['type'] in ('brokerage', 'retirement'):
            raise AppError('증권/퇴직연금 계좌는 보유종목으로만 평가합니다. 현금도 CASH 종목으로 입력하세요.')
        if table in ('holdings', 'dividends', 'realized_gains') and account['type'] not in ('brokerage', 'retirement'):
            raise AppError('투자 항목은 증권/퇴직연금 계좌를 사용하세요.')
    for fk, target in (('asset_id', 'asset_items'), ('loan_id', 'liabilities')):
        if fk in validated and not any(r[fk] == validated[fk] and active(r) for r in data[target]):
            raise AppError(f'{fk}: 활성 항목을 찾을 수 없습니다.')
    if table == 'accounts' and existing:
        if any(validated[k] != existing[k] for k in ('currency', 'type')):
            raise AppError('계좌 유형과 통화는 생성 후 변경할 수 없습니다.', 409)
    if table == 'asset_items' and existing and validated['account_id'] != existing['account_id']:
        raise AppError('자산의 소속 계좌는 생성 후 변경할 수 없습니다.', 409)
    unique = {'asset_snapshots': ('date', 'asset_id'), 'liability_snapshots': ('date', 'loan_id'), 'holdings': ('date', 'account_id', 'symbol')}.get(table)
    if unique and any(all(r[k] == validated[k] for k in unique) for r in data[table] if not existing or r[SCHEMA[table][0]] != existing[SCHEMA[table][0]]):
        raise AppError('같은 날짜의 스냅샷이 이미 있습니다. 기존 항목을 수정하세요.', 409, 'duplicate_snapshot')
    return validated


def dividend_group_operation(row, key, group, stamp):
    fields = {'key': key, 'value': group, 'value_type': 'string',
              'description': '배당 구분', 'updated_at': stamp} if group else {}
    return operation('settings', row, fields)


def validate_dividend_group(group):
    if group not in ('', *DIVIDEND_GROUPS):
        raise AppError('배당 구분은 토스증권 또는 ISA를 선택하세요.')


def write_record(repo, rid, table, payload, method='POST', identifier=None, expected_version=None):
    def plan(raw, data):
        existing = None
        if method != 'POST':
            existing = next((r for r in data[table] if r[SCHEMA[table][0]] == identifier), None)
            if not existing:
                raise AppError('항목을 찾을 수 없습니다.', 404)
            if type(expected_version) is not int or expected_version != int(existing['version']):
                raise AppError('다른 변경이 있습니다. 새로고침 후 다시 시도하세요.', 409, 'version_conflict')
        elif expected_version != 0 or type(expected_version) is not int:
            raise AppError('생성 요청은 expected_version=0이 필요합니다.', 400)
        if table == 'budget_items':
            key = BUDGET_CATEGORY_PREFIX + (identifier or '')
            category_row = next(
                (i for i, entry in enumerate(raw['settings'][1:], 2) if entry and entry[0] == key),
                None,
            )
        if method == 'DELETE':
            dependent = {'asset_items': ('asset_snapshots', 'asset_id'),
                         'liabilities': ('liability_snapshots', 'loan_id')}.get(table)
            if dependent:
                snapshots, key = dependent
                if any(row[key] == identifier for row in data[snapshots]):
                    raise AppError('연결된 잔액 기록을 먼저 삭제하세요.', 409, 'dependent_snapshots')
            if table == 'liabilities' and any(row.get('loan_id') == identifier for row in asset_item_rows(data)):
                raise AppError('연결된 상환금 자산을 먼저 삭제하세요.', 409)
            operations = [operation(table, row_for(raw, table, identifier), {})]
            if table == 'asset_items':
                operations.extend(operation('settings', i, {}) for i, row in enumerate(raw['settings'][1:], 2)
                                  if row and row[0] == LOAN_REPAYMENT_PREFIX + identifier)
            if table == 'budget_items' and category_row is not None:
                operations.append(operation('settings', category_row, {}))
            if table in (*CATEGORY_TABLES, 'recurring_items'):
                keys = ({BUDGET_CATEGORY_PREFIX + identifier, RECURRING_SOURCE_PREFIX + identifier}
                        if table == 'recurring_items' else {category_key(table, identifier)})
                if table == 'dividends':
                    keys.add(DIVIDEND_GROUP_PREFIX + identifier)
                operations.extend(operation('settings', index, {})
                                  for index, entry in enumerate(raw['settings'][1:], 2) if entry and entry[0] in keys)
            return [operations], {'deleted': identifier}
        merged = {k: existing[k] for k in MODELS[table].model_fields} if existing else {}
        merged.update(payload)
        category = merged.pop('investment_category', None) if table in CATEGORY_TABLES else None
        dividend_group = merged.pop('dividend_group', '') if table == 'dividends' else None
        portfolio_group = merged.pop('portfolio_group', None) if table == 'holdings' else None
        if table == 'budget_items':
            previous = budget_categories(data).get(identifier, ('', ''))
            values = tuple(merged.pop(field, old) for field, old in zip(BUDGET_CATEGORY_FIELDS, previous))
            if any(not isinstance(value, str) or len(value.strip()) > 200 for value in values):
                raise AppError('하위 분류는 200자 이하의 텍스트로 입력하세요.')
            values = tuple(value.strip() for value in values)
            if values[1] and not values[0]:
                raise AppError('3차 분류를 입력하려면 2차 분류가 필요합니다.')
        repayment_loan = None
        if table == 'asset_items':
            loan_id = merged.pop('loan_id', None)
            account = next((row for row in data['accounts'] if row['account_id'] == merged.get('account_id')), None)
            if account and repayment_account(account):
                items = asset_item_rows(data)
                previous_loan = next((row.get('loan_id') for row in items if row['asset_id'] == identifier), None)
                if loan_id is None:
                    loan_id = previous_loan
                if account['currency'] != 'KRW':
                    raise AppError('원화 계좌에 대출 상환금을 기록하세요.')
                if previous_loan and previous_loan != loan_id and any(
                        row['asset_id'] == identifier for row in data['asset_snapshots']):
                    raise AppError('상환 기록이 있는 자산의 연결 대출은 변경할 수 없습니다.', 409)
                repayment_loan = next((row for row in data['liabilities'] if row['loan_id'] == loan_id and active(row)), None)
                if not repayment_loan:
                    raise AppError('상환금을 연결할 활성 대출을 선택하세요.')
                if repayment_loan:
                    if any(row.get('loan_id') == loan_id and row['asset_id'] != identifier for row in items):
                        raise AppError('이미 이 대출에 연결된 상환금 자산이 있습니다.', 409)
                    merged.update(name=repayment_loan['name'], category='other')
            elif loan_id is not None:
                raise AppError('상환금 계좌에서만 대출을 연결할 수 있습니다.')
        record = validate_record(table, merged, data, existing)
        stamp = now()
        record.update({SCHEMA[table][0]: identifier or str(uuid4()), 'created_at': existing.get('created_at', stamp) if existing else stamp, 'updated_at': stamp, 'version': int(existing['version']) + 1 if existing else 1})
        record = {k: record[k] for k in SCHEMA[table]}
        row = row_for(raw, table, identifier) if existing else len(raw[table]) + 1
        operations = [operation(table, row, record)]
        if repayment_loan:
            key = LOAN_REPAYMENT_PREFIX + record['asset_id']
            index = next((i for i, entry in enumerate(raw['settings'][1:], 2) if entry and entry[0] == key),
                         len(raw['settings']) + 1)
            operations.append(repayment_link_operation(index, record['asset_id'], repayment_loan['loan_id'], stamp))
            record['loan_id'] = repayment_loan['loan_id']
            record['repayment'] = True
        if table == 'liabilities' and existing and record['name'] != existing['name']:
            saved_keys = {entry['key'] for entry in data['settings']}
            inferred = [item['asset_id'] for item in asset_item_rows(data)
                        if item.get('loan_id') == identifier and LOAN_REPAYMENT_PREFIX + item['asset_id'] not in saved_keys]
            operations.extend(repayment_link_operation(index, asset_id, identifier, stamp)
                              for index, asset_id in enumerate(inferred, len(raw['settings']) + 1))
        if table == 'budget_items':
            if values != previous:
                operations.append(budget_category_operation(
                    category_row or len(raw['settings']) + 1, record['budget_id'], values, stamp,
                ))
            record.update(zip(BUDGET_CATEGORY_FIELDS, values))
        if table in CATEGORY_TABLES:
            key = category_key(table, record[SCHEMA[table][0]])
            previous = category_values(data).get(key, '')
            toss = any(a['account_id'] == record['account_id'] and is_toss(a) for a in data['accounts'])
            if table == 'holdings' and 'portfolio_group' in payload:
                if not isinstance(portfolio_group, str) or len(portfolio_group.strip()) > 200:
                    raise AppError('포트폴리오 묶음은 200자 이하의 텍스트로 입력하세요.')
                category = portfolio_group.strip()
                if toss and category and category not in TOSS_CATEGORIES:
                    raise AppError('토스 계좌에서 제공된 투자 분류만 선택할 수 있습니다.')
            elif 'investment_category' in payload:
                if category != '' and (category not in TOSS_CATEGORIES or not toss):
                    raise AppError('토스 계좌에서 제공된 투자 분류만 선택할 수 있습니다.')
            else:
                category = previous if toss or table == 'holdings' else ''
                if table == 'holdings' and existing and existing['account_id'] != record['account_id']:
                    category = ''
            if category != previous:
                settings_row = next(
                    (i for i, entry in enumerate(raw['settings'][1:], 2) if entry and entry[0] == key),
                    len(raw['settings']) + 1,
                )
                operations.append(operation('settings', settings_row, {
                    'key': key, 'value': category, 'value_type': 'string',
                    'description': '투자 분류', 'updated_at': stamp,
                }))
            record['investment_category'] = category if toss else ''
            if table == 'holdings':
                record['portfolio_group'] = category
        if table == 'dividends':
            key = DIVIDEND_GROUP_PREFIX + record['dividend_id']
            previous = next((entry['value'] for entry in data['settings'] if entry['key'] == key), '')
            if 'dividend_group' not in payload:
                dividend_group = previous
            validate_dividend_group(dividend_group)
            if dividend_group != previous:
                settings_row = next(
                    (i for i, entry in enumerate(raw['settings'][1:], 2) if entry and entry[0] == key),
                    len(raw['settings']) + 1 + sum(op['tab'] == 'settings' and op['row'] > len(raw['settings'])
                                                   for op in operations),
                )
                operations.append(dividend_group_operation(settings_row, key, dividend_group, stamp))
            record['dividend_group'] = dividend_group
        return [operations], record
    return repo.mutate(rid, [table, method, identifier, payload, expected_version], plan)


def update_amount_batch(repo, rid, table, rows):
    dividends = table == 'dividends'
    label = '배당' if dividends else '보유종목'
    identifier_key = SCHEMA[table][0]
    amounts = ('gross_amount', 'tax_amount') if dividends else ('cost_basis', 'market_value')
    fields = {identifier_key, 'expected_version', *amounts}
    allowed = fields | {'payment_date'} if dividends else fields
    if not isinstance(rows, list) or not rows:
        raise AppError(f'수정할 {label} 항목을 입력하세요.')

    def plan(raw, data):
        records = {row[identifier_key]: row for row in data[table]}
        accounts = {account['account_id']: account for account in data['accounts']}
        batch_account_id = None
        seen = set()
        operations = []
        stamp = now()
        for index, row in enumerate(rows, 1):
            try:
                if not isinstance(row, dict) or not fields <= row.keys() <= allowed:
                    raise AppError('항목 ID, 버전과 금액 필드가 필요합니다.')
                identifier = row[identifier_key]
                if not isinstance(identifier, str) or identifier in seen:
                    raise AppError('유효한 항목 ID를 중복 없이 입력하세요.')
                seen.add(identifier)
                existing = records.get(identifier)
                if existing is None:
                    raise AppError('항목을 찾을 수 없습니다.', 404, 'not_found')
                version = row['expected_version']
                if type(version) is not int or version != int(existing['version']):
                    raise AppError('다른 변경이 있습니다. 새로고침 후 다시 시도하세요.', 409, 'version_conflict')
                payload = {key: existing[key] for key in MODELS[table].model_fields}
                payload.update({field: row[field] for field in amounts})
                if dividends:
                    account_id = existing['account_id']
                    account = accounts.get(account_id)
                    if not account or not (is_isa(account) or is_toss(account)) or '신투연금저축' in re.sub(r'\s+', '', account['name']):
                        raise AppError('토스증권 또는 ISA 계좌만 일괄 수정할 수 있습니다.')
                    if batch_account_id is not None and account_id != batch_account_id:
                        raise AppError('한 계좌의 배당만 한 번에 수정할 수 있습니다.')
                    batch_account_id = account_id
                    gross, tax = (row[field] for field in amounts)
                    if type(gross) is not int or type(tax) is not int:
                        raise AppError('총배당과 세금은 정수여야 합니다.')
                    payload['net_amount'] = gross - tax
                    if 'payment_date' in row:
                        payload['payment_date'] = row['payment_date']
                record = validate_record(table, payload, data, existing)
            except AppError as exc:
                raise AppError(f'{index}번째 {label}: {exc}', exc.status, exc.code) from exc
            updated = {**existing, **record, 'version': version + 1, 'updated_at': stamp}
            operations.append(operation(table, row_for(raw, table, identifier), updated))
        return [operations], {'updated': len(operations)}

    return repo.mutate(rid, [table, 'batch', rows], plan)


def create_dividend_batch(repo, rid, payment_date, rows):
    payment_date = date_value(payment_date)
    if not isinstance(rows, list) or not 1 <= len(rows) <= 50:
        raise AppError('배당은 한 번에 1~50건을 입력할 수 있습니다.')

    def plan(raw, data):
        accounts = {account['account_id']: account for account in data['accounts']}
        symbols = {(row['account_id'], row['symbol']) for row in data['holdings']
                   if row['symbol'].upper() != 'CASH'}
        dividends_row = len(raw['dividends']) + 1
        settings_row = len(raw['settings']) + 1
        stamp = now()
        operations, items = [], []
        for index, row in enumerate(rows, 1):
            try:
                if not isinstance(row, dict) or set(row) - {'account_id', 'gross_amount', 'dividend_group', 'symbol'}:
                    raise AppError('지원하지 않는 입력입니다.')
                account_id = row.get('account_id')
                account = accounts.get(account_id) if isinstance(account_id, str) else None
                if not account:
                    raise AppError('계좌를 선택하세요.')
                group = row.get('dividend_group', '')
                validate_dividend_group(group)
                symbol = row.get('symbol', '')
                if not isinstance(symbol, str) or (symbol and (account_id, symbol) not in symbols):
                    raise AppError('선택한 계좌의 보유종목을 선택하세요.')
                amount = row.get('gross_amount')
                dividend = validate_record('dividends', {
                    'payment_date': payment_date, 'account_id': account_id, 'gross_amount': amount,
                    'tax_amount': 0, 'net_amount': amount, 'currency': account['currency'], 'symbol': symbol,
                }, data)
            except AppError as exc:
                raise AppError(f'{index}번째 배당 항목: {exc}', exc.status, exc.code) from exc
            identifier = str(uuid4())
            dividend.update(dividend_id=identifier, created_at=stamp, updated_at=stamp, version=1)
            operations.append(operation('dividends', dividends_row, dividend))
            dividends_row += 1
            if group:
                operations.append(dividend_group_operation(settings_row, DIVIDEND_GROUP_PREFIX + identifier, group, stamp))
                settings_row += 1
            items.append({**dividend, 'dividend_group': group, 'investment_category': ''})
        return [operations], {'items': items}

    return repo.mutate(rid, ['dividends', 'batch', payment_date, rows], plan)


def recurring_sources(data):
    return {row['key'].removeprefix(RECURRING_SOURCE_PREFIX): json.loads(row['value'])
            for row in data['settings'] if row['key'].startswith(RECURRING_SOURCE_PREFIX)}


def save_recurring_from_budget(repo, rid, month):
    def plan(raw, data):
        copied = {entry['budget_id'] for entry in recurring_sources(data).values()}
        source = budget_rows(data, month)
        if not source:
            raise AppError('선택한 달에 복사할 예산이 없습니다.')
        stamp = now()
        operations = []
        template_row = len(raw['recurring_items']) + 1
        settings_row = len(raw['settings']) + 1
        count = 0
        for row in source:
            if row['budget_id'] in copied:
                continue
            identifier = str(uuid4())
            template = validate_record('recurring_items', {
                **{key: row[key] for key in ('item', 'category', 'flow_type', 'amount')},
                'day': 1, 'start_month': month, 'active': True,
            }, data)
            template.update(recurring_id=identifier, updated_at=stamp, version=1)
            operations.append(operation('recurring_items', template_row, template))
            operations.append(operation('settings', settings_row, {
                'key': RECURRING_SOURCE_PREFIX + identifier,
                'value': json.dumps({'budget_id': row['budget_id'], 'note': row['note']}, ensure_ascii=False),
                'value_type': 'json', 'description': '반복 예산 복사 원본', 'updated_at': stamp,
            }))
            values = tuple(row[key] for key in BUDGET_CATEGORY_FIELDS)
            settings_row += 1
            if any(values):
                operations.append(budget_category_operation(settings_row, identifier, values, stamp))
                settings_row += 1
            template_row += 1
            count += 1
        return ([operations] if operations else []), {'created': count}

    return repo.mutate(rid, ['save_recurring_from_budget', month], plan)


def load_recurring_budget(repo, rid, month):
    def plan(raw, data):
        if any(row['month'] == month for row in data['budget_items']):
            raise AppError('대상 월에 예산이 이미 있습니다.', 409)
        templates = [row for row in recurring_rows(data) if active(row) and row['start_month'] <= month
                     and (not row['end_month'] or month <= row['end_month'])]
        if not templates:
            raise AppError('선택한 달에 적용할 반복 예산이 없습니다.')
        operations = []
        stamp = now()
        settings_row = len(raw['settings']) + 1
        for index, row in enumerate(templates, len(raw['budget_items']) + 1):
            record = validate_record('budget_items', {
                **{key: row[key] for key in ('item', 'category', 'flow_type', 'amount', 'note')}, 'month': month,
            }, data)
            record.update(budget_id=str(uuid4()), created_at=stamp, updated_at=stamp, version=1)
            operations.append(operation('budget_items', index, record))
            values = tuple(row[key] for key in BUDGET_CATEGORY_FIELDS)
            if any(values):
                operations.append(budget_category_operation(settings_row, record['budget_id'], values, stamp))
                settings_row += 1
        return [operations], {'created': len(templates)}

    return repo.mutate(rid, ['load_recurring_budget', month], plan)


def copy_budget(repo, rid, target, source, expected_version):
    month_value(source)
    if expected_version != 0 or type(expected_version) is not int or source == target:
        raise AppError('다른 원본 월과 expected_version=0을 지정하세요.', 400)
    def plan(raw, data):
        if any(r['month'] == target for r in data['budget_items']):
            raise AppError('대상 월에 예산이 이미 있습니다.', 409)
        records, operations = [], []
        settings_row = len(raw['settings']) + 1
        for row, source_record in enumerate(budget_rows(data, source), len(raw['budget_items']) + 1):
            stamp = now()
            record = {**source_record, 'budget_id': str(uuid4()), 'month': target,
                      'created_at': stamp, 'updated_at': stamp, 'version': 1}
            records.append(record)
            operations.append(operation('budget_items', row, record))
            values = tuple(record[field] for field in BUDGET_CATEGORY_FIELDS)
            if any(values):
                operations.append(budget_category_operation(settings_row, record['budget_id'], values, stamp))
                settings_row += 1
        return [operations], {'items': records}
    return repo.mutate(rid, ['copy', target, source, expected_version], plan)


CLOSING_ACCOUNT_DETAIL = 'closing_account'


def closing_lease_budget(data, month, assets):
    if any(loan['loan_id'] in assets.get('loan_repayments', {}) and '전세' in loan['name']
           for loan in data['liabilities']):
        return dict.fromkeys(('lease_loan', 'lease_repayment', 'lease_total'))
    return lease_budget(data, month)


def closing_account_details(data, month, assets):
    cutoff = month_end(month)
    accounts = {row['account_id']: row for row in data['accounts']}
    asset_ids = {row['asset_id']: row['account_id'] for row in data['asset_items']}
    loans = {row['loan_id']: row['name'] for row in data['liabilities']}
    rows = {}

    def record(kind, identifier, name, currency, field, amount):
        row = rows.setdefault((kind, identifier), {'kind': kind, 'name': name, 'currency': currency})
        row[field] = row.get(field, 0) + int(amount)

    lease = closing_lease_budget(data, month, assets)
    for detail in assets['details']:
        identifier = detail['item_id']
        if detail['item_type'] == 'asset':
            account = accounts[asset_ids[identifier]]
            record('asset', account['account_id'], account['name'], account['currency'], 'amount', detail['amount'])
        elif detail['item_type'] == 'liability':
            name = loans[identifier]
            if lease['lease_total'] is None or '전세' not in name:
                record('loan', identifier, name, 'KRW', 'balance', detail['amount'])
    if lease['lease_total'] is not None:
        record('loan', 'lease_budget', '전세대출 (상환금 반영)', 'KRW', 'balance', lease['lease_total'])
    elif lease['lease_repayment']:
        remaining = lease['lease_repayment']
        for (kind, identifier), row in rows.items():
            if kind == 'loan' and '전세' in loans[identifier]:
                repayment = min(row['balance'], remaining)
                row['balance'] -= repayment
                remaining -= repayment
    for portfolio in portfolio_summary(data, cutoff):
        for field in ('cost_basis', 'market_value', 'unrealized_profit'):
            record('investment', portfolio['account_id'], portfolio['name'], portfolio['currency'], field, portfolio[field])
    for dividend in data['dividends']:
        if dividend['payment_date'][:7] == month:
            account = accounts[dividend['account_id']]
            for field in ('gross_amount', 'tax_amount', 'net_amount'):
                record('dividend', account['account_id'], account['name'], account['currency'], field, dividend[field])
    return [{'item_type': CLOSING_ACCOUNT_DETAIL, 'item_id': f'{kind}/{identifier}', 'as_of_date': cutoff,
             'amount': 0, 'source_ref': json.dumps(row, ensure_ascii=False)}
            for (kind, identifier), row in rows.items()]


CLOSING_LOAN_TOTAL = 'closing_loan_total'


def closing_loan_total(data, month, assets):
    lease = closing_lease_budget(data, month, assets)
    recorded = assets['by_currency']['KRW']['liabilities_total']
    lease_ids = {row['loan_id'] for row in data['liabilities'] if '전세' in row['name']}
    recorded_lease = sum(int(row['amount']) for row in assets['details']
                         if row['item_type'] == 'liability' and row['item_id'] in lease_ids)
    if lease['lease_total'] is not None:
        return recorded - recorded_lease + lease['lease_total']
    if recorded_lease and lease['lease_repayment'] is not None:
        return recorded - min(recorded_lease, lease['lease_repayment'])
    return recorded


def closing_balance_rows(rows, details):
    loans = {row['closing_id']: row['amount'] for row in details if row['item_type'] == CLOSING_LOAN_TOTAL}
    accounts = defaultdict(list)
    for detail in details:
        if detail['item_type'] == CLOSING_ACCOUNT_DETAIL:
            accounts[detail['closing_id']].append(json.loads(detail['source_ref']))
    return [{**row, 'closing_loans': loans.get(row['closing_id'], row['liabilities_total']),
             'account_details': accounts.get(row['closing_id'], [])} for row in rows]


def closing_loan_detail(month, amount):
    return {'item_type': CLOSING_LOAN_TOTAL, 'item_id': month,
            'amount': amount, 'as_of_date': month_end(month), 'source_ref': 'lease_budget'}


def close_preview(data, month):
    cutoff = month_end(month)
    assets = assets_summary(data, cutoff)
    portfolio = portfolio_summary(data, cutoff)
    blockers = []
    if any(c != 'KRW' for c in assets['by_currency']) or any(p['currency'] != 'KRW' for p in portfolio):
        blockers.append('환율 정규화 정책이 없어 외화가 포함된 월은 마감할 수 없습니다.')
    for table, rows, key in (('asset_snapshots', data['asset_items'], 'asset_id'), ('liability_snapshots', data['liabilities'], 'loan_id')):
        present = {r[key] for r in latest(data[table], (key,), cutoff)}
        if key == 'loan_id':
            present.update(assets['loan_repayments'])
        for r in rows:
            if active(r) and r.get('created_at', r.get('start_date', ''))[:10] <= cutoff and r[key] not in present:
                blockers.append(f"{r['name']}: 기준일 이전 잔액이 없습니다.")
    budget = budget_summary(data, month)
    details = assets['details'].copy()
    for r in data['budget_items']:
        if r['month'] == month:
            details.append({'item_type': 'budget', 'item_id': r['budget_id'], 'amount': r['amount'], 'as_of_date': cutoff, 'source_ref': 'budget_items/' + r['budget_id']})
    for table, field, amount in (('dividends', 'payment_date', 'net_amount'), ('realized_gains', 'trade_date', 'profit')):
        for r in data[table]:
            if r[field] <= cutoff:
                details.append({'item_type': table, 'item_id': r[SCHEMA[table][0]], 'amount': r[amount], 'as_of_date': r[field], 'source_ref': table + '/' + r[SCHEMA[table][0]]})
    summary = {**assets['by_currency']['KRW'], 'budget_balance': budget['budget_balance'], 'portfolio_profit': sum(p['total_profit'] for p in portfolio if p['currency'] == 'KRW')}
    loans = closing_loan_total(data, month, assets)
    accounts = closing_account_details(data, month, assets)
    digest = hashlib.sha256(json.dumps({'summary': summary, 'details': details, 'portfolio': portfolio, 'closing_loans': loans, 'accounts': accounts}, sort_keys=True).encode()).hexdigest()
    revisions = [int(r['revision']) for r in data['monthly_closings'] if r['month'] == month]
    return {'month': month, 'revision': max(revisions, default=0), 'summary': summary, 'details': details, 'closing_loans': loans, 'account_details': accounts, 'data_hash': digest, 'blockers': blockers, 'can_finalize': not blockers}


def finalize(repo, rid, month, payload):
    def plan(raw, data):
        preview = close_preview(data, month)
        rows = [r for r in data['monthly_closings'] if r['month'] == month]
        current = max(rows, key=lambda r: int(r['revision']), default=None)
        if type(payload.get('expected_version')) is not int or payload['expected_version'] != preview['revision']:
            raise AppError('월마감 리비전이 변경되었습니다.', 409)
        if preview['blockers']:
            raise AppError(' '.join(preview['blockers']), 422)
        if payload.get('data_hash') != preview['data_hash']:
            raise AppError('미리보기 이후 데이터가 바뀌었습니다. 미리보기를 갱신하세요.', 409)
        reuse_open = current and current['status'] == 'open'
        cid = current['closing_id'] if reuse_open else str(uuid4())
        revision = preview['revision'] if reuse_open else preview['revision'] + 1
        closing = {'closing_id': cid, 'month': month, 'status': 'preparing', 'revision': revision, **preview['summary'], 'data_hash': preview['data_hash'], 'closed_at': '', 'created_at': current['created_at'] if reuse_open else now()}
        row = row_for(raw, 'monthly_closings', cid) if reuse_open else len(raw['monthly_closings']) + 1
        details = [operation('closing_details', len(raw['closing_details']) + i + 1, {'closing_id': cid, 'revision': revision, **d}) for i, d in enumerate([*preview['details'], closing_loan_detail(month, preview['closing_loans']), *preview['account_details']])]
        closed = {**closing, 'status': 'closed', 'closed_at': now()}
        return [[operation('monthly_closings', row, {**closing, 'status': 'open'})], [operation('monthly_closings', row, closing)], details, [operation('monthly_closings', row, closed)]], closed
    return repo.mutate(rid, ['finalize', month, payload], plan)


def reopen(repo, rid, month, payload):
    def plan(raw, data):
        rows = [r for r in data['monthly_closings'] if r['month'] == month]
        current = max(rows, key=lambda r: int(r['revision']), default=None)
        if not current or current['status'] != 'closed' or type(payload.get('expected_version')) is not int or payload['expected_version'] != int(current['revision']):
            raise AppError('재개할 마감 리비전이 일치하지 않습니다.', 409)
        record = {**current, 'closing_id': str(uuid4()), 'status': 'open', 'revision': int(current['revision']) + 1, 'closed_at': '', 'created_at': now()}
        return [[operation('monthly_closings', len(raw['monthly_closings']) + 1, record)]], record
    return repo.mutate(rid, ['reopen', month, payload], plan)


def effective_closings(data):
    latest_rows = {}
    for r in data['monthly_closings']:
        if r['status'] != 'closed':
            continue
        if r['month'] not in latest_rows or int(r['revision']) > int(latest_rows[r['month']]['revision']):
            latest_rows[r['month']] = r
    return list(latest_rows.values())
