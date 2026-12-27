"""Year-end payroll estimate using the configured Sheets rule rows."""
from collections import defaultdict
from hashlib import sha256
import json
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

from gspread.exceptions import APIError

from .schema import AppError
from .withholding import TABLE_SOURCE, apply_withholding_estimates

LEGACY_PAYROLL_FIELDS = ('tax_year month payment_type payment_label base_salary overtime_pay other_pay gross_pay '
                  'tax_free_meals national_pension health_insurance long_term_care health_adjustment '
                  'care_adjustment employment_insurance income_tax local_income_tax company_loan_deduction '
                  'total_deductions net_pay source_row note').split()
PAYROLL_FIELDS = [*LEGACY_PAYROLL_FIELDS, 'exclude_from_settlement']
LEGACY_MONTH_FIELDS = ('tax_year month shinhan_credit samsung_credit shinhan_welfare shinhan_debit transit shinhan_points '
                'samsung_discount transit_discount k_pass hyundai_department lease_interest lease_prepayment source_row').split()
MONTH_CARD_FIELDS = ['cash_receipts', 'traditional_market', 'culture_spending']
CARD_SPECIAL_CATEGORIES = ('market', 'transit', 'culture')
CARD_SPECIAL_FIELDS = [f'{method}_{category}' for method in ('credit', 'debit')
                       for category in CARD_SPECIAL_CATEGORIES]
# Column P is reserved for the retired taxi field on existing workbooks.
MONTH_FIELDS = [*LEGACY_MONTH_FIELDS, '', *MONTH_CARD_FIELDS, *CARD_SPECIAL_FIELDS]
CARD_SOURCE = 'https://www.law.go.kr/법령/조세특례제한법/제126조의2'
RULE_FIELDS = 'tax_year rule_key lower_krw upper_krw rate base_krw limit_krw source_url note'.split()
ANNUAL_RANGE = "'tax_annual'!A:C"
ANNUAL_INPUTS = {
    'personal_count': ('기본공제 인원', '공제대상 인원(본인 포함)', 1),
    'personal_extra': ('추가 인적공제', '해당 요건별 추가 인적공제액', 0),
    'housing_deduction': ('주택마련저축 공제 기초 입력', '공제 대상 저축 납입액', 0),
    'venture': ('벤처기업출자 공제', '확정된 벤처기업출자 소득공제액', 0),
    'deduction_excess': ('소득공제 종합한도초과액', '확정된 종합한도 초과액', 0),
    'tax_reduction': ('세액감면', '확정된 세액감면액', 0),
    'special_paid': ('납부특례세액', '실제 납부특례세액', 0),
    'pension_account': ('연금계좌 납입액', '공제 대상 연금계좌 납입액', 0),
    'education': ('교육비', '공제 대상 교육비 지출액', 0),
    'donation': ('기부금', '올해 납부한 적격 종교단체 기부금', 0),
    'donation_carry_in': ('기부금 전년 이월 잔액', '유효기간 내 과거 이월 기부금 합계', 0),
    'donation_applied': ('기부금 올해 적용 요청액', '비우면 한도 내에서 최대 적용', 0),
    'insurance': ('보험료', '공제 대상 보장성 보험료 납입액', 0),
    'medical': ('의료비', '총급여 기준 차감 전 공제 대상 의료비 지출액', 0),
    'rent': ('월세액', '공제 대상 월세 납부액', 0),
}
RANGES = ("'tax_payroll'", "'tax_monthly_items'", ANNUAL_RANGE, "'tax_rules'!A:I")
DEDUCTIONS = PAYROLL_FIELDS[9:18]
EDITABLE = {
    'payroll': ('tax_payroll', PAYROLL_FIELDS, [*PAYROLL_FIELDS[4:7], PAYROLL_FIELDS[8], *DEDUCTIONS, 'exclude_from_settlement']),
    'activity': ('tax_monthly_items', MONTH_FIELDS, [*LEGACY_MONTH_FIELDS[2:-1], *MONTH_CARD_FIELDS, *CARD_SPECIAL_FIELDS]),
}
NTS_TAX_FLOW = 'https://www.nts.go.kr/nts/cm/cntnts/cntntsView.do?mi=6444&cntntsId=7870'


