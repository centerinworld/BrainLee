import fin_truth
import pytest


@pytest.fixture(autouse=True)
def isolate_fiscal_period_lookup(monkeypatch):
    """Keep file-backed truth tests independent of the caller's DB environment."""
    fiscal_months = {
        # These two issuers exercise the non-December FX period calculations.
        "900120": 6,
        "950210": 6,
    }
    monkeypatch.setattr(
        fin_truth.fin_norm.fiscal_period,
        "fiscal_month_map",
        lambda conn=None: fiscal_months,
    )
    monkeypatch.setattr(
        fin_truth.fin_norm.fiscal_period,
        "is_reit",
        lambda stock_code, conn=None: False,
    )
    fin_truth.fin_norm.fiscal_period._CACHE["map"] = fiscal_months
    fin_truth.fin_norm.fiscal_period._CACHE["reit"] = set()


def test_select_cf_total_excludes_intermediate():
    rows = [
        {"account_id": "ifrs-full_OtherInflowsOutflowsOfCashFlowsFromUsedInOperatingActivities", "thstrm_amount": "97166970"},
        {"account_id": "ifrs-full_CashFlowsFromUsedInOperatingActivitiesContinuingOperations", "thstrm_amount": "31052418"},
    ]
    assert fin_truth.select_cf_total(rows, "operating_cf")["thstrm_amount"] == "31052418"
    assert fin_truth._raw_cf("900340", 2026, 1, "CFS", "operating_cf", with_meta=True)["source"] == "account_total"


def test_select_capex_normalizes_outflow_sign_before_difference():
    row = fin_truth.select_cf_total([{
        "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        "account_nm": "유형자산의 취득", "thstrm_amount": "-123"
    }], "capex")
    assert row["thstrm_amount"] == 123


def test_select_capex_component_sum_normalizes_each_component():
    rows = [
        {"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "-100"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfVehicles", "account_nm": "차량운반구의 취득", "thstrm_amount": "-25"},
    ]
    assert fin_truth.select_cf_total(rows, "capex")["thstrm_amount"] == 125


@pytest.mark.parametrize("name", [
    "시설장치의 취득", "집기의 취득", "인테리어의 취득", "금형의 취득",
    "시설공사의 취득", "임차자산개량권의 취득", "임차개량자산의 취득",
    "임차시설물의 취득", "비품의 취득", "공기구의 취득", "기타의유형자산의 취득",
    "차량운반구의 취득",
])
def test_select_capex_accepts_explicit_ppe_component_names(name):
    rows = [{"sj_div": "CF", "account_id": "-표준계정코드 미사용-", "account_nm": name, "thstrm_amount": "-7"}]
    assert fin_truth.select_cf_total(rows, "capex")["thstrm_amount"] == 7


def test_expected_and_verdict_examples():
    assert fin_truth.derived_q4(64824227314, 19286502256, 22809305094, 22978769076) == -250349112
    assert fin_truth.verdict(-13, -1063000000, -1063000000, "USD") == "DB_ERROR"
    assert fin_truth.verdict(8037422867, 8037422867, 11354000000, "KRW") == "DB_OK_FNGUIDE_DIFF"
    assert fin_truth.verdict(1, 3000000, 6000000, "KRW") == "UNRESOLVED"
    assert fin_truth.verdict(1, 3000000, None, "KRW") == "DB_ERROR_UNCONFIRMED"


def test_row_kinds():
    assert fin_truth.row_kind({"quarter": 0, "is_annual": True, "value_type": None}) == "annual"
    assert fin_truth.row_kind({"quarter": 4, "is_annual": False, "value_type": "derived_q4"}) == "derived_q4"

@pytest.mark.parametrize("code,y,q,fs,field,kind,want", [
    ("900340", 2026, 1, "CFS", "operating_cf", "q3m", 6791163817),
    ("900340", 2026, 2, "CFS", "operating_cf", "q3m", 12692643909),
    ("950200", 2023, 0, "CFS", "financing_cf", "annual", -1063204426.2),
    ("006140", 2025, 3, "OFS", "operating_cf", "q3m", 8037422867),
    ("031860", 2025, 4, "OFS", "investing_cf", "derived_q4", 9458261411),
])
def test_real_dart_and_ecos(code, y, q, fs, field, kind, want):
    assert fin_truth.expected_krw(code, y, q, fs, field, kind) == pytest.approx(want, rel=1e-9)

