"""Non-December filers: fin_norm must convert the fiscal key to the DART raw key exactly once.

Raw files under data_raw/dart_fnltt are named by DART bsns_year (calendar year in which the period ends).
fin_norm.raw()/ytd3() take the fiscal key (DB convention, docs/FINANCIAL_STATEMENTS.md section 2-7).
Regression for fde68ef: _extract -> dart_raw_path converted the already-converted DART key a second time,
so June/March year-end readers returned the filing one year earlier (001080, 020180).
"""
import gzip
import json

import pytest

import fin_norm

JUNE = "900006"   # June year-end fixture (shape of 001080)
MARCH = "900003"  # March year-end fixture (shape of 020180)


def _rows(period_nm, rev=None, rev_ytd=None, assets=None):
    out = []
    if rev is not None:
        out.append({"sj_div": "IS", "account_id": "ifrs-full_Revenue", "account_nm": "수익(매출액)",
                    "thstrm_nm": period_nm, "thstrm_amount": str(rev),
                    "thstrm_add_amount": str(rev_ytd if rev_ytd is not None else rev)})
    if assets is not None:
        out.append({"sj_div": "BS", "account_id": "ifrs-full_Assets", "account_nm": "자산총계",
                    "thstrm_nm": period_nm, "thstrm_amount": str(assets)})
    return out


def _write(root, code, name, rows):
    d = root / code
    d.mkdir(parents=True, exist_ok=True)
    with gzip.open(d / name, "wt", encoding="utf-8") as fh:
        json.dump(rows, fh)


@pytest.fixture
def raw_root(monkeypatch, tmp_path):
    root = tmp_path / "dart_fnltt"
    # June year-end: DART key (bsns_year = calendar year the period ends).
    _write(root, JUNE, "2022_1_OFS.json.gz", _rows("제 71 기 1분기말", 55_438_539_576, assets=1_000))   # 2022-07~09 = fiscal 2023 Q1
    _write(root, JUNE, "2023_1_OFS.json.gz", _rows("제 72 기 1분기말", 37_786_241_742, assets=2_000))   # 2023-07~09 = fiscal 2024 Q1
    _write(root, JUNE, "2024_1_OFS.json.gz", _rows("제 73 기 1분기말", 37_467_666_880, assets=3_000))   # 2024-07~09 = fiscal 2025 Q1
    _write(root, JUNE, "2022_2_OFS.json.gz", _rows("제 71 기 반기말", 56_552_889_020))                  # 2022-10~12 = fiscal 2023 Q2
    _write(root, JUNE, "2023_2_OFS.json.gz", _rows("제 72 기 반기말", 40_772_610_330))                  # 2023-10~12 = fiscal 2024 Q2
    _write(root, JUNE, "2024_3_OFS.json.gz", _rows("제 72 기 3분기말", 40_986_124_526, 119_544_976_598))  # 2024-01~03 = fiscal 2024 Q3
    _write(root, JUNE, "2024_0_OFS.json.gz", _rows("제 72 기", 179_904_428_905, assets=204_811_085_193))
    # March year-end: every Q1~Q3 report ends in the prior calendar year.
    _write(root, MARCH, "2021_3_OFS.json.gz", _rows("제 35 기 3분기말", 300, 900))   # 2021-10~12 = fiscal 2022 Q3
    _write(root, MARCH, "2022_3_OFS.json.gz", _rows("제 36 기 3분기말", 400, 1_200))  # 2022-10~12 = fiscal 2023 Q3
    _write(root, MARCH, "2023_3_OFS.json.gz", _rows("제 37 기 3분기말", 500, 1_500))  # 2023-10~12 = fiscal 2024 Q3
    _write(root, MARCH, "2022_1_OFS.json.gz", _rows("제 36 기 1분기말", 410))        # 2022-04~06 = fiscal 2023 Q1
    _write(root, MARCH, "2023_0_OFS.json.gz", _rows("제 36 기", 1_600, assets=9_000))
    monkeypatch.setattr(fin_norm, "RAW_DART", root)
    months = {JUNE: 6, MARCH: 3}
    monkeypatch.setattr(fin_norm.fiscal_period, "fiscal_month", lambda code, conn=None: months.get(code, 12))
    monkeypatch.setattr(fin_norm.fiscal_period, "is_reit", lambda code, conn=None: False)
    monkeypatch.setenv("FIN_RAW_GUARD", "0")
    fin_norm._extract.cache_clear()
    fin_norm._loss_amounts.cache_clear()
    yield root
    fin_norm._extract.cache_clear()
    fin_norm._loss_amounts.cache_clear()


def test_june_year_end_raw_reads_single_shift(raw_root):
    # fiscal 2024 Q1 (2023-07~09) is DART 2023_1 = 제72기 1분기, not 2022_1 (제71기, double shift)
    assert fin_norm.dart_key_for_fiscal(JUNE, 2024, 1) == (2023, 1)
    assert fin_norm.raw(JUNE, 2024, 1, "OFS", "revenue") == 37_786_241_742
    assert fin_norm.raw(JUNE, 2024, 1, "OFS", "total_assets") == 2_000
    assert fin_norm.raw(JUNE, 2024, 2, "OFS", "revenue") == 40_772_610_330
    assert fin_norm.raw(JUNE, 2025, 1, "OFS", "revenue") == 37_467_666_880
    # Q3 of a June year-end ends in March of the fiscal year: no shift at all.
    assert fin_norm.ytd3(JUNE, 2024, "OFS", "revenue") == 119_544_976_598
    assert fin_norm.raw(JUNE, 2024, 0, "OFS", "revenue") == 179_904_428_905


def test_march_year_end_ytd3_reads_single_shift(raw_root):
    # fiscal 2023 Q3 (2022-10~12) is DART 2022_3 = 제36기, the same period as the 2023 annual report
    assert fin_norm.dart_key_for_fiscal(MARCH, 2023, 3) == (2022, 3)
    assert fin_norm.ytd3(MARCH, 2023, "OFS", "revenue") == 1_200
    assert fin_norm.ytd3(MARCH, 2024, "OFS", "revenue") == 1_500
    assert fin_norm.raw(MARCH, 2023, 1, "OFS", "revenue") == 410
    assert fin_norm.q4_flow(fin_norm.raw(MARCH, 2023, 0, "OFS", "revenue"),
                            fin_norm.ytd3(MARCH, 2023, "OFS", "revenue")) == 400


def test_path_helpers_convert_once(raw_root):
    # dart_raw_path takes the fiscal key; _extract takes the DART key — neither converts twice.
    assert fin_norm.dart_raw_path(JUNE, 2024, 1, "OFS") == raw_root / JUNE / "2023_1_OFS.json.gz"
    assert fin_norm.dart_raw_path(MARCH, 2023, 3, "OFS") == raw_root / MARCH / "2022_3_OFS.json.gz"
    assert fin_norm._extract(JUNE, 2023, 1, "OFS", "thstrm_amount")["revenue"] == 37_786_241_742
    assert fin_norm._extract(MARCH, 2022, 3, "OFS", "thstrm_add_amount")["revenue"] == 1_200
    # legacy annual naming fallback is kept for q4
    assert fin_norm.dart_raw_path(JUNE, 2024, 4, "OFS") == raw_root / JUNE / "2024_0_OFS.json.gz"
