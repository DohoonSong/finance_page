import hashlib
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from google.auth.exceptions import GoogleAuthError
from gspread.exceptions import APIError, SpreadsheetNotFound
from requests import RequestException
from flask import Blueprint, current_app, g, jsonify, request
from .actual_closing import SNAPSHOT_TYPE, actual_preview, save_actual_closing, saved_comparison
from .actuals import download_latest, last_imported_backup, monthly_actuals, publish
from .auth import login_required
from .deployment import deployment_config, latest_branch_commit
from .expense_events import selected_events, set_event
from .maple_bosses import add_boss, current_week, save_character_plan, set_cleared, set_weekly_boss, set_weekly_boss_batch, weekly_checklist
from .schema import AppError
from .services import (CATEGORY_TABLES, CLOSING_ACCOUNT_DETAIL, CLOSING_LOAN_TOTAL, DIVIDEND_GROUPS, SALARY_SNAPSHOT_PREFIX, TOSS_CATEGORIES, asset_balance_groups, asset_item_rows, assets_summary, budget_rows, budget_summary, close_preview, closing_balance_rows, copy_budget, create_dividend_batch, date_value, deposit_assets, dividend_summary, effective_closings, finalize, investment_rows, lease_budget, load_recurring_budget, month_end, month_value, now, portfolio_summary, recurring_rows, reopen, save_recurring_from_budget, update_amount_batch, visible_settings, write_record)
from .store import GoogleSheets, operation
from .tax_settlement import delete_tax_payment, edit_tax_annual, edit_tax_month, load_tax_year

from .withholding import PENSION_PERIODS, SALARY_ESTIMATE_FIELDS, SALARY_ESTIMATE_YEARS, SALARY_OVERTIME_DIVISOR, estimate_monthly_salary

bp = Blueprint('api', __name__, url_prefix='/api/v1')
RESOURCES = {'accounts': 'accounts', 'asset-items': 'asset_items', 'budgets': 'budget_items', 'recurring-items': 'recurring_items', 'asset-snapshots': 'asset_snapshots', 'liabilities': 'liabilities', 'liability-snapshots': 'liability_snapshots', 'holdings': 'holdings', 'dividends': 'dividends', 'realized-gains': 'realized_gains'}


@bp.before_request
@login_required
def protect():
    if request.method in ('POST', 'PATCH', 'DELETE'):
        if request.endpoint != 'api.tax_salary_estimate' and not current_app.config['WRITES_ENABLED']:
            raise AppError('현재 읽기 전용입니다. 운영 설정에서 쓰기를 활성화하세요.', 403, 'read_only')
        if not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', request.headers.get('X-Request-ID', '')):
            raise AppError('8~100자 X-Request-ID 헤더가 필요합니다.', 400)


def repository():
    return current_app.extensions['repository']


def body(allowed=None):
    if not request.is_json:
        raise AppError('JSON 본문이 필요합니다.', 400)
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        raise AppError('JSON 객체가 필요합니다.', 400)
    if allowed is not None and set(value) - set(allowed):
        raise AppError('지원하지 않는 필드가 있습니다.', 422)
    return value


def ok(data, status=200):
    return jsonify(data=data, request_id=g.request_id), status


def selected_month():
    return month_value(request.args.get('month', datetime.now(ZoneInfo('Asia/Seoul')).strftime('%Y-%m')))


def selected_year():
    value = request.args.get('year', datetime.now(ZoneInfo('Asia/Seoul')).strftime('%Y'))
    if not re.fullmatch(r'[1-9]\d{3}', value):
        raise AppError('연도는 YYYY 형식이어야 합니다.', 400)
    return value


@bp.route('/<resource>', methods=['GET', 'POST'])
@bp.route('/<resource>/<identifier>', methods=['PATCH', 'DELETE'])
def records(resource, identifier=None):
    table = RESOURCES.get(resource)
    if not table:
        raise AppError('경로를 찾을 수 없습니다.', 404)
    if request.method == 'GET':
        data = repository().read()
        rows = investment_rows(data, table) if table in CATEGORY_TABLES else data[table]
        if resource == 'asset-items':
            rows = asset_item_rows(data)
        if resource == 'budgets':
            rows = budget_rows(data, selected_month())
        if resource == 'recurring-items':
            rows = recurring_rows(data)
        if resource == 'holdings' and request.args.get('account_id'):
            rows = [r for r in rows if r['account_id'] == request.args['account_id']]
        if resource == 'dividends':
            year = selected_year()
            rows = sorted((r for r in rows if r['payment_date'][:4] == year),
                          key=lambda row: row['payment_date'], reverse=True)
        return ok(rows)
    if request.method == 'DELETE' and table not in ('budget_items', 'recurring_items', 'asset_items', 'asset_snapshots', 'liabilities', 'liability_snapshots', *CATEGORY_TABLES):
        raise AppError('이 항목은 삭제할 수 없습니다.', 405)
    value = body()
    version = value.pop('expected_version', None)
    return ok(write_record(repository(), g.request_id, table, value, request.method, identifier, version), 201 if request.method == 'POST' else 200)