def test_008700_annual_is_not_three_months():
    assert fin_truth.row_kind({"quarter": 0, "is_annual": True, "value_type": None}) == "annual"
    assert fin_truth.expected_krw("008700", 2022, 0, "CFS", "operating_cf", "annual") == pytest.approx(32900000000, rel=0.01)


def test_financial_is_uses_average_fx_and_parent_fallback():
    assert fin_truth.expected_financial_krw("900250", 2025, 0, "CFS", "net_income", "is_annual") == pytest.approx(-1800830019, rel=0.01)

def test_financial_loss_label_sign_rule_golden_cases():
    assert fin_truth._raw_financial("000850", 2022, 0, "CFS", "net_income") == pytest.approx(37485626338)
    assert fin_truth._raw_financial("001340", 2022, 1, "CFS", "net_income") == pytest.approx(7042402581)
    assert fin_truth.fin_norm.is_loss_label("영업손실")
    assert fin_truth._raw_financial("052770", 2022, 0, "CFS", "operating_profit") > 0
    before = fin_truth.fin_norm._loss_amounts.cache_info()
    fin_truth.fin_norm._loss_amounts("052770", 2022, 0, "CFS", "thstrm_amount")
    after = fin_truth.fin_norm._loss_amounts.cache_info()
    assert after.maxsize == 50000
    assert after.hits + after.misses >= before.hits + before.misses

def test_raw_dart_write_guard_blocks_research_path():
    with pytest.raises(PermissionError, match="raw DART write denied"):
        fin_truth.fin_norm.assert_raw_write_path(fin_truth.fin_norm.RAW_DART / "X" / "x.json.gz", writer="tests/test_fin_truth.py")
    assert fin_truth.fin_norm.assert_raw_write_path(fin_truth.fin_norm.RAW_DART / "X" / "x.json.gz", writer="scripts/ops/legacy_dart_recollect.py")
    assert fin_truth.fin_norm.assert_raw_write_path(fin_truth.fin_norm.RAW_DART / "X" / "x.json.gz", writer="data_collector.py")

def test_008700_duplicate_cashflow_rows_share_expected_krw():
    for q, annual, value_type, fs in ((4, True, None, "CFS"), (4, False, "derived_q4", "CFS"), (0, True, None, "OFS")):
        row = {"quarter": q, "is_annual": annual, "value_type": value_type}
        kind = fin_truth.column_kind(row, "operating_cf")
        got = fin_truth.expected_krw("008700", 2022, q, fs, "operating_cf", kind)
        assert got is not None
        assert got == pytest.approx(32934336405.4 if fs == "CFS" else 25504769 * 1267.3, rel=1e-9)

def test_nondecember_fx_end_uses_fiscal_period_end():
    assert fin_truth._period_bounds("950210", 2021, 3)[1].isoformat() == "2021-03-31"
    assert fin_truth.fx_end("USD", 2021, 3, "950210") == pytest.approx(1133.5)
    assert fin_truth.expected_krw("900340", 2026, 2, "CFS", "operating_cf", "q3m") == pytest.approx(12692643909, rel=1e-9)

def test_resolve_db_value_keeps_q3_base_cashflow_cumulative():
    row={'quarter':3,'operating_cf':6000000000,'operating_cf_q':-1370748503,'capex':100,'capex_q':90,'depreciation':200,'depreciation_q':180}
    assert fin_truth.resolve_db_value(row,'operating_cf') == 6000000000
    assert fin_truth.resolve_db_value(row,'operating_cf_q') == -1370748503
    assert fin_truth.resolve_db_value(row,'capex') == 100
    assert fin_truth.resolve_db_value(row,'depreciation_q') == 180


def test_financial_bs_uses_period_end_fx():
    assert fin_truth.financial_column_kind({"quarter": 0, "is_annual": True}, "total_assets") == "bs_annual"
    assert fin_truth.financial_column_kind({"quarter": 2, "is_annual": False}, "revenue") == "is_quarter"

