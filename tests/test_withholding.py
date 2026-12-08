from finance.withholding import apply_withholding_estimates, monthly_withholding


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