def decimal(value):
    try:
        result = Decimal(str(value)) if value not in ('', None) else Decimal(0)
        if not result.is_finite():
            raise ValueError
        return result
    except (InvalidOperation, ValueError):
        raise AppError('연말정산 DB의 금액 또는 세율을 확인하세요.', 422, 'tax_value') from None


def whole(value):
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def records(values, fields):
    if not values or values[0] != fields:
        raise AppError('연말정산 DB의 탭과 헤더를 확인하세요.', 503, 'tax_schema')
    return [dict(zip(fields, row + [''] * (len(fields) - len(row)))) for row in values[1:] if row and row[0] != '']


def card_deductions(gross, credit, debit, cash, special, rule_for, *, transit=0, culture=0, culture_rate=Decimal(0)):
    threshold = gross * decimal(rule_for('card_threshold')['rate'])
    remaining_threshold = threshold
    special_rate = decimal(rule_for('traditional_transit')['rate'])
    amounts = {}
    for key, amount, rate in (
        ('credit_card', credit, decimal(rule_for('credit_card')['rate'])),
        ('debit_card', debit, decimal(rule_for('debit_card')['rate'])),
        ('cash_receipt', cash, decimal(rule_for('cash_receipt')['rate'])),
        ('culture_spending', culture, culture_rate),
        ('traditional_market', special, special_rate),
        ('public_transit', transit, special_rate),
    ):
        eligible_amount = max(0, amount - remaining_threshold)
        remaining_threshold = max(0, remaining_threshold - max(0, amount))
        amounts[key] = eligible_amount * rate
    subtotal = sum(amounts.values())
    general_limit = decimal(rule_for('card_cap', gross)['base_krw'])
    general = min(subtotal, general_limit)
    special_limit = (max(0, special) + max(0, transit)) * special_rate + max(0, culture) * culture_rate
    additional = min(subtotal - general, special_limit,
                     decimal(rule_for('card_additional_cap', gross)['base_krw']))
    ordinary = sum(amounts[key] for key in ('credit_card', 'debit_card', 'cash_receipt'))
    return {'general': general, 'additional': additional, 'total': general + additional,
            'threshold': threshold, 'general_limit': general_limit, 'ordinary_subtotal': ordinary,
            'special_in_general': max(Decimal(0), general - ordinary), **amounts}


def donation_allocation(earned, rule, current, carry_in, requested):
    limit = max(0, whole(earned * decimal(rule['base_krw'])))
    carried = whole(carry_in)
    available = whole(current) + carried
    maximum = min(available, limit)
    applied = maximum if requested in (None, '') else min(maximum, whole(decimal(requested)))
    carried_applied = min(carried, applied)
    return {
        'limit': limit, 'maximum': maximum, 'applied': applied,
        'carry_applied': carried_applied, 'current_applied': applied - carried_applied,
        'limit_excess': available - maximum, 'unapplied': available - applied,
    }


