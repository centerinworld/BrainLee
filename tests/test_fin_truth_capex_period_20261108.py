import fin_truth


def row(amount):
    return {"account_id":"ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "account_nm":"유형자산의 취득", "thstrm_amount":str(amount), "sj_div":"CF"}


def test_q3_without_cip_is_ytd_difference():
    got=fin_truth.select_capex_with_cip_period([row(300)], [row(100)], quarter=3)
    assert float(got['thstrm_amount']) == 200


def test_q3_with_cip_is_still_ytd_difference():
    current=[row(500), {"account_id":"dart_PurchaseOfConstructionInProgress","account_nm":"건설중인자산의 취득","thstrm_amount":"50","sj_div":"CF"}]
    prior=[row(200), {"account_id":"dart_PurchaseOfConstructionInProgress","account_nm":"건설중인자산의 취득","thstrm_amount":"20","sj_div":"CF"}]
    got=fin_truth.select_capex_with_cip_period(current, prior, quarter=3)
    assert float(got['thstrm_amount']) == 300


def test_prior_missing_returns_none():
    assert fin_truth.select_capex_with_cip_period([row(300)], None, quarter=3) is None


def test_q4_is_annual_minus_q3_ytd():
    got=fin_truth.select_capex_with_cip_period([row(1000)], [row(700)], quarter=4)
    assert float(got['thstrm_amount']) == 300
