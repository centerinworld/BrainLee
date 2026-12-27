"""Fixture tests for scripts/review/owner_raw_check.py (no DB, no real raw tree)."""
import csv
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "review"))

import owner_raw_check as orc  # noqa: E402


def _row(sj, aid, nm, **amounts):
    r = {"sj_div": sj, "account_id": aid, "account_nm": nm}
    r.update({k: str(v) for k, v in amounts.items()})
    return r


def _write(root, code, y, q, fs, rows, reprt=None, as_dict=False):
    d = Path(root) / code
    d.mkdir(parents=True, exist_ok=True)
    if reprt:
        for r in rows:
            r["reprt_code"] = reprt
    payload = {"status": "000", "list": rows} if as_dict else rows
    (d / f"{y}_{q}_{fs}.json.gz").write_bytes(gzip.compress(json.dumps(payload).encode()))


def _owner(code, y, q, ann, fs, field, val, col="after"):
    return {"stock_code": code, "year": str(y), "quarter": str(q), "is_annual": ann,
            "report_type": fs, "field": field, col: str(val)}


DEC = orc.fiscal_key_fn({}, ())


def _check(tmp_path, rows, roots=None, key=DEC, restated=False):
    src = orc.RawSource(roots or [tmp_path / "raw"])
    return orc.check_rows(rows, src, key, restated=restated)


def test_q1_q3_flow_uses_three_month_amount(tmp_path):
    _write(tmp_path / "raw", "000100", 2025, 2, "CFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=300, thstrm_add_amount=700)], reprt="11012")
    res = _check(tmp_path, [_owner("000100", 2025, 2, "False", "CFS", "revenue", 300),
                            _owner("000100", 2025, 2, "False", "CFS", "revenue", 700)])
    assert [r["status"] for r in res] == ["match", "mismatch"]


def test_q4_flow_uses_q3_cumulative_not_three_month(tmp_path):
    raw = tmp_path / "raw"
    _write(raw, "000200", 2024, 0, "OFS", [
        _row("IS", "ifrs-full_CostOfSales", "매출원가", thstrm_amount=1000)], reprt="11011")
    _write(raw, "000200", 2024, 3, "OFS", [
        _row("IS", "ifrs-full_CostOfSales", "매출원가", thstrm_amount=250, thstrm_add_amount=720)], reprt="11014")
    good = 1000 - 720
    wrong = 1000 - 250  # annual minus Q3 3-month: must NOT match
    res = _check(tmp_path, [_owner("000200", 2024, 4, "False", "OFS", "cost_of_sales", good),
                            _owner("000200", 2024, 4, "False", "OFS", "cost_of_sales", wrong)])
    assert res[0]["status"] == "match" and res[0]["how"] == "q4_annual_minus_q3_cum"
    assert res[1]["status"] == "mismatch"


def test_annual_rows_and_q4_balance_and_legacy_slot4_file(tmp_path):
    raw = tmp_path / "raw"
    _write(raw, "000300", 2023, 4, "CFS", [  # annual saved as slot 4
        _row("BS", "ifrs-full_Assets", "자산총계", thstrm_amount=5000),
        _row("BS", "ifrs-full_Liabilities", "부채총계", thstrm_amount=3000),
        _row("BS", "ifrs-full_EquityAttributableToOwnersOfParent", "지배기업 소유주지분", thstrm_amount=1800),
        _row("BS", "ifrs-full_Equity", "자본총계", thstrm_amount=2000),
        _row("BS", "ifrs-full_CashAndCashEquivalents", "현금및현금성자산", thstrm_amount=77),
        _row("IS", "ifrs-full_GrossProfit", "매출총이익", thstrm_amount=444)], reprt="11011")
    res = _check(tmp_path, [
        _owner("000300", 2023, 0, "true", "CFS", "gross_profit", 444),
        _owner("000300", 2023, 4, "true", "CFS", "gross_profit", 444),
        _owner("000300", 2023, 4, "False", "CFS", "total_assets", 5000),
        _owner("000300", 2023, 4, "False", "CFS", "total_liabilities", 3000),
        _owner("000300", 2023, 4, "False", "CFS", "total_equity", 1800),
        _owner("000300", 2023, 4, "False", "CFS", "cash", 77, col="new_value"),
    ])
    assert [r["status"] for r in res] == ["match"] * 6
    # OFS equity = total equity; a CFS row claiming total equity is a mismatch
    res2 = _check(tmp_path, [_owner("000300", 2023, 4, "False", "CFS", "total_equity", 2000)])
    assert res2[0]["status"] == "mismatch"


def test_annual_null_quarter_is_checked_as_annual_slot_zero(tmp_path):
    raw = tmp_path / "raw"
    _write(raw, "000301", 2023, 0, "CFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=500)
    ], reprt="11011")
    res = _check(tmp_path, [{
        "stock_code": "000301", "year": "2023", "quarter": "",
        "is_annual": "True", "report_type": "CFS", "field": "revenue",
        "after": "500"
    }])
    assert res[0]["status"] == "match"
    assert res[0]["how"] == "annual"


