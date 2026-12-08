from unittest.mock import Mock

import pytest

from finance.schema import AppError
from finance.tax_settlement import MONTH_FIELDS, PAYROLL_FIELDS, RULE_FIELDS, edit_tax_month, load_tax_year, row_version


def test_month_edit_preserves_payroll_formulas_and_adds_missing_reference_row():
    book = Mock()
    payroll = dict.fromkeys(PAYROLL_FIELDS, '')
    payroll.update(tax_year=2026, month='2026-11', payment_type='regular',
                   payment_label='정기급여', base_salary=100, gross_pay=100, net_pay=100)
    book.values_batch_get.return_value = {'valueRanges': [
        {'values': [PAYROLL_FIELDS, list(payroll.values())]}, {'values': [MONTH_FIELDS]},
    ]}
    book.fetch_sheet_metadata.return_value = {'sheets': [
        {'properties': {'sheetId': 1, 'title': 'tax_payroll', 'gridProperties': {'rowCount': 500}}},
        {'properties': {'sheetId': 2, 'title': 'tax_monthly_items', 'gridProperties': {'rowCount': 500}}},
    ]}
    payroll_edit = {'kind': 'payroll', 'row': 2, 'version': row_version(payroll, PAYROLL_FIELDS),
                    'values': {'base_salary': 150}}
    reference_edit = {'kind': 'activity', 'row': 0, 'values': {'transit': 25}}
    with pytest.raises(AppError, match='다른 변경'):
        edit_tax_month(book, '2026-11', [{**payroll_edit, 'version': 'stale'}, reference_edit])
    book.batch_update.assert_not_called()
    edit_tax_month(book, '2026-11', [payroll_edit, reference_edit])

    requests = book.batch_update.call_args.args[0]['requests']
    existing_payroll = [request['updateCells'] for request in requests if request['updateCells']['start']['sheetId'] == 1]
    assert len(existing_payroll) == 1
    assert existing_payroll[0]['start'] == {'sheetId': 1, 'rowIndex': 1, 'columnIndex': 4}
    assert existing_payroll[0]['rows'][0]['values'][0]['userEnteredValue'] == {'numberValue': 150}
    assert len(requests) == 4


def test_card_additional_deduction_only_applies_after_general_limit():
    from decimal import Decimal

    from finance.tax_settlement import card_deductions

    rates = {'card_threshold': '0.25', 'credit_card': '0.15', 'debit_card': '0.30',
             'cash_receipt': '0.30', 'traditional_transit': '0.40'}

    def rule_for(key, gross=None):
        if key in rates:
            return {'rate': rates[key]}
        return {'base_krw': 3_000_000 if gross <= 70_000_000 else (2_500_000 if key == 'card_cap' else 2_000_000)}

    below_limit = card_deductions(Decimal(60_000_000), 15_000_000, 0, 0, 1_000_000, rule_for)
    assert (below_limit['general'], below_limit['additional'], below_limit['total']) == (400_000, 0, 400_000)
    assert below_limit['special_in_general'] == 400_000

    above_limit = card_deductions(Decimal(60_000_000), 35_000_000, 0, 0, 2_000_000, rule_for)
    assert (above_limit['general'], above_limit['additional'], above_limit['total']) == (3_000_000, 800_000, 3_800_000)
    mixed = card_deductions(Decimal(80_000_000), 21_000_000, 2_000_000, 1_000_000, 500_000, rule_for)
    assert [mixed[key] for key in ('credit_card', 'debit_card', 'cash_receipt', 'ordinary_subtotal')] == [
        150_000, 600_000, 300_000, 1_050_000]
    assert mixed['general_limit'] == 2_500_000
    assert card_deductions(Decimal(60_000_000), 0, 0, 0, 12_000_000, rule_for)['total'] == 0


def test_extra_payroll_is_created_separately_and_retry_does_not_duplicate_it():
    book = Mock()
    payroll_rows = [PAYROLL_FIELDS, [2026, '2026-11', 'regular', '정기급여', 100]]
    book.values_batch_get.return_value = {'valueRanges': [
        {'values': payroll_rows}, {'values': [MONTH_FIELDS]},
    ]}
    book.fetch_sheet_metadata.return_value = {'sheets': [
        {'properties': {'sheetId': 1, 'title': 'tax_payroll', 'gridProperties': {'rowCount': 500}}},
    ]}
    change = {'kind': 'payroll', 'row': 0, 'payment_label': '=성과급', 'values': {'other_pay': 200}}
    edit_tax_month(book, '2026-11', [change], 'request-1')
    cells = {}
    for request in book.batch_update.call_args.args[0]['requests']:
        update = request['updateCells']
        assert update['start']['rowIndex'] == 2
        name = PAYROLL_FIELDS[update['start']['columnIndex']]
        cells[name] = update['rows'][0]['values'][0]['userEnteredValue']
    assert cells['payment_type'] == {'stringValue': 'extra'}
    assert cells['payment_label'] == {'stringValue': '=성과급'}
    assert cells['gross_pay'] == {'formulaValue': '=SUM(E3:G3)'}
    payroll_rows.append([next(iter(cells[key].values())) if key in cells else '' for key in PAYROLL_FIELDS])

    edit_tax_month(book, '2026-11', [change], 'request-1')
    book.batch_update.assert_called_once()
    with pytest.raises(AppError, match='요청 ID'):
        edit_tax_month(book, '2026-11', [{**change, 'payment_label': '상여금'}], 'request-1')