def calculate(payroll, activity, rules, inputs, applied=None):
    by_key = defaultdict(list)
    for rule in rules:
        by_key[rule['rule_key']].append(rule)

    def use_rule(rule, track):
        if applied is not None and track:
            applied.add(id(rule))
        return rule

    def rule_for(key, amount=None, *, track=True):
        candidates = by_key[key]
        if amount is None:
            if len(candidates) == 1:
                return use_rule(candidates[0], track)
        else:
            for rule in sorted(candidates, key=lambda entry: decimal(entry['lower_krw'])):
                if amount >= decimal(rule['lower_krw']) and (
                        rule['upper_krw'] in ('', None) or amount <= decimal(rule['upper_krw'])):
                    return use_rule(rule, track)
        raise AppError('귀속연도의 공제·세율 기준을 확인하세요.', 422, 'tax_rule_missing')

    def rate(key, amount=None):
        return decimal(rule_for(key, amount)['rate'])

    def band(key, amount):
        rule = rule_for(key, amount)
        return decimal(rule['base_krw']) + (amount - decimal(rule['lower_krw'])) * decimal(rule['rate'])

    def payroll_sum(field):
        return sum((decimal(row[field]) for row in payroll), Decimal(0))

    def activity_sum(*fields):
        return sum((decimal(row[field]) for row in activity for field in fields), Decimal(0))

    def entered(label, default=0):
        value = inputs.get(label)
        return decimal(default if value in (None, '') else value)

    gross = payroll_sum('gross_pay')
    earned_deduction = min(decimal(rule_for('earned_income_deduction', gross)['limit_krw']),
                           band('earned_income_deduction', gross))
    earned = gross - earned_deduction
    personal_unit = decimal(rule_for('personal_deduction')['base_krw'])
    people = entered('기본공제 인원', 1)
    if people < 1 or people != whole(people):
        raise AppError('기본공제 인원은 본인 포함 1명 이상의 정수로 입력하세요.', 422, 'tax_people')
    personal = personal_unit * people
    personal_extra = entered('추가 인적공제')
    insurance_paid = {
        'national_pension': payroll_sum('national_pension'),
        'health_insurance': payroll_sum('health_insurance') + payroll_sum('health_adjustment'),
        'long_term_care': payroll_sum('long_term_care') + payroll_sum('care_adjustment'),
        'employment_insurance': payroll_sum('employment_insurance'),
    }
    social = sum(insurance_paid.values())
    housing = rule_for('housing_savings', track=False)
    housing_eligible = gross <= decimal(housing['upper_krw'])
    use_rule(housing, housing_eligible)
    housing_paid = entered('주택마련저축 공제 기초 입력')
    housing_deduction = (min(housing_paid, decimal(housing['limit_krw'])) * decimal(housing['rate'])
                         if housing_eligible else Decimal(0))
    lease = rule_for('lease_repayment')
    lease_interest = activity_sum('lease_interest')
    lease_prepayment = activity_sum('lease_prepayment')
    lease_deduction = (lease_interest + lease_prepayment) * decimal(lease['rate'])
    lease_limit = decimal(lease['limit_krw'])
    lease_deduction = min(lease_deduction, lease_limit)
    housing_deduction = min(housing_deduction, lease_limit - lease_deduction)
    adjusted = earned - personal - personal_extra - social - lease_deduction

    def monthly_or_annual(field, annual_label):
        if any(row.get(field) not in ('', None) for row in activity):
            return activity_sum(field)
        return entered(annual_label)

    culture_rule = rule_for('culture_spending', track=False) if by_key['culture_spending'] else None
    culture_allowed = culture_rule and gross <= decimal(culture_rule['upper_krw'])
    if culture_allowed:
        use_rule(culture_rule, True)
    categories = CARD_SPECIAL_CATEGORIES if culture_allowed else CARD_SPECIAL_CATEGORIES[:2]
    credit = max(Decimal(0), activity_sum('shinhan_credit', 'samsung_credit', 'shinhan_welfare')
                 - activity_sum(*(f'credit_{category}' for category in categories)))
    debit = max(Decimal(0), activity_sum('shinhan_debit')
                - activity_sum(*(f'debit_{category}' for category in categories)))
    cash_total = monthly_or_annual('cash_receipts', '현금 사용액')
    cash_special = sum(
        min(max(0, decimal(row['cash_receipts'])),
            max(0, decimal(row['traditional_market'])
                + (decimal(row['culture_spending']) if culture_allowed else 0)))
        for row in activity
    )
    cash = cash_total - cash_special
    market = monthly_or_annual('traditional_market', '전통시장 사용액') + activity_sum('credit_market', 'debit_market')
    transit = activity_sum('transit', 'credit_transit', 'debit_transit')
    culture = activity_sum('culture_spending', 'credit_culture', 'debit_culture') if culture_allowed else Decimal(0)
    card = card_deductions(
        gross, credit, debit, cash, market, rule_for, transit=transit, culture=culture,
        culture_rate=decimal(culture_rule['rate']) if culture_allowed else Decimal(0),
    )
    other_deductions = housing_deduction + card['total'] + entered('벤처기업출자 공제')
    deduction_excess = entered('소득공제 종합한도초과액')
    tax_base = max(0, whole(adjusted - other_deductions + deduction_excess))
    calculated = whole(band('income_tax', tax_base))

    low = rule_for('earned_credit_low', track=False)
    work_credit = (calculated * rate('earned_credit_low') if calculated <= decimal(low['upper_krw'])
                   else band('earned_credit_high', calculated))
    cap = max(decimal(rule_for('earned_credit_cap', gross)['limit_krw']), band('earned_credit_cap', gross))
    work_credit = min(work_credit, cap)

    pension = rule_for('pension_credit', gross)
    donation = rule_for('donation_credit')
    donation_amounts = donation_allocation(
        earned, donation, entered('기부금'), entered('기부금 전년 이월 잔액'), inputs.get('기부금 올해 적용 요청액'),
    )
    insurance = rule_for('insurance_credit')
    medical = rule_for('medical_credit')
    credit_breakdown = {
        'earned_income': work_credit,
        'pension_account': min(entered('연금계좌 납입액'), decimal(pension['limit_krw'])) * decimal(pension['rate']),
        'education': entered('교육비') * rate('education_credit'),
        'donation': donation_amounts['applied'] * decimal(donation['rate']),
        'insurance': min(entered('보험료'), decimal(insurance['limit_krw'])) * decimal(insurance['rate']),
        'medical': max(0, entered('의료비') - gross * decimal(medical['base_krw'])) * decimal(medical['rate']),
        'rent': entered('월세액') * rate('rent_credit'),
    }
    credits = sum(credit_breakdown.values())
    reduction = entered('세액감면')
    due = max(0, whole(calculated - reduction - credits))
    local_due = whole(due * rate('local_income_tax'))
    paid, local_paid = payroll_sum('income_tax'), payroll_sum('local_income_tax')
    special_paid = entered('납부특례세액')
    refund = 10 * (whole((paid + special_paid - due) / 10) + whole((local_paid - local_due) / 10))
    return dict(gross_pay=whole(gross), earned_deduction=whole(earned_deduction), earned_income=whole(earned),
                personal_deduction=whole(personal), personal_extra=whole(personal_extra), social_deduction=whole(social),
                lease_deduction=whole(lease_deduction), housing_deduction=whole(housing_deduction),
                other_deductions=whole(other_deductions), deduction_excess=whole(deduction_excess),
                adjusted_income=whole(adjusted), card_deduction=whole(card['total']), tax_base=tax_base,
                personal_unit=whole(personal_unit), personal_count=whole(people),
                insurance_breakdown={key: whole(value) for key, value in insurance_paid.items()},
                card_threshold=whole(card['threshold']), lease_limit=whole(lease_limit),
                lease_interest=whole(lease_interest), lease_prepayment=whole(lease_prepayment),
                card_general=whole(card['general']), card_additional=whole(card['additional']),
                card_breakdown={'credit_usage': whole(credit), 'debit_usage': whole(debit), 'cash_usage': whole(cash),
                                'cash_total_usage': whole(cash_total), 'cash_special_usage': whole(cash_special),
                                'market_usage': whole(market), 'transit_usage': whole(transit),
                                'culture_usage': whole(culture),
                                **{key: whole(card[key]) for key in (
                    'credit_card', 'debit_card', 'cash_receipt', 'ordinary_subtotal', 'general_limit', 'special_in_general',
                    'traditional_market', 'public_transit', 'culture_spending')}},
                calculated_tax=calculated, tax_reduction=whole(reduction), credits=whole(credits),
                credit_breakdown={key: whole(value) for key, value in credit_breakdown.items()},
                donation_breakdown=donation_amounts,
                decided_tax=due, local_tax=local_due,
                prepaid_tax=whole(paid + local_paid), special_paid=whole(special_paid), refund=refund)


