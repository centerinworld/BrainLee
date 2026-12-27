import fin_truth

def _row(account_id, name, value, sj_div='CF'):
    return {'account_id': account_id, 'account_nm': name, 'thstrm_amount': value, 'sj_div': sj_div}

def test_combined_ppe_investment_property_is_opt_in():
    rows = [_row('ifrs-full_PurchaseOfInvestmentProperty', '유형자산 및 투자부동산의 취득', '892330951')]
    assert fin_truth.select_cf_total(rows, 'capex') is None
    assert fin_truth.select_cf_total(rows, 'capex', allow_combined_ppe_ip=True)['thstrm_amount'] == 892330951

def test_cip_addon_is_opt_in_and_off_does_not_double_count():
    rows = [_row('ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities', '투자활동으로 분류된 유형자산의 취득', '202904244'), _row('dart_PurchaseOfConstructionInProgress', '건설중인자산의 취득', '760364409')]
    assert fin_truth.select_cf_total(rows, 'capex')['thstrm_amount'] == 202904244
    assert fin_truth.select_cf_total(rows, 'capex', allow_cip_addon=True)['thstrm_amount'] == 963268653

def test_opt_in_candidate_requires_two_source_gate():
    rows = [_row('ifrs-full_PurchaseOfInvestmentProperty', '유형자산 및 투자부동산의 취득', '100')]
    dart = fin_truth.select_cf_total(rows, 'capex', allow_combined_ppe_ip=True)['thstrm_amount']
    assert not (abs(dart - 3000000.0) <= 2000000)

def test_cip_zero_returns_base_and_period_difference_is_used():
    base={'account_id':'ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities','account_nm':'투자활동으로 분류된 유형자산의 취득','thstrm_amount':'100','sj_div':'CF'}
    assert fin_truth.select_capex_with_cip_period([base], [], quarter=1)['thstrm_amount'] == 100.0
    current=[base, _row('dart_PurchaseOfConstructionInProgress','건설중인자산의 취득','300')]
    prior=[_row('dart_PurchaseOfConstructionInProgress','건설중인자산의 취득','200')]
    assert fin_truth.select_capex_with_cip_period(current, prior, quarter=2)['thstrm_amount'] == 200.0

def test_cip_already_in_selected_account_is_not_added_twice():
    rows=[_row('component_sum:dart_PurchaseOfConstructionInProgress','PP&E 구성항목 합계','100'), _row('dart_PurchaseOfConstructionInProgress','건설중인자산의 취득','100')]
    assert fin_truth.select_capex_with_cip_period(rows, [], quarter=1)['thstrm_amount'] == 100.0

def test_014710_style_aggregate_plus_cip_is_904268653():
    rows=[_row('ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities','투자활동으로 분류된 유형자산의 취득','143904244'), _row('dart_PurchaseOfConstructionInProgress','건설중인자산의 취득','760364409')]
    assert fin_truth.select_capex_with_cip_period(rows, [], quarter=1)['thstrm_amount'] == 904268653.0
