from finance.withholding import SALARY_ESTIMATE_FIELDS, apply_withholding_estimates, monthly_withholding


def test_monthly_withholding_uses_lower_inclusive_bands_and_family_column():
    assert monthly_withholding(769_999, 1) == (0, 0)
    assert monthly_withholding(1_990_000, 1) == (19_200, 1_920)
    assert monthly_withholding(1_999_999, 1) == (19_200, 1_920)
    assert monthly_withholding(2_000_000, 2) == (14_750, 1_470)
    assert monthly_withholding(10_000_000, 1) == (1_507_400, 150_740)
    assert monthly_withholding(10_000_001, 1) == (1_532_400, 153_240)
    assert monthly_withholding(14_000_000, 1) == (2_904_400, 290_440)


def test_extra_payments_are_incremental_in_sheet_order_with_local_tax_per_payment():
    regular = dict(month='2026-01', payment_type='regular', gross_pay=1_990_000, edit_row=2)
    first = dict(month='2026-01', payment_type='extra', gross_pay=10_000, edit_row=3)
    second = dict(month='2026-01', payment_type='extra', gross_pay=20_000, edit_row=4)
    missing = dict(month='2026-02', payment_type='extra', gross_pay=100_000, edit_row=5)
    apply_withholding_estimates([second, first, missing, regular], 1)
    assert first['withholding_base'] == 2_000_000
    assert (first['estimated_income_tax'], first['estimated_local_tax']) == (320, 30)
    assert second['withholding_base'] == 2_020_000
    assert second['estimated_income_tax'] == monthly_withholding(2_020_000, 1)[0] - 19_520
    assert second['estimated_local_tax'] == second['estimated_income_tax'] // 100 * 10
    assert 'estimated_income_tax' not in missing

def test_salary_estimate_uses_taxable_pay_and_editable_insurance_in_read_only_mode(app, send):
    app.config['WRITES_ENABLED'] = False
    amounts = dict.fromkeys(SALARY_ESTIMATE_FIELDS, 0)
    amounts.update(base_salary=1_760_004, other_pay=19_986,
                   tax_free_meals=200_000, national_pension=90_000, health_insurance=70_000,
                   long_term_care=9_000, employment_insurance=18_000, care_adjustment=-1_000,
                   company_loan_deduction=30_000)
    payload = dict(year='2026', family_count=2, **amounts)
    path = '/tax-settlement/salary-estimate'
    response = send(path, payload)
    assert response.status_code == 200
    assert response.json['data'] == dict(year='2026', withholding_reference='2026년 3월 간이세액표',
                                         gross_pay=2_000_000, overtime_pay=220_010, insurance_total=186_000,
                                         income_tax=14_750, local_income_tax=1_470,
                                         total_deductions=232_220, net_pay=1_967_780)
    for year in ('2024', '2025', '2027'):
        historical = send(path, {**payload, 'year': year})
        assert historical.status_code == 200
        assert historical.json['data'] == {**response.json['data'], 'year': year}
    assert send(path, {**payload, 'year': '2028'}).status_code == 422
    assert send(path, {**payload, 'family_count': 12}).status_code == 422
    assert send(path, {**payload, 'national_pension': -1}).status_code == 422
    assert send(path, {**payload, 'overtime_pay': 0}).status_code == 422


def test_salary_snapshot_freezes_taxes_and_pension_rules_by_half(client, send, monkeypatch):
    from finance.withholding import PENSION_PERIODS

    path = '/tax-settlement/salary-snapshots'
    payload = dict.fromkeys(SALARY_ESTIMATE_FIELDS, 0)
    payload.update(year='2026', half='1', family_count=1, base_salary=2_000_000, pension_base=2_000_000)
    first = send(path, payload, rid='salary-half-one')
    assert first.status_code == 201
    assert first.json['data']['estimate']['overtime_pay'] == 250_000
    assert first.json['data']['pension_rule'] == [400_000, 6_370_000, 475]
    assert send(path, payload, rid='salary-half-one').json['data'] == first.json['data']
    assert send(path, {**payload, 'base_salary': 3_000_000}).status_code == 409
    assert send(path, {**payload, 'half': '3'}).status_code == 422
    second = send(path, {**payload, 'half': '2'})
    assert second.status_code == 201
    assert second.json['data']['pension_rule'] == [410_000, 6_590_000, 475]
    monkeypatch.setitem(PENSION_PERIODS, '2026-1', (400_000, 6_370_000, 500))
    year = client.get('/api/v1/tax-settlement?year=2026').json['data']
    assert year['salary_snapshots']['2026-1'] == first.json['data']
    assert year['pension_periods']['2026-1'][-1] == 500
    updated = send(path, {**payload, 'base_salary': 3_000_000, 'expected_revision': 1}, rid='salary-half-edit')
    assert updated.status_code == 200
    assert updated.json['data']['revision'] == 2
    assert updated.json['data']['estimate']['gross_pay'] == 3_375_000
    assert updated.json['data']['pension_rule'] == first.json['data']['pension_rule']
    assert send(path, {**payload, 'expected_revision': 1}).status_code == 409
    year = client.get('/api/v1/tax-settlement?year=2026').json['data']
    assert year['salary_snapshots'] == {'2026-1': updated.json['data'], '2026-2': second.json['data']}
    assert 'salary_estimate/' not in client.get('/api/v1/settings').text


def test_salary_snapshots_use_annual_records_for_2024_and_2025(client, send):
    path = '/tax-settlement/salary-snapshots'
    amounts = dict.fromkeys(SALARY_ESTIMATE_FIELDS, 0)
    payload = dict(amounts, family_count=1, base_salary=2_000_000, half='all')
    for year in ('2024', '2025'):
        result = send(path, {**payload, 'year': year})
        assert result.status_code == 201
        assert result.json['data']['inputs']['half'] == 'all'
        assert send(path, {**payload, 'year': year, 'half': '1'}).status_code == 422
        assert send(path, {**payload, 'year': year, 'expected_revision': 1}).status_code == 200
    assert send(path, {**payload, 'year': '2026'}).status_code == 422
    snapshots = client.get('/api/v1/tax-settlement?year=2025').json['data']['salary_snapshots']
    assert set(snapshots) == {'2024-all', '2025-all'}
