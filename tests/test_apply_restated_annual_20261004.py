import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("apply_restated", ROOT / "scripts/review/apply_restated_annual_20261004.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_restated_values_pick_the_comparative_lines():
    payload = {"list": [
        {"sj_div": "IS", "account_id": "ifrs-full_GrossProfit", "account_nm": "매출총이익", "frmtrm_amount": "11"},
        {"sj_div": "IS", "account_id": "ifrs-full_CostOfSales", "account_nm": "매출원가", "frmtrm_amount": "7"},
        {"sj_div": "IS", "account_id": "ifrs-full_ProfitLossBeforeTax", "account_nm": "법인세비용차감전순이익", "frmtrm_amount": "4"},
        {"sj_div": "IS", "account_id": "ifrs-full_IncomeTaxExpenseContinuingOperations", "account_nm": "법인세비용", "frmtrm_amount": "1"},
        {"sj_div": "IS", "account_id": "ifrs-full_ProfitLoss", "account_nm": "당기순이익", "frmtrm_amount": "3"},
    ]}
    assert MODULE.restated_line_values(payload, "CFS") == {
        "gross_profit": 11.0, "cost_of_sales": 7.0, "pretax_income": 4.0, "tax_expense": 1.0,
    }


def test_ambiguous_restated_line_is_skipped():
    payload = {"list": [
        {"sj_div": "IS", "account_id": "ifrs-full_GrossProfit", "account_nm": "매출총이익", "frmtrm_amount": "11"},
        {"sj_div": "IS", "account_id": "ifrs_GrossProfit", "account_nm": "매출총이익", "frmtrm_amount": "12"},
    ]}
    assert MODULE.restated_line_values(payload, "CFS") == {}


def test_existing_restated_fields_remain_mapped():
    assert MODULE.FD["revenue"] == "revenue"
    assert MODULE.FD["operating_profit"] == "operating_profit"
    assert MODULE.FD["total_assets"] == "total_assets"
    assert MODULE.FD["total_liabilities"] == "total_liabilities"