def read_tax_ranges(book, ranges):
    try:
        result = book.values_batch_get(ranges, params={'valueRenderOption': 'UNFORMATTED_VALUE'})
    except APIError as exc:
        raise AppError('연말정산 DB를 불러오지 못했습니다. 시트 구성과 접근 권한을 확인하세요.', 503, 'tax_db') from exc
    return [item.get('values', []) for item in result['valueRanges']]


def annual_input_state(rows, year):
    legacy, overrides = {}, {}
    prefix = f'app:annual:{year}:'
    for index, row in enumerate(rows[1:], 2):
        if len(row) < 2:
            continue
        label, value = row[:2]
        if isinstance(label, str) and label.startswith('app:annual:'):
            field = label.removeprefix(prefix)
            if field in ANNUAL_INPUTS:
                if field in overrides:
                    raise AppError('연말정산 연간 입력 행에 중복 항목이 있습니다.', 503, 'tax_schema')
                overrides[field] = (index, value)
        else:
            legacy[label] = value
    annual = legacy if str(legacy.get('귀속 연도')) == year else {}
    inputs = {}
    for field, (label, basis, minimum) in ANNUAL_INPUTS.items():
        row, override = overrides.get(field, (None, None))
        optional = field == 'donation_applied'
        if optional and override == 'auto':
            annual.pop(label, None)
        elif override not in (None, ''):
            annual[label] = override
        value = annual.get(label)
        inputs[field] = {
            'label': label, 'basis': basis, 'minimum': minimum,
            'value': whole(decimal(value)) if value not in (None, '') else (None if optional else minimum),
            'version': sha256(json.dumps([value, row], ensure_ascii=False).encode()).hexdigest(),
        }
    return annual, inputs, overrides