def test_fx_guard_uses_shared_period_and_column_rules():
    kind = fin_truth.financial_column_kind({"quarter": 1, "is_annual": False}, "total_assets")
    value = fin_truth.expected_financial_krw("900120", 2020, 1, "CFS", "total_assets", kind)
    assert value is not None
    assert fin_truth.guard_fx_write("900120", 2020, 1, "CFS", "total_assets", value)
    with pytest.raises(ValueError, match="raw-currency"):
        fin_truth.guard_fx_write("900120", 2020, 1, "CFS", "total_assets", fin_truth._raw_financial("900120", 2020, 1, "CFS", "total_assets"))
    for code,y,q,field,kind,want in (("950210",2021,3,"operating_cf","cumulative",-6569050761.5),("900340",2026,2,"operating_cf","cumulative",19483807726.09)):
        assert fin_truth.guard_fx_write(code,y,q,"CFS",field,want)
        with pytest.raises(ValueError, match="raw-currency"):
            fin_truth.guard_fx_write(code,y,q,"CFS",field,fin_truth._raw_cf(code,y,q,"CFS",field))

def test_nondecember_q1_period_bounds_and_existing_values():
    assert fin_truth._period_bounds("900120", 2020, 1) == (fin_truth.date(2019, 7, 1), fin_truth.date(2019, 9, 30))
    assert fin_truth._period_bounds("950170", 2021, 1)[0] <= fin_truth._period_bounds("950170", 2021, 1)[1]
    assert fin_truth._period_bounds("950250", 2021, 1)[0] <= fin_truth._period_bounds("950250", 2021, 1)[1]
    raw_total_assets = fin_truth._raw_financial("900120", 2020, 1, "CFS", "total_assets")
    # fiscal 2020 Q1 (2019-07~09) = DART 2019_1 (제12기 1분기). 370121f had pinned 3,205,173,723 = 2018_1 (double shift, fde68ef bug).
    assert raw_total_assets == pytest.approx(2734424484.0)
    assert fin_truth.expected_financial_krw("900120", 2020, 1, "CFS", "total_assets", "bs_quarter") == pytest.approx(raw_total_assets * 168.52, rel=0.01)
    assert fin_truth.expected_krw("900340", 2026, 2, "CFS", "operating_cf", "q3m") == pytest.approx(12692643909, rel=1e-9)

def test_financial_q4_currency_uses_annual_file_and_restated_path():
    assert fin_truth.expected_financial_krw("005930", 2021, 4, "CFS", "revenue", "is_derived_q4") is not None
    assert fin_truth.expected_financial_krw("900120", 2020, 4, "CFS", "total_assets", "bs_annual") is not None
    assert fin_truth.expected_financial_restated_krw("005930", 2021, 3, "CFS", "revenue", "is_quarter") is not None


def test_policy_for_year_and_fnguide_basis():
    assert fin_truth.policy_for_year(2022) == "restated"
    assert fin_truth.policy_for_year(2023) == "fnguide_basis"
    assert fin_truth.expected_financial_fnguide_basis("000080", 2023, 1, "CFS", "net_income", "is_quarter") == pytest.approx(21995007012, rel=1e-9)
    annual = fin_truth.expected_financial_fnguide_basis("005930", 2023, 0, "CFS", "revenue", "is_annual")
    q4 = fin_truth.expected_financial_fnguide_basis("005930", 2023, 4, "CFS", "revenue", "is_derived_q4")
    assert annual is not None and q4 is not None

def test_fnguide_q4_uses_d6_ytd3_not_quarter_sum():
    assert fin_truth.expected_financial_fnguide_basis("035460", 2025, 4, "CFS", "operating_profit", "is_derived_q4") == pytest.approx(6013290748, rel=1e-9)

@pytest.mark.parametrize("code,q,want", [
    ("000020", 1, 3605830615.0),
    ("000050", 1, 868846896.0),
    ("000040", 2, 507766364.0),
])
def test_capex_ppe_2026_golden(code, q, want):
    assert fin_truth.expected_krw(code, 2026, q, "CFS", "capex", "cumulative") == pytest.approx(want, rel=1e-9)


