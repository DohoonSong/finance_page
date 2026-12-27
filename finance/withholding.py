"""Monthly withholding estimates based on the supplied March 2026 table."""

import csv
from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from .schema import AppError

TABLE_SOURCE = 'https://docs.google.com/spreadsheets/d/131JX0RtRb7xOswsZ727c6MoOh7fmDGI7GBHC4i5jtyc/edit#gid=1206832174'
# Lower threshold (KRW), fixed amount above the 10 million KRW tax, marginal rate in basis points.
HIGH_PAY_BANDS = (
    (10_000_000, 25_000, 3430),
    (14_000_000, 1_397_000, 3724),
    (28_000_000, 6_610_600, 3920),
    (30_000_000, 7_394_600, 4000),
    (45_000_000, 13_394_600, 4200),
    (87_000_000, 31_034_600, 4500),
)


@lru_cache(maxsize=1)
def table_2026():
    with Path(__file__).with_name('withholding_2026.csv').open(encoding='utf-8', newline='') as source:
        rows = csv.reader(source)
        next(rows)
        table = tuple(tuple(map(int, row)) for row in rows)
    return tuple(row[0] * 1000 for row in table), table


def monthly_withholding(gross_pay, family_count):
    lower_bounds, table = table_2026()
    index = bisect_right(lower_bounds, gross_pay) - 1
    if index < 0:
        return 0, 0
    income_tax = table[index][family_count]
    if gross_pay > lower_bounds[-1]:
        lower, fixed, rate = next(band for band in reversed(HIGH_PAY_BANDS) if gross_pay >= band[0])
        income_tax += fixed + (gross_pay - lower) * rate // 10_000
    income_tax = income_tax // 10 * 10
    local_tax = income_tax // 100 * 10
    return income_tax, local_tax


def apply_withholding_estimates(payroll, family_count):
    months = defaultdict(list)
    for row in payroll:
        months[row['month']].append(row)
    for rows in months.values():
        regular = next((row for row in rows if row['payment_type'] == 'regular'), None)
        if regular is None:
            continue
        gross = regular['gross_pay']
        income, local = monthly_withholding(gross, family_count)
        regular.update(withholding_base=gross, estimated_income_tax=income, estimated_local_tax=local)
        for row in sorted(rows, key=lambda payment: payment['edit_row']):
            if row['payment_type'] != 'extra':
                continue
            gross += row['gross_pay']
            next_income, _ = monthly_withholding(gross, family_count)
            difference = next_income - income
            local_difference = (abs(difference) // 100 * 10) * (-1 if difference < 0 else 1)
            row.update(withholding_base=gross, estimated_income_tax=difference, estimated_local_tax=local_difference)
            income = next_income

SALARY_ESTIMATE_YEARS = ('2024', '2025', '2026', '2027')

# Monthly standard-income limits change in July. Employee rates are basis points.
PENSION_PERIODS = {
    '2024-1': (370_000, 5_900_000, 450),
    '2024-2': (390_000, 6_170_000, 450),
    '2025-1': (390_000, 6_170_000, 450),
    '2025-2': (400_000, 6_370_000, 450),
    '2026-1': (400_000, 6_370_000, 475),
    '2026-2': (410_000, 6_590_000, 475),
    '2027-1': (410_000, 6_590_000, 500),
}

SALARY_OVERTIME_DIVISOR = 8

SALARY_ESTIMATE_FIELDS = (
    'base_salary', 'other_pay', 'tax_free_meals',
    'national_pension', 'health_insurance', 'long_term_care', 'employment_insurance',
    'health_adjustment', 'care_adjustment', 'company_loan_deduction',
)


def estimate_monthly_salary(year, family_count, amounts):
    if year not in SALARY_ESTIMATE_YEARS:
        raise AppError('급여 예상 연도는 2024~2027년 중에서 선택하세요.', 422)
    if type(family_count) is not int or not 1 <= family_count <= 11:
        raise AppError('공제대상가족 수를 1~11명으로 입력하세요.', 422)
    for field in SALARY_ESTIMATE_FIELDS:
        value = amounts.get(field)
        minimum = -9_000_000_000_000 if field in ('health_adjustment', 'care_adjustment') else 0
        if type(value) is not int or not minimum <= value <= 9_000_000_000_000:
            raise AppError('급여와 차감 항목 금액을 원 단위 정수로 입력하세요.', 422)
    overtime_unit = SALARY_OVERTIME_DIVISOR * 10
    overtime = (amounts['base_salary'] + overtime_unit - 1) // overtime_unit * 10
    gross = amounts['base_salary'] + overtime + amounts['other_pay']
    income_tax, local_tax = monthly_withholding(gross, family_count)
    insurance = sum(amounts[field] for field in SALARY_ESTIMATE_FIELDS[3:9])
    deductions = insurance + income_tax + local_tax + amounts['company_loan_deduction']
    return {
        'year': year,
        'withholding_reference': '2026년 3월 간이세액표',
        'gross_pay': gross,
        'overtime_pay': overtime,
        'insurance_total': insurance,
        'income_tax': income_tax,
        'local_income_tax': local_tax,
        'total_deductions': deductions,
        'net_pay': gross + amounts['tax_free_meals'] - deductions,
    }