def edit_tax_annual(book, year, field, version, value):
    if not isinstance(field, str) or field not in ANNUAL_INPUTS:
        raise AppError('직접 수정할 수 있는 공제 근거액을 선택하세요.', 422)
    minimum = ANNUAL_INPUTS[field][2]
    if field == 'donation_applied' and value is None:
        value = 'auto'
    elif type(value) is not int or not minimum <= value <= 9_000_000_000_000:
        raise AppError('공제 근거액은 허용 범위의 정수로 입력하세요.', 422)
    rows = read_tax_ranges(book, (ANNUAL_RANGE,))[0]
    if not rows or len(rows[0]) < 2:
        raise AppError('연말정산 연간 입력 탭의 헤더를 확인하세요.', 503, 'tax_schema')
    _, inputs, overrides = annual_input_state(rows, year)
    row, override = overrides.get(field, (None, None))
    if override == value:
        return
    if version != inputs[field]['version']:
        raise AppError('공제 입력값이 변경되었습니다. 새로고침 후 다시 시도하세요.', 409, 'tax_conflict')
    if row is None:
        book.values_append(ANNUAL_RANGE, params={'valueInputOption': 'RAW', 'insertDataOption': 'INSERT_ROWS'},
                           body={'values': [[f'app:annual:{year}:{field}', value]]})
    else:
        book.values_update(f"'tax_annual'!B{row}", params={'valueInputOption': 'RAW'}, body={'values': [[value]]})