@bp.patch('/holdings/batch')
def holding_batch():
    value = body(('items',))
    return ok(update_amount_batch(repository(), g.request_id, 'holdings', value.get('items')))


@bp.patch('/dividends/batch')
def dividend_amount_batch():
    value = body(('items',))
    return ok(update_amount_batch(repository(), g.request_id, 'dividends', value.get('items')))


@bp.post('/dividends/batch')
def dividend_batch():
    value = body(('payment_date', 'items'))
    return ok(create_dividend_batch(repository(), g.request_id, value.get('payment_date'), value.get('items')), 201)


@bp.get('/tax-settlement')
def tax_settlement():
    year = selected_year()
    backend = repository().backend
    if isinstance(backend, GoogleSheets):
        data = load_tax_year(backend.book, year)
        if re.fullmatch(r'[A-Za-z0-9_-]+', backend.spreadsheet_id):
            data['database_url'] = f'https://docs.google.com/spreadsheets/d/{backend.spreadsheet_id}/edit'
    else:
        data = {'year': year, 'payroll': [], 'activity': [], 'rules': [], 'summary': None}
    data.update(
        salary_estimate_years=SALARY_ESTIMATE_YEARS, salary_overtime_divisor=SALARY_OVERTIME_DIVISOR,
        pension_periods=PENSION_PERIODS,
        salary_snapshots={row['key'].removeprefix(SALARY_SNAPSHOT_PREFIX): json.loads(row['value'])
                          for row in repository().read()['settings']
                          if row['key'].startswith(SALARY_SNAPSHOT_PREFIX)},
    )
    return ok(data)


@bp.post('/tax-settlement/salary-estimate')
def tax_salary_estimate():
    values = body(('year', 'family_count', *SALARY_ESTIMATE_FIELDS))
    return ok(estimate_monthly_salary(values.get('year'), values.get('family_count'), values))


@bp.post('/tax-settlement/salary-snapshots')
def save_salary_snapshot():
    payload = body(('year', 'half', 'family_count', 'pension_base', 'expected_revision', *SALARY_ESTIMATE_FIELDS))
    expected = payload.pop('expected_revision', None)
    if expected is not None and (type(expected) is not int or expected < 0):
        raise AppError('저장한 반기 기록의 리비전을 확인하세요.', 422)
    year, half = payload.get('year'), payload.get('half')
    if half not in ('1', '2', 'all'):
        raise AppError('연간, 상반기 또는 하반기를 선택하세요.', 422)
    pension_base = payload.get('pension_base')
    if pension_base is not None and (type(pension_base) is not int or not 0 <= pension_base <= 9_000_000_000_000):
        raise AppError('기준소득월액을 원 단위 정수로 입력하세요.', 422)
    period = f'{year}-{half}'
    key = SALARY_SNAPSHOT_PREFIX + period

    def plan(raw, data):
        if (year in ('2024', '2025')) != (half == 'all'):
            raise AppError('2024·2025년은 연간, 2026년부터는 반기별로 저장하세요.', 422)
        stored = next((i for i, row in enumerate(raw['settings'][1:], 2) if row and row[0] == key), None)
        previous = json.loads(raw['settings'][stored - 1][1]) if stored is not None else None
        revision = previous.get('revision', 0) if previous is not None else None
        if expected != revision:
            raise AppError('저장한 반기 기록이 변경되었습니다. 새로고침 후 다시 시도하세요.', 409, 'salary_snapshot_conflict')
        estimate = estimate_monthly_salary(year, payload.get('family_count'), payload)
        saved = {
            'inputs': payload, 'estimate': estimate, 'revision': (revision or 0) + 1,
            'pension_rule': previous['pension_rule'] if previous is not None else PENSION_PERIODS.get(period),
            'saved_at': now(),
        }
        return [[operation('settings', stored or len(raw['settings']) + 1, {
            'key': key, 'value': json.dumps(saved), 'value_type': 'string',
            'description': '반기별 월급 실수령액 기록', 'updated_at': saved['saved_at'],
        })]], saved

    signature = ['salary_snapshot', payload] if expected is None else ['salary_snapshot', payload, expected]
    return ok(repository().mutate(g.request_id, signature, plan), 201 if expected is None else 200)


