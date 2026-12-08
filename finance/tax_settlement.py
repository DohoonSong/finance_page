"""Year-end payroll estimate using the configured Sheets rule rows."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

from gspread.exceptions import APIError

from .schema import AppError

PAYROLL_FIELDS = ('tax_year month payment_type payment_label base_salary overtime_pay other_pay gross_pay '
                  'tax_free_meals national_pension health_insurance long_term_care health_adjustment '
                  'care_adjustment employment_insurance income_tax local_income_tax company_loan_deduction '
                  'total_deductions net_pay source_row note').split()
MONTH_FIELDS = ('tax_year month shinhan_credit samsung_credit shinhan_welfare shinhan_debit transit shinhan_points '
                'samsung_discount transit_discount k_pass hyundai_department lease_interest lease_prepayment source_row').split()
RULE_FIELDS = 'tax_year rule_key lower_krw upper_krw rate base_krw limit_krw source_url note'.split()
RANGES = ("'tax_payroll'!A:V", "'tax_monthly_items'!A:O", "'tax_annual'!A:C", "'tax_rules'!A:I")
DEDUCTIONS = PAYROLL_FIELDS[9:18]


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


def calculate(payroll, activity, rules, inputs):
    by_key = defaultdict(list)
    for rule in rules:
        by_key[rule['rule_key']].append(rule)

    def rule_for(key, amount=None):
        candidates = by_key[key]
        if amount is None:
            if len(candidates) == 1:
                return candidates[0]
        else:
            for rule in sorted(candidates, key=lambda entry: decimal(entry['lower_krw'])):
                if amount >= decimal(rule['lower_krw']) and (
                        rule['upper_krw'] in ('', None) or amount <= decimal(rule['upper_krw'])):
                    return rule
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
    personal = decimal(rule_for('personal_deduction')['base_krw']) * entered('기본공제 인원', 1)
    social = sum(payroll_sum(field) for field in DEDUCTIONS[:6])
    housing = rule_for('housing_savings')
    housing_paid = entered('주택마련저축 공제 기초 입력')
    housing_deduction = (min(housing_paid, decimal(housing['limit_krw'])) * decimal(housing['rate'])
                         if gross <= decimal(housing['upper_krw']) else Decimal(0))
    lease = rule_for('lease_repayment')
    lease_deduction = activity_sum('lease_interest', 'lease_prepayment') * decimal(lease['rate'])
    housing_total = min(housing_deduction + lease_deduction, decimal(lease['limit_krw']))
    adjusted = earned - personal - social - housing_total

    threshold = gross * rate('card_threshold')
    credit_spending = activity_sum('shinhan_credit', 'samsung_credit', 'shinhan_welfare')
    credit_deduction = max(0, credit_spending - threshold) * rate('credit_card')
    debit_deduction = max(0, activity_sum('shinhan_debit') - max(0, threshold - credit_spending)) * rate('debit_card')
    card = min(decimal(rule_for('card_cap', gross)['base_krw']),
               credit_deduction + debit_deduction + entered('현금 사용액') * rate('cash_receipt'))
    card += (entered('전통시장 사용액') + activity_sum('transit')) * rate('traditional_transit')
    tax_base = max(0, whole(adjusted - card - entered('벤처기업출자 공제')))
    calculated = whole(band('income_tax', tax_base))

    low = rule_for('earned_credit_low')
    work_credit = (calculated * decimal(low['rate']) if calculated <= decimal(low['upper_krw'])
                   else band('earned_credit_high', calculated))
    cap = max(decimal(rule_for('earned_credit_cap', gross)['limit_krw']), band('earned_credit_cap', gross))
    work_credit = min(work_credit, cap)

    pension = rule_for('pension_credit', gross)
    donation = rule_for('donation_credit')
    insurance = rule_for('insurance_credit')
    medical = rule_for('medical_credit')
    credits = (work_credit + min(entered('연금계좌 납입액'), decimal(pension['limit_krw'])) * decimal(pension['rate'])
               + entered('교육비') * rate('education_credit')
               + min(entered('기부금'), earned * decimal(donation['base_krw'])) * decimal(donation['rate'])
               + min(entered('보험료'), decimal(insurance['limit_krw'])) * decimal(insurance['rate'])
               + max(0, entered('의료비') - gross * decimal(medical['base_krw'])) * decimal(medical['rate'])
               + entered('월세액') * rate('rent_credit'))
    due = max(0, whole(calculated - credits))
    local_due = whole(due * rate('local_income_tax'))
    paid, local_paid = payroll_sum('income_tax'), payroll_sum('local_income_tax')
    refund = 10 * (whole((paid - due) / 10) + whole((local_paid - local_due) / 10))
    return dict(gross_pay=whole(gross), earned_deduction=whole(earned_deduction), earned_income=whole(earned),
                personal_deduction=whole(personal), social_deduction=whole(social), housing_deduction=whole(housing_total),
                adjusted_income=whole(adjusted), card_deduction=whole(card), tax_base=tax_base,
                calculated_tax=calculated, credits=whole(credits), decided_tax=due, local_tax=local_due,
                prepaid_tax=whole(paid + local_paid), refund=refund)


def load_tax_year(book, year):
    try:
        result = book.values_batch_get(RANGES, params={'valueRenderOption': 'UNFORMATTED_VALUE'})
    except APIError as exc:
        raise AppError('연말정산 DB를 불러오지 못했습니다. 시트 구성과 접근 권한을 확인하세요.', 503, 'tax_db') from exc
    source = [item.get('values', []) for item in result['valueRanges']]
    payroll, activity, _, rules = [records(values, fields) if fields else values for values, fields in
                                   zip(source, (PAYROLL_FIELDS, MONTH_FIELDS, None, RULE_FIELDS))]
    payroll, activity, rules = [[row for row in rows if str(row['tax_year']) == year]
                                for rows in (payroll, activity, rules)]
    for row in payroll:
        row['gross_pay'] = whole(sum(decimal(row[key]) for key in PAYROLL_FIELDS[4:7]))
        row['total_deductions'] = whole(sum(decimal(row[key]) for key in DEDUCTIONS))
        row['net_pay'] = whole(row['gross_pay'] + decimal(row['tax_free_meals']) - row['total_deductions'])
    for row in payroll + activity:
        for key, value in row.items():
            if key not in ('tax_year', 'month', 'payment_type', 'payment_label', 'source_row', 'note'):
                row[key] = whole(decimal(value)) if value not in (None, '') else None
    annual = {row[0]: row[1] for row in source[2][1:] if len(row) > 1}
    annual = annual if str(annual.get('귀속 연도')) == year else {}
    summary = calculate(payroll, activity, rules, annual) if payroll and rules else None
    return {'year': year, 'payroll': payroll, 'activity': activity, 'rules': rules,
            'summary': summary, 'annual_inputs_available': bool(annual)}