def load_tax_year(book, year):
    source = read_tax_ranges(book, RANGES)
    def editable_rows(kind, values):
        return [{**row, 'edit_row': index, 'edit_version': row_version(row, EDITABLE[kind][1])}
                for index, row in indexed_tax_rows(values, kind).items()]

    payroll = editable_rows('payroll', source[0])
    activity = editable_rows('activity', source[1])
    rules = records(source[3], RULE_FIELDS)
    payroll, activity, rules = [[row for row in rows if str(row['tax_year']) == year]
                                for rows in (payroll, activity, rules)]
    if year == '2026' and rules and not any(rule['rule_key'] == 'culture_spending' for rule in rules):
        rules.append(dict(zip(RULE_FIELDS, [
            2026, 'culture_spending', 0, 70_000_000, '0.30', '', '', CARD_SOURCE,
            '총급여 7천만 원 이하의 적격 문화체육 사용액',
        ])))
    for row in payroll:
        row['gross_pay'] = whole(sum(decimal(row[key]) for key in PAYROLL_FIELDS[4:7]))
        row['total_deductions'] = whole(sum(decimal(row[key]) for key in DEDUCTIONS))
        row['net_pay'] = whole(row['gross_pay'] + decimal(row['tax_free_meals']) - row['total_deductions'])
    for row in payroll + activity:
        for key, value in row.items():
            if key not in ('', 'tax_year', 'month', 'payment_type', 'payment_label', 'source_row', 'note', 'edit_row', 'edit_version'):
                row[key] = whole(decimal(value)) if value not in (None, '') else None
    for row in activity:
        row.pop('')
    annual, annual_fields, _ = annual_input_state(source[2], year)
    applied = set()
    included_payroll = [row for row in payroll if row['exclude_from_settlement'] != 1]
    summary = calculate(included_payroll, activity, rules, annual, applied) if included_payroll and rules else None
    withholding = None
    if year == '2026':
        family_count = decimal(annual.get('간이세액표 공제대상가족 수') or annual.get('기본공제 인원') or 1)
        if family_count == whole(family_count) and 1 <= family_count <= 11:
            withholding = {'family_count': int(family_count), 'source_url': TABLE_SOURCE}
            apply_withholding_estimates(payroll, int(family_count))
    for row in payroll:
        if row['payment_type'] != 'extra':
            row.pop('other_pay')
    rules = [{**rule, 'applied': id(rule) in applied} for rule in rules]
    return {'year': year, 'payroll': payroll, 'activity': activity, 'rules': rules,
            'summary': summary, 'withholding': withholding, 'annual_fields': annual_fields, 'annual_inputs_available': bool(annual), 'method_url': NTS_TAX_FLOW}


def indexed_tax_rows(values, kind):
    fields = EDITABLE[kind][1]
    header = values[0] if values else []
    if kind == 'activity' and len(header) > len(LEGACY_MONTH_FIELDS) and header[len(LEGACY_MONTH_FIELDS)] == 'taxi':
        header = [*header[:len(LEGACY_MONTH_FIELDS)], '', *header[len(LEGACY_MONTH_FIELDS) + 1:]]
    legacy_month_headers = (LEGACY_MONTH_FIELDS, MONTH_FIELDS[:len(LEGACY_MONTH_FIELDS) + 1],
                            MONTH_FIELDS[:-len(CARD_SPECIAL_FIELDS)])
    legacy = (kind == 'activity' and header in legacy_month_headers) or (
        kind == 'payroll' and header == LEGACY_PAYROLL_FIELDS)
    legacy_width = max(len(header), len(LEGACY_MONTH_FIELDS) + 1) if kind == 'activity' else len(header)
    if header != fields and not (legacy and all(len(row) <= legacy_width for row in values[1:])):
        raise AppError('연말정산 DB의 탭과 헤더를 확인하세요.', 503, 'tax_schema')
    return {index: dict(zip(fields, row + [''] * (len(fields) - len(row))))
            for index, row in enumerate(values[1:], 2) if row and row[0] != ''}


def row_version(row, fields):
    return sha256(json.dumps([row.get(key, '') for key in fields if key], ensure_ascii=False).encode()).hexdigest()