@bp.patch('/tax-settlement/<month>')
def update_tax_settlement(month):
    month = month_value(month)
    repo = repository()
    if not isinstance(repo.backend, GoogleSheets):
        raise AppError('연말정산 Google Sheets 연결이 필요합니다.', 403, 'tax_db')
    changes = body(('changes',)).get('changes')
    try:
        with repo.locked():
            edit_tax_month(repo.backend.book, month, changes, g.request_id)
    except (APIError, GoogleAuthError, OSError, RequestException, SpreadsheetNotFound) as exc:
        raise AppError('연말정산 저장을 확인하지 못했습니다. 시트 편집 권한과 연결을 확인하세요.', 503, 'tax_write') from exc
    return ok({'month': month})


@bp.delete('/tax-settlement/<month>')
def remove_tax_payment(month):
    month = month_value(month)
    repo = repository()
    if not isinstance(repo.backend, GoogleSheets):
        raise AppError('연말정산 Google Sheets 연결이 필요합니다.', 403, 'tax_db')
    payload = body(('row', 'version'))
    try:
        with repo.locked():
            delete_tax_payment(repo.backend.book, month, payload.get('row'), payload.get('version'))
    except (APIError, GoogleAuthError, OSError, RequestException, SpreadsheetNotFound) as exc:
        raise AppError('급여 기록 삭제를 확인하지 못했습니다. 시트 편집 권한과 연결을 확인하세요.', 503, 'tax_write') from exc
    return ok({'month': month})


@bp.patch('/tax-settlement/annual/<year>')
def update_tax_annual(year):
    if not re.fullmatch(r'[1-9]\d{3}', year):
        raise AppError('연도는 YYYY 형식이어야 합니다.', 400)
    repo = repository()
    if not isinstance(repo.backend, GoogleSheets):
        raise AppError('연말정산 Google Sheets 연결이 필요합니다.', 403, 'tax_db')
    payload = body(('field', 'version', 'value'))
    try:
        with repo.locked():
            edit_tax_annual(repo.backend.book, year, payload.get('field'), payload.get('version'), payload.get('value'))
    except (APIError, GoogleAuthError, OSError, RequestException, SpreadsheetNotFound) as exc:
        raise AppError('연간 공제 입력을 저장하지 못했습니다. 시트 편집 권한과 연결을 확인하세요.', 503, 'tax_write') from exc
    return ok({'year': year})


@bp.route('/maple-bosses', methods=['GET', 'POST', 'PATCH'])
def maple_bosses():
    repo = repository()
    if request.method == 'GET':
        return ok(weekly_checklist(repo.read(), current_week()))
    if request.method == 'POST':
        return ok(add_boss(repo, g.request_id, body(('name',)).get('name')), 201)
    payload = body(('id', 'week', 'cleared', 'character', 'changes', 'monthly_count', 'guild'))
    if {'changes', 'monthly_count', 'guild'} & payload.keys():
        if set(payload) - {'week', 'changes', 'monthly_count', 'guild'}:
            raise AppError('일괄 저장에는 주차와 변경 목록을 전달하세요.', 422)
        if 'monthly_count' in payload and type(payload['monthly_count']) is not int:
            raise AppError('이번 주에 잡은 월간 보스 수는 정수로 입력하세요.', 422)
        return ok(set_weekly_boss_batch(repo, g.request_id, payload.get('week'),
                                      payload.get('changes', []), payload.get('monthly_count'),
                                      payload.get('guild')))
    if 'character' in payload:
        return ok(set_weekly_boss(repo, g.request_id, payload['character'], payload.get('id'),
                                  payload.get('week'), payload.get('cleared')))
    return ok(set_cleared(repo, g.request_id, payload.get('id'), payload.get('week'), payload.get('cleared')))


@bp.patch('/maple-bosses/plan/<character>')
def maple_boss_plan(character):
    saved = save_character_plan(repository(), g.request_id, character, body(('plan',)).get('plan'))
    return ok({**saved, 'week': current_week()})


@bp.get('/dashboard')
def dashboard():
    month = selected_month()
    data = repository().read()
    return ok({'month': month, 'assets': assets_summary(data, month_end(month)), 'budget': budget_summary(data, month), 'portfolio': portfolio_summary(data, month_end(month)), 'history': [r for r in effective_closings(data) if r['status'] == 'closed']})


@bp.get('/budget-summary')
def budgets():
    return ok(budget_summary(repository().read(), selected_month(), request.args.get('category')))