def test_fin_norm_capex_uses_ppe_purchase_account():
    import fin_norm
    assert fin_norm.preferred_financial_account_ids("capex", "CFS") == (
        "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    )


def test_select_cf_total_capex_sums_ppe_components_without_non_ppe():
    rows = [
        {"sj_div": "CF", "account_id": "dart_PurchaseOfConstructionInProgress", "account_nm": "건설중인자산의 취득", "thstrm_amount": "534000000"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "94000000"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfOtherPropertyPlantAndEquipment", "account_nm": "기타유형자산의 취득", "thstrm_amount": "518596305"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfIntangibleAssetsOtherThanGoodwill", "account_nm": "무형자산의 취득", "thstrm_amount": "429223190"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfCurrentFinancialAsset", "account_nm": "금융자산의 취득", "thstrm_amount": "1000000000"},
    ]
    hit = fin_truth.select_cf_total(rows, "capex")
    assert hit["thstrm_amount"] == pytest.approx(1146596305)
    assert len(hit["component_rows"]) == 3


def test_select_cf_total_capex_can_select_frmtrm_components():
    rows = [
        {"sj_div": "CF", "account_id": "dart_PurchaseOfBuildings", "account_nm": "건물의 취득", "thstrm_amount": "1", "frmtrm_amount": "477612030"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfConstructionInProgress", "account_nm": "건설중인자산의 취득", "thstrm_amount": "2", "frmtrm_amount": "2061606001"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfLand", "account_nm": "토지의 취득", "thstrm_amount": "3", "frmtrm_amount": "204690870"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "4", "frmtrm_amount": "1761743200"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfOfficeEquipment", "account_nm": "비품의 취득", "thstrm_amount": "5", "frmtrm_amount": "90665758"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfVehicles", "account_nm": "차량운반구의 취득", "thstrm_amount": "6", "frmtrm_amount": "0"},
        {"sj_div": "CF", "account_id": "-표준계정코드 미사용-", "account_nm": "공구와기구의 취득", "thstrm_amount": "7", "frmtrm_amount": "5164412270"},
        {"sj_div": "CF", "account_id": "-표준계정코드 미사용-", "account_nm": "시설장치의 취득", "thstrm_amount": "8", "frmtrm_amount": "125570000"},
    ]
    hit = fin_truth.select_cf_total(rows, "capex", amount_col="frmtrm_amount")
    assert hit["frmtrm_amount"] == pytest.approx(9886300129)
    assert fin_truth.expected_financial_fnguide_basis("000180", 2023, 4, "CFS", "net_income", "is_derived_q4") == pytest.approx(-8712135367, rel=1e-9)


def test_select_capex_accepts_combined_ppe_investment_property_cf_line():
    hit = fin_truth.select_cf_total([{
        "sj_div": "CF", "sj_nm": "현금흐름표",
        "account_id": "ifrs-full_PurchaseOfInvestmentProperty",
        "account_nm": "유형자산 및 투자부동산의 취득",
        "thstrm_amount": "-892330951",
        }], "capex", allow_combined_ppe_ip=True)
    assert hit["thstrm_amount"] == 892330951
    assert hit["combined_ppe_investment_property"] is True


def test_select_capex_prefers_pure_ppe_over_combined_line():
    rows = [
        {"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "10"},
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfInvestmentProperty", "account_nm": "유형자산 및 투자부동산의 취득", "thstrm_amount": "90"},
    ]
    assert fin_truth.select_cf_total(rows, "capex")["thstrm_amount"] == 10


@pytest.mark.parametrize("label", [
    "건물부속설비의 취득", "건설중인 유형자산의 취득", "공구기구비품의 취득",
    "방송기계의 취득", "방송수신장치의 취득", "사무용비품의 취득",
    "투자활동으로 분류된 유형자산의 취득",
])
def test_select_capex_accepts_each_capex14_component_label(label):
    rows = [{"sj_div": "CF", "account_id": "dart_capex14_component", "account_nm": label, "thstrm_amount": "7"}]
    assert fin_truth.select_cf_total(rows, "capex")["thstrm_amount"] == pytest.approx(7)


@pytest.mark.parametrize("label", ["유형자산 취득관련 차입원가", "유형자산선급금의 증가"])
def test_select_capex_excludes_capex14_policy_change_labels(label):
    rows = [{"sj_div": "CF", "account_id": "dart_capex14_policy_change", "account_nm": label, "thstrm_amount": "7"}]
    assert fin_truth.select_cf_total(rows, "capex") is None


def test_058860_q3_capex_allows_combined_previous_period_difference():
    import gzip, json
    from scripts.review import sessionB_capex_v21_20261106 as v21
    def val(q):
        rows=json.loads(gzip.decompress(v21.path("058860",2025,q,"OFS").read_bytes()))
        return fin_truth.select_cf_total(rows,"capex",allow_combined_ppe_ip=True)["thstrm_amount"]
    h2, h3 = val(2), val(3)
    assert h2 == pytest.approx(892330951)
    assert h3 == pytest.approx(1942070532)
    assert h3 - h2 == pytest.approx(1049739581)


def test_033790_q1_ofs_capex_component_is_selected():
    from scripts.review import sessionB_capex_v21_20261106 as v21
    assert v21.m("033790", 2026, 1, "OFS")["value"] == pytest.approx(3939000)


def test_014710_adds_construction_to_reported_ppe_total():
    rows = [
        {"sj_div":"CF", "account_id":"ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "account_nm":"투자활동으로 분류된 유형자산의 취득", "thstrm_amount":"202904244"},
        {"sj_div":"CF", "account_id":"dart_PurchaseOfConstructionInProgress", "account_nm":"건설중인자산의 취득", "thstrm_amount":"760364409"},
        {"sj_div":"CF", "account_id":"dart_PurchaseOfFinanceLeaseAssets", "account_nm":"금융리스자산의 취득", "thstrm_amount":"81500000"},
    ]
    hit = fin_truth.select_cf_total(rows, "capex", allow_cip_addon=True)
    assert hit["thstrm_amount"] == 1044768653
    assert hit["aggregate_plus_construction"] is True

def test_select_capex_adds_separately_disclosed_rental_asset():
    rows = [
        {"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "100"},
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfOtherLongtermAssetsClassifiedAsInvestingActivities", "account_nm": "렌탈자산의 취득", "thstrm_amount": "25"},
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfRightofuseAssets", "account_nm": "사용권자산의 취득", "thstrm_amount": "999"},
        {"sj_div": "CF", "account_id": "dart_IncreaseInGuaranteeDeposits", "account_nm": "임차보증금의 증가", "thstrm_amount": "50"},
    ]
    hit = fin_truth.select_cf_total(rows, "capex")
    assert hit["thstrm_amount"] == pytest.approx(125)
    assert hit["lease_asset_addon"] == pytest.approx(25)

def test_select_capex_excludes_lease_proceeds_and_rou():
    rows = [
        {"sj_div": "CF", "account_id": "dart_PurchaseOfFinanceLeaseAssets", "account_nm": "금융리스자산의 취득", "thstrm_amount": "25"},
        {"sj_div": "CF", "account_id": "ifrs-full_ProceedsFromOtherLongtermAssetsClassifiedAsInvestingActivities", "account_nm": "렌탈자산의 취득", "thstrm_amount": "99"},
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfRightofuseAssets", "account_nm": "사용권자산의 취득", "thstrm_amount": "999"},
    ]
    assert fin_truth.select_cf_total(rows, "capex")["thstrm_amount"] == pytest.approx(25)

def test_select_capex_combined_ppe_lease_aggregate_is_not_added_twice():
    rows = [
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "account_nm": "유형자산 및 렌탈자산의 취득", "thstrm_amount": "100"},
    ]
    assert fin_truth.select_cf_total(rows, "capex")["thstrm_amount"] == pytest.approx(100)

def test_select_capex_combined_aggregate_adds_only_separate_rental_row():
    rows = [
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "account_nm": "유형자산 및 렌탈자산의 취득", "thstrm_amount": "100"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfFinanceLeaseAssets", "account_nm": "렌탈자산의 취득", "thstrm_amount": "25"},
    ]
    assert fin_truth.select_cf_total(rows, "capex")["thstrm_amount"] == pytest.approx(125)

def test_032620_2025_capex_stays_10106561549():
    rows = [
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "account_nm": "유형자산 및 렌탈자산의 취득", "thstrm_amount": "1691785480"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfFinanceLeaseAssets", "account_nm": "렌탈자산의 취득", "thstrm_amount": "8414776069"},
    ]
    assert fin_truth.select_cf_total(rows, "capex")["thstrm_amount"] == 10106561549


@pytest.mark.parametrize("rows, want", [
    ([
        {"sj_div": "CF", "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "account_nm": "유형자산의 취득", "thstrm_amount": "100"},
        {"sj_div": "CF", "account_id": "dart_PurchaseOfMachinery", "account_nm": "기계장치의 취득", "thstrm_amount": "900"},
        {"sj_div": "CF", "account_id": "ifrs-full_InterestPaidClassifiedAsInvestingActivities", "account_nm": "이자지급", "thstrm_amount": "500"},
    ], 100.0),
    ([
        {"sj_div": "CF", "account_id": "-표준계정코드 미사용-", "account_nm": "건설중인자산의 취득", "thstrm_amount": "300"},
        {"sj_div": "CF", "account_id": "ifrs-full_InterestPaidClassifiedAsInvestingActivities", "account_nm": "이자지급", "thstrm_amount": "500"},
    ], 300.0),
], ids=["aggregate_wins", "component_pattern_only"])
def test_capex_aggregate_and_component_whitelist(rows, want):
    assert float(fin_truth.select_cf_total(rows, "capex")["thstrm_amount"]) == pytest.approx(want)


def test_preferred_net_income_account_is_parent_for_cfs():
    assert fin_truth.fin_norm.preferred_financial_account_ids("net_income", "CFS")[0] == "ifrs-full_ProfitLossAttributableToOwnersOfParent"


def test_raw_account_distinguishes_profitloss_accounts():
    assert fin_truth.fin_norm.raw_account("000080", 2023, 1, "CFS", "ifrs-full_ProfitLoss") == pytest.approx(21973525914)
    assert fin_truth.fin_norm.raw_account("000080", 2023, 1, "CFS", "ifrs-full_ProfitLossAttributableToOwnersOfParent") == pytest.approx(21995007012)
    assert fin_truth.fin_norm.raw_account("000080", 2024, 1, "CFS", "ifrs-full_ProfitLoss", "frmtrm_q_amount") == pytest.approx(21973525914)


def test_financial_target_rows_separates_annual_copy_and_q4():
    rows = [
        {"id": 142369, "stock_code": "000150", "year": 2020, "quarter": 4,
         "is_annual": True, "report_type": "CFS", "net_income": -553308372608},
        {"id": 142370, "stock_code": "000150", "year": 2020, "quarter": 4,
         "is_annual": False, "report_type": "CFS", "net_income": -100},
    ]
    got = fin_truth.financial_target_rows(rows, "000150", 2020, 4, "CFS")
    assert [(r["id"], k) for r, k in got] == [(142369, "is_annual_copy"), (142370, "is_derived_q4")]
    assert fin_truth.expected_financial_restated_krw("000150", 2020, 0, "CFS", "net_income", "is_annual") is not None
    assert not any(k == "is_derived_q4" and r["id"] == 142369 for r, k in got)


def test_financial_target_rows_returns_all_same_kind_rows():
    rows = [
        {"id": 1, "stock_code": "267250", "year": 2021, "quarter": 4, "is_annual": True, "report_type": "CFS"},
        {"id": 2, "stock_code": "267250", "year": 2021, "quarter": 4, "is_annual": False, "report_type": "CFS"},
        {"id": 3, "stock_code": "267250", "year": 2021, "quarter": 4, "is_annual": False, "report_type": "CFS"},
    ]
    got = fin_truth.financial_target_rows(rows, "267250", 2021, 4, "CFS")
    assert [k for _, k in got] == ["is_annual_copy", "is_derived_q4", "is_derived_q4"]

@pytest.mark.parametrize("code,y,q,fs,field,want", [
    ("000300", 2021, 3, "OFS", "operating_profit", 936006248),
    ("000300", 2021, 3, "OFS", "revenue", 36252694535),
    ("000300", 2021, 3, "OFS", "net_income", 521861237),
    ("003010", 2022, 2, "CFS", "operating_profit", 999302927),
    ("004590", 2022, 0, "CFS", "net_income", 11790092892),
])
def test_financial_quarter_uses_thstrm_three_month_value(code, y, q, fs, field, want):
    kind = "is_quarter" if q in (1, 2, 3) else "is_annual"
    assert fin_truth.expected_financial_krw(code, y, q, fs, field, kind) == pytest.approx(want, rel=1e-9)


def test_fx_guard_supports_financial_fields():
    value = fin_truth.expected_financial_krw("900250", 2025, 0, "CFS", "net_income", "is_annual")
    assert fin_truth.guard_fx_write("900250", 2025, 0, "CFS", "net_income", value)
    with pytest.raises(ValueError, match="raw-currency"):
        fin_truth.guard_fx_write("900250", 2025, 0, "CFS", "net_income", -9105398)

def test_008700_fx_guard_blocks_raw_and_accepts_krw():
    with pytest.raises(ValueError, match="raw-currency"):
        fin_truth.guard_fx_write("008700", 2022, 0, "CFS", "operating_cf", 25987798)
    assert fin_truth.guard_fx_write("008700", 2022, 0, "CFS", "operating_cf", 32900000000)
    assert fin_truth.guard_fx_write("900340", 2026, 2, "CFS", "operating_cf_q", 12692643909)
    with pytest.raises(ValueError, match="blocked"):
        fin_truth.guard_fx_write("900340", 2026, 2, "CFS", "operating_cf_q", 97166970)
    assert fin_truth.guard_fx_write("900340", 2026, 2, "CFS", "operating_cf_q", 97166970, mode="raw_only")

def test_column_kind_and_q4_scope():
    row = {"stock_code": "X", "year": 2022, "report_type": "CFS", "quarter": 4, "is_annual": False, "value_type": "derived_q4"}
    assert fin_truth.column_kind({"quarter": 0, "is_annual": True, "value_type": None}, "operating_cf") == "annual"
    assert fin_truth.column_kind({"quarter": 0, "is_annual": True, "value_type": None}, "operating_cf_q") is None
    assert fin_truth.column_kind(row, "operating_cf") == "annual"
    assert fin_truth.column_kind(row, "operating_cf_q") == "derived_q4"
    assert fin_truth.column_kind({"quarter": 2, "is_annual": False, "value_type": "cumulative→derived"}, "operating_cf") == "cumulative"
    assert fin_truth.column_kind({"quarter": 2, "is_annual": False, "value_type": "cumulative→derived"}, "operating_cf_q") == "q3m"
    assert len(fin_truth.q4_recalc_targets({"stock_code": "X", "year": 2022, "report_type": "CFS"}, [row, {**row, "report_type": "OFS"}])) == 1

def test_collector_keeps_value_when_guard_has_non_value_error(monkeypatch):
    import collectors.fnguide_financial_collector as collector
    monkeypatch.setattr(collector.fin_truth, "guard_fx_write", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("fx service unavailable")))
    assert collector._guard_collected_fx("008700", 2022, 0, "CFS", "operating_cf", 123.0) == 123.0

def test_collector_guard_source_error_and_non_fx_skip(monkeypatch):
    import collectors.fnguide_financial_collector as collector
    collector._FX_REPORTING_CODES.clear()
    monkeypatch.setattr(collector.fin_truth, "source_currency", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("raw unavailable")))
    assert collector._guard_collected_fx("005930", 2022, 0, "CFS", "operating_cf", 123.0) == 123.0
    collector._FX_REPORTING_CODES.add("008700")
    assert collector._guard_collected_fx("008700", 2022, 0, "CFS", "operating_cf", 123.0) == 123.0