def delete_tax_payment(book, month, index, version):
    if type(index) is not int or index < 2 or not isinstance(version, str) or len(version) != 64:
        raise AppError('삭제할 급여 기록을 확인하세요.')
    values, = read_tax_ranges(book, RANGES[:1])
    rows = indexed_tax_rows(values, 'payroll')
    tab, fields, _ = EDITABLE['payroll']
    source_column = fields.index('source_row')
    marker = f'deleted:{month}:{version}:'
    raw = values[index - 1] if index <= len(values) else []
    if raw and raw[0] == '' and len(raw) > source_column and str(raw[source_column]).startswith(marker):
        return
    row = rows.get(index)
    if row is None or row['month'] != month or row_version(row, fields) != version:
        raise AppError('급여 기록이 변경되었습니다. 새로고침 후 다시 시도하세요.', 409, 'tax_conflict')
    metadata = book.fetch_sheet_metadata(params={'fields': 'sheets(properties(sheetId,title))'})
    sheet_id = next(entry['properties']['sheetId'] for entry in metadata['sheets']
                    if entry['properties']['title'] == tab)
    # Reserve the row index so edits to neighboring payments retain their targets.
    creation_marker = str(row['source_row'])
    marker += creation_marker if creation_marker.startswith('app:') else ''
    book.batch_update({'requests': [{'updateCells': {
        'range': {'sheetId': sheet_id, 'startRowIndex': index - 1, 'endRowIndex': index,
                  'startColumnIndex': 0, 'endColumnIndex': len(values[0])},
        'rows': [{'values': [{} for _ in range(source_column)]
                  + [{'userEnteredValue': {'stringValue': marker}}]}],
        'fields': 'userEnteredValue',
    }}]})