@bp.post('/budgets/<month>/copy')
def copy(month):
    value = body(('source_month', 'expected_version'))
    return ok(copy_budget(repository(), g.request_id, month_value(month), value.get('source_month'), value.get('expected_version')), 201)


@bp.post('/budgets/<month>/save-template')
def save_template(month):
    body(())
    return ok(save_recurring_from_budget(repository(), g.request_id, month_value(month)), 201)


@bp.post('/budgets/<month>/load-template')
def load_template(month):
    body(())
    return ok(load_recurring_budget(repository(), g.request_id, month_value(month)), 201)


@bp.get('/assets')
def assets():
    cutoff = date_value(request.args.get('date', datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat()))
    data = repository().read()
    return ok({**assets_summary(data, cutoff), 'lease_budget': lease_budget(data, cutoff[:7]),
               'balance_groups': asset_balance_groups(data, cutoff), 'deposit_assets': deposit_assets(data)})


def investment_filters(*, allow_portfolio_groups=False):
    account_id = request.args.get('account_id')
    category = request.args.get('investment_category')
    if category and (not account_id or len(category) > 200 or (not allow_portfolio_groups and category not in TOSS_CATEGORIES)):
        raise AppError('계좌와 유효한 투자 분류를 선택하세요.', 400)
    return {'account_id': account_id, 'category': category}


@bp.get('/portfolio-summary')
def portfolio():
    return ok(portfolio_summary(repository().read(), **investment_filters(allow_portfolio_groups=True)))


@bp.get('/dividend-years')
def dividend_years():
    rows = repository().read()['dividends']
    years = {row['payment_date'][:4] for row in rows}
    return ok(sorted((year for year in years if re.fullmatch(r'[1-9]\d{3}', year)), reverse=True))


@bp.get('/dividend-summary')
def dividends():
    year = selected_year()
    month = request.args.get('month')
    if month and month_value(month)[:4] != year:
        raise AppError('지급 월이 조회 연도와 일치하지 않습니다.', 400)
    group = request.args.get('dividend_group')
    if group and group not in DIVIDEND_GROUPS:
        raise AppError('배당 구분을 확인하세요.', 400)
    return ok(dividend_summary(repository().read(), year, month=month, dividend_group=group,
                               symbol=request.args.get('symbol'), **investment_filters()))


@bp.get('/closings')
@bp.get('/closings/<month>')
def closings(month=None):
    data = repository().read()
    if month:
        month_value(month)
        rows = [r for r in data['monthly_closings'] if r['month'] == month]
        ids = {r['closing_id'] for r in rows}
        details = [r for r in data['closing_details'] if r['closing_id'] in ids]
        snapshots = {}
        for row in rows:
            snapshot = saved_comparison(details, row['closing_id'])
            if snapshot is not None:
                snapshots[row['closing_id']] = snapshot
        return ok({'items': closing_balance_rows(rows, details),
                   'details': [r for r in details if r['item_type'] not in (SNAPSHOT_TYPE, CLOSING_LOAN_TOTAL, CLOSING_ACCOUNT_DETAIL)],
                   'snapshots': snapshots})
    return ok(closing_balance_rows(data['monthly_closings'], data['closing_details']))


@bp.post('/closings/<month>/preview')
def preview(month):
    body(('expected_version',))
    return ok(close_preview(repository().read(fresh=True), month_value(month)))


@bp.post('/closings/<month>/finalize')
def close(month):
    return ok(finalize(repository(), g.request_id, month_value(month), body(('expected_version', 'data_hash'))))


@bp.post('/closings/<month>/actual-preview')
def preview_actual_closing(month):
    body(())
    repo = repository()
    if not isinstance(repo.backend, GoogleSheets):
        raise AppError('실제 거래 백업 연동이 필요합니다.', 403, 'actuals_disabled')
    with repo.locked():
        return ok(actual_preview(repo.read(fresh=True), repo.backend.book, month_value(month)))


@bp.post('/closings/<month>/actual-finalize')
def finalize_actual_closing(month):
    repo = repository()
    if not isinstance(repo.backend, GoogleSheets):
        raise AppError('실제 거래 백업 연동이 필요합니다.', 403, 'actuals_disabled')
    return ok(save_actual_closing(repo, g.request_id, month_value(month),
                                  body(('expected_version', 'data_hash', 'memo'))))


@bp.patch('/closings/<month>/memo')
def revise_closing_memo(month):
    return ok(save_actual_closing(repository(), g.request_id, month_value(month),
                                  body(('expected_version', 'memo')), memo_only=True))


