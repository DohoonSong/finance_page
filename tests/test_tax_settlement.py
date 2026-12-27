from unittest.mock import Mock

import pytest

from finance.schema import AppError
from finance.tax_settlement import LEGACY_MONTH_FIELDS, LEGACY_PAYROLL_FIELDS, MONTH_FIELDS, PAYROLL_FIELDS, RULE_FIELDS, delete_tax_payment, edit_tax_month, indexed_tax_rows, load_tax_year, row_version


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
    assert mixed['threshold'] == 20_000_000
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
    rules = [[2026, key, 0, '', '0.30' if key == 'cash_receipt' else 0, 0, 0] for key in single_keys]
    rules.extend([
        [2026, 'culture_spending', 0, 105, '0.30', 0, 0],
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
    activity = dict.fromkeys(MONTH_FIELDS, '')
    activity.update(tax_year=2026, month='2026-11', shinhan_credit=100, shinhan_debit=80,
                    credit_market=15, credit_culture=10, debit_transit=20, debit_culture=5,
                    cash_receipts=80, traditional_market=30, culture_spending=10)
    book.values_batch_get.return_value = {'valueRanges': [
        {'values': [PAYROLL_FIELDS, payroll]}, {'values': [MONTH_FIELDS, list(activity.values())]},
        {'values': [['item', 'value']]}, {'values': [RULE_FIELDS, *rules]},
    ]}

    def applied():
        return {(row['rule_key'], row['lower_krw']) for row in load_tax_year(book, '2026')['rules'] if row['applied']}

    assert {('card_cap', 0), ('income_tax', 0), ('earned_credit_low', 0)} <= applied()
    breakdown = load_tax_year(book, '2026')['summary']['card_breakdown']
    assert (breakdown['credit_usage'], breakdown['debit_usage'], breakdown['culture_spending']) == (75, 55, 7)
    assert (breakdown['cash_total_usage'], breakdown['cash_special_usage'], breakdown['cash_usage']) == (80, 40, 40)
    assert breakdown['market_usage'] == 45
    assert breakdown['cash_receipt'] == 12
    payroll[4] = 110
    breakdown = load_tax_year(book, '2026')['summary']['card_breakdown']
    assert (breakdown['credit_usage'], breakdown['debit_usage'], breakdown['culture_spending']) == (85, 60, 0)
    assert (breakdown['cash_special_usage'], breakdown['cash_usage']) == (30, 50)
    selected = applied()
    assert {('card_cap', 100), ('income_tax', 0), ('earned_credit_high', 80)} <= selected
    assert not {('card_cap', 0), ('income_tax', 90), ('earned_credit_low', 0), ('housing_savings', 0)} & selected


def test_payroll_edits_accept_only_the_payment_types_own_fields():
    book = Mock()
    book.values_batch_get.return_value = {'valueRanges': [
        {'values': [PAYROLL_FIELDS, [2026, '2026-11', 'regular', '정기급여']]},
        {'values': [MONTH_FIELDS]},
    ]}
    book.fetch_sheet_metadata.return_value = {'sheets': []}
    regular = {'kind': 'payroll', 'row': 2, 'values': {'other_pay': 200}}
    with pytest.raises(AppError, match='별도지급'):
        edit_tax_month(book, '2026-11', [regular])
    extra = {'kind': 'payroll', 'row': 0, 'payment_label': '성과급', 'values': {'base_salary': 100}}
    with pytest.raises(AppError, match='정기급여'):
        edit_tax_month(book, '2026-11', [extra], 'request-1')
    with pytest.raises(AppError, match='원 단위'):
        edit_tax_month(book, '2026-11', [{'kind': 'activity', 'row': 0, 'values': {'taxi': 5000}}])
    book.batch_update.assert_not_called()


def test_monthly_card_fields_extend_existing_sheet_without_overwriting_retired_taxi_column():
    book = Mock()
    legacy_header = [*LEGACY_MONTH_FIELDS, 'taxi']
    legacy_row = [2026, '2026-11', '', '', '', '', 800, '', '', '', '', '', '', '', 'source', 900]
    activity = [legacy_header, legacy_row]
    book.values_batch_get.return_value = {'valueRanges': [
        {'values': [PAYROLL_FIELDS]}, {'values': activity},
        {'values': [['item', 'value']]}, {'values': [RULE_FIELDS]},
    ]}
    book.fetch_sheet_metadata.return_value = {'sheets': [
        {'properties': {'title': 'tax_monthly_items', 'sheetId': 2,
                        'gridProperties': {'rowCount': 500, 'columnCount': 16}}},
    ]}

    original = load_tax_year(book, '2026')['activity'][0]
    assert original['cash_receipts'] is None and original['transit'] == 800
    edit_tax_month(book, '2026-11', [{'kind': 'activity', 'row': 2, 'version': original['edit_version'],
                                    'values': {'cash_receipts': 100, 'traditional_market': 200, 'culture_spending': 300}}])

    grow, header, *updates = book.batch_update.call_args.args[0]['requests']
    assert grow == {'appendDimension': {'sheetId': 2, 'dimension': 'COLUMNS', 'length': 9}}
    assert header['updateCells']['start'] == {'sheetId': 2, 'rowIndex': 0, 'columnIndex': 16}
    assert [record['updateCells']['start']['columnIndex'] for record in updates] == [16, 17, 18]
    activity[:] = [[*legacy_header, *MONTH_FIELDS[16:19]], [*legacy_row, 100, 200, 300]]
    loaded = load_tax_year(book, '2026')['activity'][0]
    assert (loaded['cash_receipts'], loaded['traditional_market'], loaded['culture_spending']) == (100, 200, 300)
    assert loaded['transit'] == 800 and 'taxi' not in loaded
    book.fetch_sheet_metadata.return_value['sheets'][0]['properties']['gridProperties']['columnCount'] = 19
    edit_tax_month(book, '2026-11', [{'kind': 'activity', 'row': 2, 'version': loaded['edit_version'],
                                    'values': {'credit_market': 500}}])
    grow, header, updated = book.batch_update.call_args.args[0]['requests']
    assert grow['appendDimension']['length'] == 6
    assert header['updateCells']['start']['columnIndex'] == 19
    assert updated['updateCells']['start']['columnIndex'] == 19
    assert header['updateCells']['rows'][0]['values'][0]['userEnteredValue'] == {'stringValue': 'credit_market'}


def test_culture_and_public_transit_join_eligible_additional_deduction():
    from decimal import Decimal

    from finance.tax_settlement import card_deductions

    def rule_for(key, gross=None):
        if key in ('card_cap', 'card_additional_cap'):
            return {'base_krw': 3_000_000}
        return {'rate': {'card_threshold': '0.25', 'credit_card': '0.15', 'debit_card': '0.30',
                         'cash_receipt': '0.30', 'traditional_transit': '0.40'}[key]}

    result = card_deductions(Decimal(60_000_000), 34_000_000, 0, 0, 250_000, rule_for,
                             transit=500_000, culture=1_000_000, culture_rate=Decimal('0.30'))
    assert [result[key] for key in ('traditional_market', 'public_transit', 'culture_spending')] == [
        100_000, 200_000, 300_000]
    assert result['general'] == 3_000_000
    assert result['additional'] == 450_000


def test_payroll_exclusion_persists_separately_and_filters_only_the_annual_calculation(monkeypatch):
    book = Mock()
    regular = [2026, '2026-11', 'regular', '정기급여', 2_000_000]
    extra = [2026, '2026-11', 'extra', '상여금', '', '', 100_000]
    payroll_rows = [LEGACY_PAYROLL_FIELDS, regular, extra]
    book.values_batch_get.return_value = {'valueRanges': [
        {'values': payroll_rows}, {'values': [MONTH_FIELDS]},
        {'values': [['item', 'value']]}, {'values': [RULE_FIELDS, [2026, 'test']]},
    ]}
    book.fetch_sheet_metadata.return_value = {'sheets': [
        {'properties': {'title': 'tax_payroll', 'sheetId': 1,
                        'gridProperties': {'rowCount': 500, 'columnCount': 22}}},
    ]}
    calculate = Mock(side_effect=lambda payroll, *_: {
        'gross_pay': sum(row['gross_pay'] for row in payroll),
        'income_tax': sum(row['income_tax'] or 0 for row in payroll),
    })
    monkeypatch.setattr('finance.tax_settlement.calculate', calculate)
    initial = load_tax_year(book, '2026')
    assert initial['summary']['gross_pay'] == 2_100_000
    edit_tax_month(book, '2026-11', [{
        'kind': 'payroll', 'row': 2, 'version': initial['payroll'][0]['edit_version'],
        'values': {'exclude_from_settlement': 1},
    }])
    grow, header, update = book.batch_update.call_args.args[0]['requests']
    assert grow == {'appendDimension': {'sheetId': 1, 'dimension': 'COLUMNS', 'length': 1}}
    assert header['updateCells']['start'] == {'sheetId': 1, 'rowIndex': 0, 'columnIndex': 22}
    assert update['updateCells']['start'] == {'sheetId': 1, 'rowIndex': 1, 'columnIndex': 22}
    assert update['updateCells']['rows'][0]['values'][0]['userEnteredValue'] == {'numberValue': 1}

    payroll_rows[:] = [PAYROLL_FIELDS, [*regular, *([''] * 17), 1], extra]
    excluded = load_tax_year(book, '2026')
    assert excluded['summary']['gross_pay'] == 100_000
    assert excluded['payroll'][0]['gross_pay'] == 2_000_000
    assert excluded['payroll'][1]['withholding_base'] == initial['payroll'][1]['withholding_base']

    payroll_rows[1][-1] = 0
    assert load_tax_year(book, '2026')['summary']['gross_pay'] == 2_100_000
    payroll_rows[1][-1] = 1
    payroll_rows[2] = [*extra, *([''] * 15), 1]
    assert load_tax_year(book, '2026')['summary'] is None


def test_annual_inputs_keep_legacy_rows_and_isolate_years():
    from finance.tax_settlement import ANNUAL_RANGE, annual_input_state, edit_tax_annual

    rows = [['항목', '금액'], ['귀속 연도', 2026], ['교육비', 400_000], ['현금 사용액', 100_000]]
    book = Mock()
    book.values_batch_get.return_value = {'valueRanges': [{'values': rows}]}
    annual, fields, _ = annual_input_state(rows, '2026')
    assert annual['현금 사용액'] == 100_000
    assert fields['education']['value'] == 400_000

    edit_tax_annual(book, '2026', 'education', fields['education']['version'], 600_000)
    book.values_append.assert_called_once_with(
        ANNUAL_RANGE, params={'valueInputOption': 'RAW', 'insertDataOption': 'INSERT_ROWS'},
        body={'values': [['app:annual:2026:education', 600_000]]},
    )
    rows.append(['app:annual:2026:education', 600_000])
    annual, updated, _ = annual_input_state(rows, '2026')
    assert annual['교육비'] == 600_000 and rows[2] == ['교육비', 400_000]
    assert annual_input_state(rows, '2027')[1]['education']['value'] == 0
    edit_tax_annual(book, '2026', 'education', fields['education']['version'], 600_000)
    book.values_update.assert_not_called()
    with pytest.raises(AppError, match='변경되었습니다'):
        edit_tax_annual(book, '2026', 'education', fields['education']['version'], 0)
    edit_tax_annual(book, '2026', 'education', updated['education']['version'], 0)
    book.values_update.assert_called_once_with(
        "'tax_annual'!B5", params={'valueInputOption': 'RAW'}, body={'values': [[0]]},
    )
    with pytest.raises(AppError, match='직접 수정'):
        edit_tax_annual(book, '2026', 'card_deduction', None, 10)

@pytest.mark.parametrize('fields', [PAYROLL_FIELDS, LEGACY_PAYROLL_FIELDS])
def test_delete_single_payroll_payment_preserves_row_positions_and_can_retry(fields):
    book = Mock()
    regular = dict.fromkeys(fields, '')
    regular.update(tax_year=2026, month='2026-11', payment_type='regular', base_salary=100)
    extra = dict.fromkeys(fields, '')
    extra.update(tax_year=2026, month='2026-11', payment_type='extra', other_pay=50)
    sheet = [fields, list(regular.values()), list(extra.values())]
    book.values_batch_get.return_value = {'valueRanges': [{'values': sheet}]}
    book.fetch_sheet_metadata.return_value = {'sheets': [
        {'properties': {'sheetId': 1, 'title': 'tax_payroll'}},
    ]}
    version = row_version(regular, PAYROLL_FIELDS)
    with pytest.raises(AppError, match='변경되었습니다'):
        delete_tax_payment(book, '2026-12', 2, version)
    book.batch_update.assert_not_called()

    delete_tax_payment(book, '2026-11', 2, version)
    update, = book.batch_update.call_args.args[0]['requests']
    cells = update['updateCells']
    assert cells['range'] == {'sheetId': 1, 'startRowIndex': 1, 'endRowIndex': 2,
                              'startColumnIndex': 0, 'endColumnIndex': len(fields)}
    sheet[1] = [cell.get('userEnteredValue', {}).get('stringValue', '')
                for cell in cells['rows'][0]['values']]
    assert list(indexed_tax_rows(sheet, 'payroll')) == [3]
    delete_tax_payment(book, '2026-11', 2, version)
    book.batch_update.assert_called_once()


def test_religious_donation_limit_applies_carryover_first_and_shows_unused_balance():
    from decimal import Decimal

    from finance.tax_settlement import donation_allocation

    rule = {'base_krw': '0.10'}
    earned, current, carried = map(Decimal, (48_000_009, 5_000_000, 1_000_000))
    assert donation_allocation(earned, rule, current, carried, None) == {
        'limit': 4_800_000, 'maximum': 4_800_000, 'applied': 4_800_000,
        'carry_applied': 1_000_000, 'current_applied': 3_800_000,
        'limit_excess': 1_200_000, 'unapplied': 1_200_000,
    }
    assert donation_allocation(earned, rule, current, carried, 700_000) == {
        'limit': 4_800_000, 'maximum': 4_800_000, 'applied': 700_000,
        'carry_applied': 700_000, 'current_applied': 0,
        'limit_excess': 1_200_000, 'unapplied': 5_300_000,
    }
    assert donation_allocation(earned, rule, current, carried, 9_000_000)['applied'] == 4_800_000
    assert donation_allocation(earned, rule, current, carried, 0)['applied'] == 0


def test_donation_applied_amount_can_return_to_auto():
    from finance.tax_settlement import annual_input_state, edit_tax_annual

    book = Mock()
    key = 'app:annual:2026:donation_applied'
    rows = [['item', 'value'], [key, 400_000]]
    book.values_batch_get.return_value = {'valueRanges': [{'values': rows}]}
    _, fields, _ = annual_input_state(rows, '2026')
    edit_tax_annual(book, '2026', 'donation_applied', fields['donation_applied']['version'], None)
    book.values_update.assert_called_once_with(
        "'tax_annual'!B2", params={'valueInputOption': 'RAW'}, body={'values': [['auto']]},
    )
    rows[1][1] = 'auto'
    annual, fields, _ = annual_input_state(rows, '2026')
    assert '기부금 올해 적용 요청액' not in annual
    assert fields['donation_applied']['value'] is None