def edit_tax_month(book, month, changes, request_id=None):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 50:
        raise AppError('수정할 급여 또는 참고 항목을 선택하세요.')
    source = dict(zip(EDITABLE, read_tax_ranges(book, RANGES[:2])))
    metadata = book.fetch_sheet_metadata(params={'fields': 'sheets(properties(sheetId,title,gridProperties(rowCount,columnCount)))'})
    tabs = {entry['properties']['title']: entry['properties'] for entry in metadata['sheets']}
    writes, extensions = [], {}
    seen = set()
    header_writes = {}
    for change in changes:
        if not isinstance(change, dict):
            raise AppError('연말정산 입력을 확인하세요.')
        kind, index = change.get('kind'), change.get('row')
        values = change.get('values')
        if (not isinstance(kind, str) or kind not in EDITABLE or type(index) is not int or index < 0
                or (kind, index) in seen or not isinstance(values, dict) or not values):
            raise AppError('연말정산 입력을 확인하세요.')
        label = change.get('payment_label')
        extra = 'payment_label' in change
        if extra and (kind != 'payroll' or index != 0 or not request_id
                      or not isinstance(label, str) or not 1 <= len(label.strip()) <= 100):
            raise AppError('별도지급 항목명을 1~100자로 입력하세요.')
        seen.add((kind, index))
        tab, fields, editable = EDITABLE[kind]
        if set(values) - set(editable) or any(
                v is not None and (type(v) is not int or abs(v) > 9_000_000_000_000) for v in values.values()):
            raise AppError('수정 가능한 금액은 원 단위 정수로 입력하세요.')
        if 'exclude_from_settlement' in values and (index == 0 or values['exclude_from_settlement'] not in (0, 1)):
            raise AppError('기존 급여 기록의 연말정산 제외 여부를 확인하세요.')
        values = {key: '' if value is None else value for key, value in values.items()}
        rows = indexed_tax_rows(source[kind], kind)
        if kind == 'payroll':
            is_extra = extra or (index in rows and rows[index]['payment_type'] == 'extra')
            if 'other_pay' in values and not is_extra:
                raise AppError('기타 지급액은 별도지급 항목에 입력하세요.')
            if is_extra and values.keys() & {'base_salary', 'overtime_pay'}:
                raise AppError('기본급과 연근수당은 정기급여 항목에 입력하세요.')
        sheet = tabs[tab]
        if index:
            current = rows.get(index)
            if current is None or current['month'] != month:
                raise AppError('수정할 기록을 찾지 못했습니다. 새로고침하세요.', 409, 'tax_conflict')
            values = {key: value for key, value in values.items() if value != current[key]}
            if not values:
                continue
            if change.get('version') != row_version(current, fields):
                raise AppError('다른 변경이 있습니다. 새로고침 후 다시 시도하세요.', 409, 'tax_conflict')
        else:
            if extra:
                fingerprint = sha256(json.dumps([month, label.strip(), values], sort_keys=True).encode()).hexdigest()
                prefix = f'app:{request_id}:'
                source_column = fields.index('source_row')
                markers = (str(row[source_column]) for row in source[kind][1:] if len(row) > source_column)
                creation_markers = (marker.split(':', 3)[-1] if marker.startswith('deleted:') else marker
                                    for marker in markers)
                prior = next((marker for marker in creation_markers if marker.startswith(prefix)), None)
                if prior == prefix + fingerprint:
                    continue
                if prior:
                    raise AppError('이미 다른 별도지급 요청에 사용한 요청 ID입니다.', 409, 'tax_conflict')
                values['source_row'] = prefix + fingerprint
            existing = not extra and any(row['month'] == month and (kind == 'activity' or row['payment_type'] == 'regular')
                           for row in rows.values())
            if existing:
                raise AppError('이미 해당 월 기록이 있습니다. 새로고침하세요.', 409, 'tax_conflict')
            index = len(source[kind]) + 1
            values.update(tax_year=int(month[:4]), month=month)
            if kind == 'payroll':
                values.update(payment_type='extra' if extra else 'regular', payment_label=label.strip() if extra else '정기급여',
                              gross_pay=f'=SUM(E{index}:G{index})', total_deductions=f'=SUM(J{index}:R{index})',
                              net_pay=f'=H{index}+I{index}-S{index}')
        sheet_id = sheet['sheetId']
        if index > sheet['gridProperties']['rowCount']:
            extensions[sheet_id] = index - sheet['gridProperties']['rowCount']
        header_width = len(source[kind][0])
        if kind == 'activity':
            header_width = max(header_width, len(LEGACY_MONTH_FIELDS) + 1)
        missing_fields = fields[header_width:]
        if sheet_id not in header_writes and values.keys() & set(missing_fields):
            header_requests = header_writes[sheet_id] = []
            grid_width = sheet['gridProperties']['columnCount']
            if grid_width < len(fields):
                header_requests.append({'appendDimension': {
                    'sheetId': sheet_id, 'dimension': 'COLUMNS', 'length': len(fields) - grid_width,
                }})
            header_requests.append({'updateCells': {
                'start': {'sheetId': sheet_id, 'rowIndex': 0, 'columnIndex': header_width},
                'rows': [{'values': [{'userEnteredValue': {'stringValue': key}} for key in missing_fields]}],
                'fields': 'userEnteredValue',
            }})
        for key, value in values.items():
            cell = ({'numberValue': value} if type(value) is int else
                    {'formulaValue' if key in ('gross_pay', 'total_deductions', 'net_pay') else 'stringValue': value})
            writes.append({'updateCells': {
                'start': {'sheetId': sheet_id, 'rowIndex': index - 1, 'columnIndex': fields.index(key)},
                'rows': [{'values': [{'userEnteredValue': cell} if value != '' else {}]}],
                'fields': 'userEnteredValue',
            }})
    if writes:
        grow = [{'appendDimension': {'sheetId': sheet_id, 'dimension': 'ROWS', 'length': count}}
                for sheet_id, count in extensions.items()]
        headers = [request for requests in header_writes.values() for request in requests]
        book.batch_update({'requests': [*grow, *headers, *writes]})