@bp.post('/closings/<month>/reopen')
def reopen_month(month):
    return ok(reopen(repository(), g.request_id, month_value(month), body(('expected_version',))))


@bp.get('/net-worth/history')
def history():
    return ok(sorted([r for r in effective_closings(repository().read()) if r['status'] == 'closed'], key=lambda r: r['month']))


def settings_version(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


@bp.route('/settings', methods=['GET', 'PATCH'])
def settings():
    if request.method == 'GET':
        rows = visible_settings(repository().read())
        deployment = deployment_config()
        backup = {}
        if request.args.get('include_backup') == '1':
            backend = repository().backend
            if isinstance(backend, GoogleSheets) and re.fullmatch(
                    r'[A-Za-z0-9_-]+', current_app.config['CLEV_BACKUP_FOLDER_ID']):
                try:
                    backup['clev_backup'] = last_imported_backup(backend.book)
                except (AppError, APIError, GoogleAuthError, OSError, RequestException, SpreadsheetNotFound):
                    backup['clev_backup_unavailable'] = True
        runtime = current_app.extensions['deployment_runtime']
        commits = {'running_commit': runtime['commit'], 'running_committed_at': runtime.get('committed_at', '')}
        if request.args.get('include_deployment') == '1':
            commits['latest_deployment'] = latest_branch_commit()
        return ok({**backup, **commits, 'items': rows, 'version': settings_version(rows),
                   'writes_enabled': current_app.config['WRITES_ENABLED'], 'backend': current_app.config['DATA_BACKEND'],
                   'timezone': 'Asia/Seoul', 'base_currency': 'KRW', 'update_branch': deployment['branch'],
                   'update_missing': deployment['missing']})
    value = body(('expected_version', 'display_name'))
    name = value.get('display_name')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
        raise AppError('표시 이름은 1~100자입니다.')
    def plan(raw, data):
        if value.get('expected_version') != settings_version(visible_settings(data)):
            raise AppError('설정이 변경되었습니다. 새로고침하세요.', 409)
        row = next((i for i, r in enumerate(raw['settings'][1:], 2) if r and r[0] == 'display_name'), len(raw['settings']) + 1)
        record = dict(key='display_name', value=name.strip(), value_type='string', description='웹앱 표시 이름', updated_at=now())
        return [[operation('settings', row, record)]], record
    return ok(repository().mutate(g.request_id, ['settings', value], plan))


@bp.route('/actual-transactions', methods=['GET', 'POST', 'PATCH'])
def actual_transactions():
    repo = repository()
    folder = current_app.config['CLEV_BACKUP_FOLDER_ID']
    if not isinstance(repo.backend, GoogleSheets) or not re.fullmatch(r'[A-Za-z0-9_-]+', folder):
        raise AppError('ClevMoney 백업 연동이 설정되지 않았습니다.', 403, 'actuals_disabled')
    if request.method == 'POST':
        if body(('confirm',)).get('confirm') is not True:
            raise AppError('최신 백업 가져오기를 확인해 주세요.', 400, 'import_unconfirmed')
        item, rows = download_latest(repo.backend.credentials, folder)
    try:
        with repo.locked():
            book = repo.backend.book
            if request.method == 'POST':
                return ok(publish(book, item, rows))
            month = selected_month()
            if request.method == 'PATCH':
                value = body(('source_id', 'selected'))
                return ok(set_event(repo, g.request_id, month, value.get('source_id'), value.get('selected'),
                                    lambda: monthly_actuals(book, month)))
            events = selected_events(repo.read())
            actuals = monthly_actuals(book, month)
            for row in actuals['items']:
                row['event_expense'] = row['flow_type'] == 'expense' and row['source_id'] in events
            return ok(actuals)
    except (APIError, GoogleAuthError, OSError, RequestException, SpreadsheetNotFound) as exc:
        error = exc if isinstance(exc, APIError) else exc.__cause__
        status = error.response.status_code if isinstance(error, APIError) else None
        if status == 403:
            raise AppError('실제 거래 탭에 접근할 수 없습니다. 서비스 계정의 시트 권한을 확인하세요.', 503, 'actuals_permission') from None
        raise AppError('실제 거래 시트에 연결할 수 없습니다. 잠시 후 다시 확인하세요.', 503, 'actuals_unavailable') from None


@bp.get('/backup')
def backup():
    response = jsonify({'schema_version': 2, 'exported_at': now(), 'tables': repository().read(fresh=True)})
    response.headers['Content-Disposition'] = 'attachment; filename=finance-backup.json'
    return response