def test_rule_highlights_use_each_calculation_basis_and_switch_at_band_boundary():
    single_keys = ('personal_deduction', 'lease_repayment', 'card_threshold', 'credit_card', 'debit_card',
                   'cash_receipt', 'traditional_transit', 'donation_credit', 'insurance_credit',
                   'medical_credit', 'education_credit', 'rent_credit', 'local_income_tax')
    rules = [[2026, key, 0, '', 0, 0, 0] for key in single_keys]
    rules.extend([
        [2026, 'housing_savings', 0, 80, 0, 0, 0],
        [2026, 'earned_income_deduction', 0, 100, 0, 20, 100],
        [2026, 'earned_income_deduction', 100, '', 0, 20, 100],
        [2026, 'income_tax', 0, 90, 1, 0, 0],
        [2026, 'income_tax', 90, '', 1, 90, 0],
        [2026, 'earned_credit_low', 0, 80, 0, 0, 0],
        [2026, 'earned_credit_high', 80, '', 0, 0, 0],
    ])
    for key in ('card_cap', 'card_additional_cap', 'earned_credit_cap', 'pension_credit'):
        rules.extend([[2026, key, 0, 100, 0, 0, 0], [2026, key, 100, '', 0, 0, 0]])
    book = Mock()
    payroll = [2026, '2026-11', 'regular', '정기급여', 100]
    book.values_batch_get.return_value = {'valueRanges': [
        {'values': [PAYROLL_FIELDS, payroll]}, {'values': [MONTH_FIELDS]},
        {'values': [['item', 'value']]}, {'values': [RULE_FIELDS, *rules]},
    ]}

    def applied():
        return {(row['rule_key'], row['lower_krw']) for row in load_tax_year(book, '2026')['rules'] if row['applied']}

    assert {('card_cap', 0), ('income_tax', 0), ('earned_credit_low', 0)} <= applied()
    payroll[4] = 110
    selected = applied()
    assert {('card_cap', 100), ('income_tax', 0), ('earned_credit_high', 80)} <= selected
    assert not {('card_cap', 0), ('income_tax', 90), ('earned_credit_low', 0), ('housing_savings', 0)} & selected


def test_first_taxi_edit_extends_legacy_monthly_sheet_without_changing_existing_columns():
    book = Mock()
    legacy_fields = MONTH_FIELDS[:-1]
    existing = dict.fromkeys(legacy_fields, '')
    existing.update(tax_year=2026, month='2026-11', transit=1300, source_row='original:12')
    activity_rows = [legacy_fields, list(existing.values())]
    book.values_batch_get.return_value = {'valueRanges': [
        {'values': [PAYROLL_FIELDS]}, {'values': activity_rows},
        {'values': [['item', 'value']]}, {'values': [RULE_FIELDS]},
    ]}
    book.fetch_sheet_metadata.return_value = {'sheets': [
        {'properties': {'sheetId': 2, 'title': 'tax_monthly_items',
                        'gridProperties': {'rowCount': 500, 'columnCount': len(legacy_fields)}}},
    ]}
    loaded = load_tax_year(book, '2026')['activity'][0]
    assert loaded['taxi'] is None and loaded['transit'] == 1300
    edit_tax_month(book, '2026-11', [{
        'kind': 'activity', 'row': 2, 'version': loaded['edit_version'], 'values': {'taxi': 5000},
    }])
    grow, header, value = book.batch_update.call_args.args[0]['requests']
    assert grow == {'appendDimension': {'sheetId': 2, 'dimension': 'COLUMNS', 'length': 1}}
    assert header['updateCells']['start'] == {'sheetId': 2, 'rowIndex': 0, 'columnIndex': 15}
    assert header['updateCells']['rows'][0]['values'][0]['userEnteredValue'] == {'stringValue': 'taxi'}
    assert value['updateCells']['start'] == {'sheetId': 2, 'rowIndex': 1, 'columnIndex': 15}
    assert value['updateCells']['rows'][0]['values'][0]['userEnteredValue'] == {'numberValue': 5000}

    activity_rows[:] = [MONTH_FIELDS, [*existing.values(), 5000]]
    loaded = load_tax_year(book, '2026')['activity'][0]
    assert (loaded['taxi'], loaded['transit'], loaded['source_row']) == (5000, 1300, 'original:12')
