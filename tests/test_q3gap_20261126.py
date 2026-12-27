"""Q3GAP 2026-11-26: raw-line regression tests for the Q3 catch-up loader fixes.

Every fixture line below is copied from the real DART raw cache
(/data_raw/dart_fnltt/<code>/2026_3_<fs>.json.gz) for the named stock.
"""
import sqlite3

import pytest

import collect_dart_cashflow_batch as cf
from scripts.ops import quarter_catchup_20261121 as qc


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE stock_universe(stock_code TEXT, stock_type TEXT);
        CREATE TABLE dart_disclosures(stock_code TEXT, report_nm TEXT, rcept_no TEXT, rcept_dt TEXT);
        CREATE TABLE financial_data(
          id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
          is_annual INT, report_type TEXT, revenue REAL, operating_profit REAL,
          net_income REAL, total_assets REAL, total_liabilities REAL,
          total_equity REAL, data_source TEXT
        );
        CREATE TABLE cash_flow_data(
          id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
          is_annual INT, report_type TEXT, operating_cf REAL, investing_cf REAL,
          financing_cf REAL, capex REAL, cash_end REAL, depreciation REAL,
          data_source TEXT
        );
        """
    )
    return conn


def _row(sj, account_id, account_nm, amount):
    return {"sj_div": sj, "account_id": account_id, "account_nm": account_nm,
            "thstrm_amount": None if amount is None else str(amount)}


def _gates(rows, fs, payload):
    target = {"stock_code": "000000", "year": 2026, "quarter": 3, "is_annual": False}
    return qc.financial_gates(_conn(), target, fs, rows, payload)


# ── 005110 CFS: negative NCI must not fail the consolidated BS identity ──────
ROWS_005110 = [
    _row("BS", "ifrs-full_Assets", "자산총계", 42136665454),
    _row("BS", "ifrs-full_Liabilities", "부채총계", 37247809973),
    _row("BS", "ifrs-full_Equity", "자본총계", 4888855481),
    _row("BS", "ifrs-full_EquityAttributableToOwnersOfParent",
         "지배기업의 소유주에게 귀속되는 자본", 12945390000),
    _row("BS", "ifrs-full_NoncontrollingInterests", "비지배지분", -8056534519),
    _row("CIS", "dart_OperatingIncomeLoss", "영업이익(손실)", 1162819951),
    _row("CIS", "ifrs-full_ProfitLoss", "당기순이익(손실)", 1361579297),
    _row("CIS", "ifrs-full_ProfitLossAttributableToOwnersOfParent",
         "지배기업의 소유주에게 귀속되는 당기순이익(손실)", 1421650575),
]


def test_cfs_identity_uses_total_equity_so_negative_nci_passes():
    assert qc._raw_total_equity(ROWS_005110, "CFS") == 4888855481
    # Payload total_equity stays parent-attributable per policy (docs line 41).
    assert qc._raw_value(ROWS_005110, "total_equity", "CFS") == 12945390000
    payload = {"revenue": 602362654, "operating_profit": 1162819951,
               "net_income": 1421650575, "total_assets": 42136665454,
               "total_liabilities": 37247809973, "total_equity": 12945390000}
    _, reasons = _gates(ROWS_005110, "CFS", payload)
    assert "bs_identity" not in {r["reason"] for r in reasons}


# ── 100790 CFS: '비지배지분부채' is a liability line, not NCI ────────────────
ROWS_100790 = [
    _row("BS", "ifrs-full_Assets", "자산총계", 1050130701309),
    _row("BS", "ifrs-full_Liabilities", "부채총계", 670706531059),
    _row("BS", "ifrs-full_Equity", "자본총계", 379424170250),
    _row("BS", "ifrs-full_EquityAndLiabilities", "자본과 부채", 1050130701309),
    _row("BS", "-표준계정코드 미사용-", "비지배지분부채", 635179556767),
    _row("CIS", "ifrs-full_Revenue", "I. 영업수익", -15815018012),
    _row("CIS", "ifrs-full_ProfitLossFromOperatingActivities", "III. 영업이익", -36620314813),
    _row("CIS", "ifrs-full_ProfitLoss", "VII. 당기순이익", -27986712501),
]


def test_nci_liability_label_is_not_treated_as_nci():
    assert qc._raw_nci(ROWS_100790) is None
    assert qc._raw_value(ROWS_100790, "total_equity", "CFS") == 379424170250
    payload = {"revenue": -15815018012, "operating_profit": -36620314813,
               "net_income": -27986712501, "total_assets": 1050130701309,
               "total_liabilities": 670706531059, "total_equity": 379424170250}
    _, reasons = _gates(ROWS_100790, "CFS", payload)
    assert "raw_mismatch" not in {r["reason"] for r in reasons}


# ── 008040 OFS: zero Assets/Liabilities rows, only E+L total is populated ───
ROWS_008040 = [
    _row("BS", "ifrs-full_Assets", "자산총계", 0),
    _row("BS", "ifrs-full_Liabilities", "부채총계", 0),
    _row("BS", "ifrs-full_Equity", "자본총계", 108935585081),
    _row("BS", "ifrs-full_EquityAndLiabilities", "자본과부채총계", 464466479072),
    _row("CIS", "ifrs-full_Revenue", "수익", 175101328562),
    _row("CIS", "dart_OperatingIncomeLoss", "영업이익(손실)", 2434535201),
    _row("CIS", "ifrs-full_ProfitLoss", "당기순이익(손실)", -3594109718),
]


def test_zero_assets_liabilities_fall_back_to_equity_and_liabilities_total():
    assert qc._raw_value(ROWS_008040, "total_assets", "OFS") == 464466479072
    assert qc._raw_value(ROWS_008040, "total_liabilities", "OFS") == 355530893991
    payload = {"revenue": 175101328562, "operating_profit": 2434535201,
               "net_income": -3594109718, "total_assets": 464466479072,
               "total_liabilities": 355530893991, "total_equity": 108935585081}
    _, reasons = _gates(ROWS_008040, "OFS", payload)
    assert "raw_mismatch" not in {r["reason"] for r in reasons}


# ── loss-only labels are printed positive in DART raw ──────────────────────
ROWS_192410 = [
    _row("CIS", "dart_OperatingIncomeLoss", "영업이익(손실)", -3435928372),
    _row("CIS", "ifrs-full_ProfitLoss", "분기순손실", 32892071169),
    _row("CIS", "ifrs-full_ProfitLossAttributableToOwnersOfParent", "지배기업 소유주지분", 32892071169),
]
ROWS_251630 = [
    _row("CIS", "dart_OperatingIncomeLoss", "영업손실", 677971428),
    _row("CIS", "ifrs-full_ProfitLoss", "분기순손실", -1404691478),
]
ROWS_336370 = [
    _row("IS", "dart_OperatingIncomeLoss", "영업손실", 73535723),
    _row("IS", "ifrs-full_ProfitLoss", "분기순손실", -23812631282),
]


def test_loss_only_labels_are_normalized_to_negative():
    assert qc._raw_value(ROWS_192410, "net_income", "CFS") == -32892071169
    assert qc._raw_value(ROWS_251630, "operating_profit", "CFS") == -677971428
    assert qc._raw_value(ROWS_336370, "operating_profit", "OFS") == -73535723
    # '영업이익(손실)' label is sign-carrying; a negative value stays negative.
    assert qc._raw_value(ROWS_192410, "operating_profit", "CFS") == -3435928372


# ── cash-flow totals: exact IDs first (labels vary by filer) ────────────────
ROWS_000370 = [
    _row("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities", "영업활동순현금흐름", 1065056313000),
    _row("CF", "ifrs-full_CashFlowsFromUsedInInvestingActivities", "투자활동순현금흐름", -879918541000),
    _row("CF", "ifrs-full_CashFlowsFromUsedInFinancingActivities", "재무활동순현금흐름", -50014804000),
    _row("CF", "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
         "투자부동산 및 유형자산의 취득", 20438348000),
]
ROWS_024110 = [
    _row("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities", "영업활동으로 인한 순현금흐름", -17744474000000),
    _row("CF", "ifrs-full_CashFlowsFromUsedInInvestingActivities", "투자활동순현금흐름", -8427502000000),
    _row("CF", "ifrs-full_CashFlowsFromUsedInFinancingActivities", "재무활동순현금흐름", 15214741000000),
]


def test_cf_exact_ids_win_even_when_labels_are_nonstandard():
    assert cf.extract_cf_values(ROWS_000370) == {
        "operating_cf": 1065056313000, "investing_cf": -879918541000,
        "financing_cf": -50014804000, "capex": 20438348000}
    assert qc._raw_cf_value(ROWS_024110, "operating_cf") == -17744474000000
    assert qc._raw_cf_value(ROWS_024110, "financing_cf") == 15214741000000


# ── 204210 / 003470: rows that were shipped as 'ok' but had partial core CF ──
# Before the fix these two stocks stored only some of the three activity totals
# because the old collector ignored these exact labels; both raw sets are
# standard IDs with roman-prefixed / '순현금흐름' text (2026_3_ CFS cache).
ROWS_204210 = [
    _row("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities", "Ⅰ.영업활동현금흐름", -379886605),
    _row("CF", "ifrs-full_CashFlowsFromUsedInInvestingActivities", "투자활동현금흐름", -243509123),
    _row("CF", "ifrs-full_CashFlowsFromUsedInFinancingActivities", "재무활동현금흐름", 471243503),
]
ROWS_003470 = [
    _row("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities", "Ⅰ. 영업활동순현금흐름", -352446972000),
    _row("CF", "ifrs-full_CashFlowsFromUsedInInvestingActivities", "투자활동현금흐름", -22270076000),
    _row("CF", "ifrs-full_CashFlowsFromUsedInFinancingActivities", "Ⅲ.재무활동으로 인한 현금흐름", 516638280000),
]


def test_partial_cf_ok_rows_become_core_complete():
    assert cf.extract_cf_values(ROWS_204210) == {
        "operating_cf": -379886605, "investing_cf": -243509123,
        "financing_cf": 471243503}
    assert cf.extract_cf_values(ROWS_003470) == {
        "operating_cf": -352446972000, "investing_cf": -22270076000,
        "financing_cf": 516638280000}


# ── capex: substring matching picked an adjustment row (000080) ─────────────
ROWS_000080 = [
    _row("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities", "영업활동현금흐름", 219361707072),
    _row("CF", "ifrs-full_CashFlowsFromUsedInInvestingActivities", "투자활동현금흐름", -104575003579),
    _row("CF", "ifrs-full_CashFlowsFromUsedInFinancingActivities", "재무활동현금흐름", -76085628365),
    _row("CF", "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "유형자산의 취득", 120103386994),
    _row("CF", "-표준계정코드 미사용-", "기타채무(유형자산 취득)의 감소(증가)", -3186699944),
]


def test_capex_exact_id_beats_substring_adjustment_row():
    values = cf.extract_cf_values(ROWS_000080)
    assert values["capex"] == 120103386994
    assert values["operating_cf"] == 219361707072


# ── legacy rows without a standard ID: exact labels only (419050) ──────────
ROWS_419050 = [
    _row("CF", "-표준계정코드 미사용-", "영업활동현금흐름", 1179513375),
    _row("CF", "-표준계정코드 미사용-", "영업활동으로부터 창출된 현금흐름", 5752248935),
    _row("CF", "ifrs-full_CashFlowsFromUsedInInvestingActivities", "투자활동현금흐름", -22463253838),
    _row("CF", "ifrs-full_CashFlowsFromUsedInFinancingActivities", "재무활동현금흐름", 29640970966),
    _row("CF", "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
         "유형자산의 취득", 17466560379),
]
# 000500 CF 라벨은 로마숫자 접두를 달고 온다(원문 그대로).
ROWS_000500 = [
    _row("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities", "Ⅰ. 영업활동으로 인한 현금흐름", -158933854000),
    _row("CF", "ifrs-full_CashFlowsFromUsedInInvestingActivities", "Ⅱ. 투자활동으로 인한 현금흐름", -26303519000),
    _row("CF", "ifrs-full_CashFlowsFromUsedInFinancingActivities", "Ⅲ. 재무활동으로 인한 현금흐름", 86316023000),
]


def test_cf_exact_label_fallback_and_subtotal_exclusion():
    values = cf.extract_cf_values(ROWS_419050)
    assert values == {"operating_cf": 1179513375, "investing_cf": -22463253838,
                      "financing_cf": 29640970966, "capex": 17466560379}
    assert cf.extract_cf_values(ROWS_000500) == {
        "operating_cf": -158933854000, "investing_cf": -26303519000,
        "financing_cf": 86316023000}
    assert cf._cf_label_key("Ⅰ. 영업활동으로 인한 현금흐름") == "영업활동으로인한현금흐름"


def test_cashflow_gate_uses_the_same_extractor():
    values = cf.extract_cf_values(ROWS_000370)
    ok, reasons = qc.cashflow_gates(ROWS_000370, values)
    assert ok, reasons
    bad = dict(values, capex=1)
    ok, reasons = qc.cashflow_gates(ROWS_000370, bad)
    assert not ok and reasons[0]["reason"] == "cashflow_raw_mismatch"