def test_non_december_filer_maps_fiscal_quarter_to_dart_key(tmp_path):
    raw = tmp_path / "raw"
    # March year-end: fiscal 2026 Q1 (Apr-Jun 2025) is DART bsns_year 2025 report 1.
    _write(raw, "000400", 2025, 1, "OFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=111)], reprt="11013")
    _write(raw, "000400", 2026, 1, "OFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=999)], reprt="11013")
    # Fiscal 2026 annual = DART 2026 annual; Q3 = DART 2025 report 3 (Oct-Dec 2025).
    _write(raw, "000400", 2026, 0, "OFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=1000)], reprt="11011")
    _write(raw, "000400", 2025, 3, "OFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=260, thstrm_add_amount=730)], reprt="11014")
    key = orc.fiscal_key_fn({"000400": 3}, ())
    rows = [_owner("000400", 2026, 1, "False", "OFS", "revenue", 111),
            _owner("000400", 2026, 4, "False", "OFS", "revenue", 270)]
    res = _check(tmp_path, rows, key=key)
    assert [r["status"] for r in res] == ["match", "match"]
    assert res[0]["how"] == "q1_3m"
    assert res[1]["how"] == "q4_annual_minus_q3_cum"
    dec = _check(tmp_path, rows, key=orc.fiscal_key_fn(assume_december=True))
    assert [r["status"] for r in dec] == ["mismatch", "no_file"]
    assert key("000400", 2026, 3) == (2025, 3)


def test_restated_mode_uses_next_year_prior_columns(tmp_path):
    raw = tmp_path / "raw"
    _write(raw, "000500", 2023, 0, "CFS", [
        _row("IS", "ifrs-full_GrossProfit", "매출총이익", thstrm_amount=9, frmtrm_amount=400)], reprt="11011")
    _write(raw, "000500", 2023, 3, "CFS", [
        _row("IS", "ifrs-full_GrossProfit", "매출총이익", thstrm_amount=1, thstrm_add_amount=2,
             frmtrm_q_amount=95, frmtrm_add_amount=290)], reprt="11014")
    _write(raw, "000500", 2023, 2, "CFS", [
        _row("IS", "ifrs-full_GrossProfit", "매출총이익", thstrm_amount=1, frmtrm_q_amount=101)], reprt="11012")
    rows = [_owner("000500", 2022, 0, "true", "CFS", "gross_profit", 400),
            _owner("000500", 2022, 2, "false", "CFS", "gross_profit", 101),
            _owner("000500", 2022, 4, "false", "CFS", "gross_profit", 110),
            _owner("000500", 2022, 1, "false", "CFS", "total_assets", 5)]
    res = _check(tmp_path, rows, restated=True)
    assert [r["status"] for r in res] == ["match", "match", "match", "no_line"]
    assert res[2]["how"] == "restated_q4_annual_minus_q3_cum"
    assert res[3]["how"] == "restated_balance_unavailable"


def test_staging_fallback_dict_layout_and_missing_statuses(tmp_path):
    raw, stg = tmp_path / "raw", tmp_path / "stg"
    raw.mkdir()
    _write(stg, "000600", 2025, 1, "CFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=50)], reprt="11013", as_dict=True)
    rows = [_owner("000600", 2025, 1, "False", "CFS", "revenue", 50),
            _owner("000600", 2025, 1, "False", "CFS", "interest_expense", 5),
            _owner("000600", 2025, 2, "False", "CFS", "revenue", 5)]
    res = _check(tmp_path, rows, roots=[raw, stg])
    assert [r["status"] for r in res] == ["match", "no_line", "no_file"]
    assert "/stg/" in res[0]["files"]


def test_wrong_reprt_code_file_is_skipped(tmp_path):
    _write(tmp_path / "raw", "000700", 2025, 0, "OFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=1)], reprt="11014")
    res = _check(tmp_path, [_owner("000700", 2025, 0, "true", "OFS", "revenue", 1)])
    assert res[0]["status"] == "no_file"


def test_sign_rules_loss_labels_tax_and_parent_net_income(tmp_path):
    rows_raw = [
        _row("IS", "dart_OperatingIncomeLoss", "영업손실", thstrm_amount=30),
        _row("IS", "ifrs-full_ProfitLossBeforeTax", "법인세비용차감전순손실", thstrm_amount=40),
        _row("IS", "ifrs-full_IncomeTaxExpenseContinuingOperations", "법인세비용(수익)", thstrm_amount=10_000_000),
        _row("IS", "ifrs-full_ProfitLoss", "당기순이익(손실)", thstrm_amount=-10_000_040),
        _row("IS", "ifrs-full_ProfitLossAttributableToOwnersOfParent", "지배기업 소유주지분", thstrm_amount=-9_000_000),
        _row("CIS", "ifrs-full_ComprehensiveIncome", "총포괄이익", thstrm_amount=-123),
        _row("IS", "ifrs-full_InterestExpense", "이자비용", thstrm_amount=7),
    ]
    _write(tmp_path / "raw", "000800", 2025, 1, "CFS", rows_raw, reprt="11013")
    res = _check(tmp_path, [
        _owner("000800", 2025, 1, "False", "CFS", "operating_profit", -30),
        _owner("000800", 2025, 1, "False", "CFS", "operating_profit", 30),
        _owner("000800", 2025, 1, "False", "CFS", "pretax_income", -40),
        _owner("000800", 2025, 1, "False", "CFS", "tax_expense", 10_000_000),
        _owner("000800", 2025, 1, "False", "CFS", "net_income", -9_000_000),
        _owner("000800", 2025, 1, "False", "CFS", "net_income", -10_000_040),
        _owner("000800", 2025, 1, "False", "CFS", "interest_expense", 7),
    ])
    assert [r["status"] for r in res] == ["match", "sign_only", "match", "match", "match", "mismatch", "match"]


def test_legacy_prefix_and_loss_label_are_accepted_for_same_concept(tmp_path):
    rows = [
        _row("IS", "ifrs_BasicEarningsLossPerShare", "기본주당이익(손실)", thstrm_amount=2.5),
        _row("BS", "ifrs_CashAndCashEquivalents", "현금및현금성자산", thstrm_amount=77),
    ]
    _write(tmp_path / "raw", "001001", 2025, 1, "OFS", rows, reprt="11013")
    res = _check(tmp_path, [
        _owner("001001", 2025, 1, "False", "OFS", "eps", 2.5),
        _owner("001001", 2025, 1, "False", "OFS", "cash", 77),
    ])
    assert [r["status"] for r in res] == ["match", "match"]


def test_legacy_prefix_matching_does_not_cross_concepts_or_statements(tmp_path):
    rows = [
        _row("IS", "ifrs_BasicEarningsLossPerShare", "기본주당이익", thstrm_amount=2.5),
        _row("IS", "ifrs_DilutedEarningsLossPerShare", "희석주당이익", thstrm_amount=3.5),
        _row("CF", "ifrs_CashAndCashEquivalents", "현금및현금성자산", thstrm_amount=88),
        _row("IS", "ifrs_ProfitLossFromContinuingOperations", "계속영업이익", thstrm_amount=9),
    ]
    _write(tmp_path / "raw", "001002", 2025, 1, "OFS", rows, reprt="11013")
    res = _check(tmp_path, [
        _owner("001002", 2025, 1, "False", "OFS", "eps", 3.5),
        _owner("001002", 2025, 1, "False", "OFS", "cash", 88),
        _owner("001002", 2025, 1, "False", "OFS", "net_income", 9),
    ])
    assert [r["status"] for r in res] == ["mismatch", "no_line", "no_line"]


def test_eps_prefers_total_basic_line_over_continuing_only_and_rejects_only_continuing(tmp_path):
    total_and_continuing = [
        _row("IS", "ifrs-full_BasicEarningsLossPerShare", "기본주당이익", thstrm_amount=2.5),
        _row("IS", "ifrs-full_BasicEarningsLossPerShare", "계속영업기본주당이익", thstrm_amount=9.5),
    ]
    _write(tmp_path / "raw", "001003", 2025, 1, "OFS", total_and_continuing, reprt="11013")
    only_continuing = [
        _row("IS", "ifrs-full_BasicEarningsLossPerShare", "계속영업기본주당이익", thstrm_amount=9.5),
    ]
    _write(tmp_path / "raw", "001004", 2025, 1, "OFS", only_continuing, reprt="11013")

    res = _check(tmp_path, [
        _owner("001003", 2025, 1, "False", "OFS", "eps", 2.5),
        _owner("001003", 2025, 1, "False", "OFS", "eps", 9.5),
        _owner("001004", 2025, 1, "False", "OFS", "eps", 9.5),
    ])
    assert [r["status"] for r in res] == ["match", "mismatch", "no_line"]


def test_parent_net_income_label_fallback_ignores_comprehensive(tmp_path):
    rows_raw = [
        _row("IS", "ifrs-full_ProfitLoss", "당기순이익", thstrm_amount=100),
        _row("IS", "-표준계정코드 미사용-", "지배기업의 소유주", thstrm_amount=80),
        _row("IS", "-표준계정코드 미사용-", "비지배지분", thstrm_amount=20),
        _row("IS", "ifrs-full_ComprehensiveIncome", "총포괄이익", thstrm_amount=150),
        _row("IS", "-표준계정코드 미사용-", "지배기업의 소유주", thstrm_amount=120),
    ]
    _write(tmp_path / "raw", "000900", 2025, 0, "CFS", rows_raw, reprt="11011")
    _write(tmp_path / "raw", "000900", 2025, 0, "OFS", rows_raw, reprt="11011")
    res = _check(tmp_path, [_owner("000900", 2025, 0, "true", "CFS", "net_income", 80),
                            _owner("000900", 2025, 0, "true", "OFS", "net_income", 100)])
    assert [r["status"] for r in res] == ["match", "match"]


def test_cli_exit_code_output_and_checked_annotation(tmp_path):
    raw = tmp_path / "raw"
    _write(raw, "001000", 2025, 1, "OFS", [
        _row("IS", "ifrs-full_Revenue", "매출액", thstrm_amount=10)], reprt="11013")
    hdr = ["stock_code", "year", "quarter", "is_annual", "report_type", "field", "after"]
    lst = tmp_path / "owner.csv"
    with open(lst, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=hdr)
        w.writeheader()
        w.writerow(_owner("001000", 2025, 1, "False", "OFS", "revenue", 10))
    chk = tmp_path / "checked.csv"
    chk.write_text(lst.read_text())
    fmap = tmp_path / "fmap.json"
    fmap.write_text(json.dumps({"months": {}, "reit": []}))
    out = tmp_path / "res.csv"
    base = [str(lst), "--raw-root", str(raw), "--no-staging", "--fiscal-map", str(fmap), "--out", str(out)]
    assert orc.main(base + ["--checked", str(chk)]) == 0
    got = list(csv.DictReader(open(out)))
    assert got[0]["status"] == "match" and got[0]["previously_checked"] == "True"
    with open(lst, "a", newline="") as fh:
        csv.DictWriter(fh, fieldnames=hdr).writerow(_owner("001000", 2025, 1, "False", "OFS", "revenue", 12))
    assert orc.main(base) == 1
