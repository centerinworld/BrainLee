import fin_truth


def test_capex12_unmapped_computer_equipment_is_ppe_component():
    hit = fin_truth.select_cf_total([{
        "sj_div": "CF",
        "account_id": "-표준계정코드 미사용-",
        "account_nm": "컴퓨터장비의 취득",
        "thstrm_amount": "-1234",
    }], "capex")
    assert hit["thstrm_amount"] == 1234


def test_capex12_period_column_can_recompute_ytd_difference():
    current = [{"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "-900"}]
    prior = [{"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "-250"}]
    hit = fin_truth.select_capex_with_cip_period(current, prior, quarter=2)
    assert hit["thstrm_amount"] == 650
    assert hit["period_difference"] == "ytd_minus_prior_ytd"


def test_capex12_q4_uses_annual_minus_q3():
    annual = [{"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "-1000"}]
    q3 = [{"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "-700"}]
    hit = fin_truth.select_capex_with_cip_period(annual, q3, quarter=4)
    assert hit["thstrm_amount"] == 300
    assert hit["period_difference"] == "q4_d6"


def test_capex12_excludes_intangible_and_rou_when_no_ppe_total():
    rows = [
        {"sj_div": "CF", "account_id": "dart_PurchaseOfComputerSoftware", "account_nm": "소프트웨어의 취득", "thstrm_amount": "-100"},
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfRightofuseAssets", "account_nm": "사용권자산의 취득", "thstrm_amount": "-200"},
    ]
    assert fin_truth.select_cf_total(rows, "capex") is None
