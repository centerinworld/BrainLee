import gzip
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import data_collector  # noqa: E402
import fin_norm  # noqa: E402


def _row(sj, aid, nm, amt):
    return {"sj_div": sj, "account_id": aid, "account_nm": nm, "thstrm_amount": str(amt)}


ROWS = [
    _row("BS", "ifrs-full_Equity", "자본총계", 293980681007),
    _row("BS", "ifrs-full_EquityAttributableToOwnersOfParent", "지배기업의 소유주에게 귀속되는 자본", 293601005107),
    _row("BS", "ifrs-full_EquityAndLiabilities", "부채와자본총계", 500000000000),
    _row("CIS", "ifrs-full_Revenue", "매출액", 15332106147),
    _row("CIS", "dart_OperatingIncomeLoss", "영업이익(손실)", -6454499530),
    _row("CIS", "-표준계정코드 미사용-", "중단영업이익(손실)", 1030449260),
    _row("CIS", "ifrs-full_ProfitLoss", "당기순이익(손실)", 468493245),
    _row("CIS", "ifrs-full_ProfitLossAttributableToOwnersOfParent", "지배회사순이익(손실)", 468881815),
    _row("CIS", "ifrs-full_ProfitLossAttributableToNoncontrollingInterests", "비지배지분순이익(손실)", -388570),
    _row("BS", "dart_CashAndDuefromBanks", "현금 및 예치금", 34776877000000),
    # statement of changes in equity: one row per equity column, NCI column last
    _row("SCE", "ifrs-full_ProfitLoss", "당기순이익(손실)", 468881815),
    _row("SCE", "ifrs-full_ProfitLoss", "당기순이익(손실)", -388570),
    _row("SCE", "ifrs-full_Equity", "자본총계", 271081088309),
]


def test_canonical_values_take_statement_totals_not_sce_columns():
    v = fin_norm.canonical_values_from_rows(ROWS, "CFS")
    assert v["total_equity"] == 293601005107
    assert v["net_income"] == 468881815
    assert v["operating_profit"] == -6454499530
    assert v["revenue"] == 15332106147


def test_canonical_values_extract_bank_cash_account():
    rows = [_row("BS", "dart_CashAndDuefromBanks", "현금 및 예치금", 34776877000000)]
    assert fin_norm.canonical_values_from_rows(rows, "CFS")["cash"] == 34776877000000.0


def test_data_collector_saves_canonical_totals(monkeypatch):
    sent = {}

    class Resp:
        def raise_for_status(self):
            pass

    monkeypatch.setattr(data_collector.httpx, "post", lambda url, json=None, timeout=None: (sent.update(json), Resp())[1])
    monkeypatch.setattr(data_collector.fin_truth, "source_currency", lambda *a: "KRW")
    collector = object.__new__(data_collector.DataCollector)
    collector.base_url = "http://test"
    data_collector.DataCollector._save_financial_data(collector, "067630", 2026, 1, False, pd.DataFrame(ROWS), report_type="CFS")
    assert sent["total_equity"] == 293601005107
    assert sent["net_income"] == 468881815
    assert sent["operating_profit"] == -6454499530
    assert sent["cash"] == 34776877000000


def test_raw_response_nan_saved_as_null(tmp_path, monkeypatch):
    import gzip
    import json
    monkeypatch.setattr(fin_norm, "RAW_DART", tmp_path)
    monkeypatch.setattr(fin_norm, "dart_key_for_fiscal", lambda code, y, q: (y, q))  # no DB in unit tests
    rows = [{"sj_div": "CF", "account_id": "x", "thstrm_amount": "1", "frmtrm_q_amount": float("nan")}]
    assert data_collector.DataCollector._save_dart_raw_response("000001", 2026, 3, "CFS", rows)
    saved = json.loads(gzip.decompress(next(tmp_path.rglob("*.json.gz")).read_bytes()))
    assert saved[0]["frmtrm_q_amount"] is None


def test_cfs_parent_equity_ignores_mislabeled_bs_component_and_sce():
    rows = [
        _row("BS", "ifrs-full_Equity", "자본총계", 6433049828000),
        _row("BS", "ifrs-full_EquityAttributableToOwnersOfParent", "납입자본", 117012205000),
        _row("BS", "ifrs-full_NoncontrollingInterests", "비지배지분", 1796603157000),
        _row("SCE", "ifrs-full_EquityAttributableToOwnersOfParent", "소유주지분", 117012205000),
    ]
    assert fin_norm.canonical_values_from_rows(rows, "CFS")["total_equity"] == 4636446671000


def test_cfs_parent_equity_named_subtotal_is_unchanged():
    rows = [
        _row("BS", "ifrs-full_Equity", "자본총계", 378673250961),
        _row("BS", "ifrs-full_EquityAttributableToOwnersOfParent", "소유주지분", 364400426783),
        _row("BS", "ifrs-full_NoncontrollingInterests", "비지배지분", 14272824178),
    ]
    assert fin_norm.canonical_values_from_rows(rows, "CFS")["total_equity"] == 364400426783


def test_real_069960_2023q2_parent_equity_comes_from_bs_identity():
    path = fin_norm.RAW_DART / "069960" / "2023_2_CFS.json.gz"
    if not path.exists():
        pytest.skip("DART raw fixture unavailable")
    rows = json.loads(gzip.decompress(path.read_bytes()))
    values = fin_norm.canonical_values_from_rows(rows, "CFS")
    raw_line = next(row for row in rows
                    if row.get("sj_div") == "BS"
                    and row.get("account_id") == "ifrs-full_EquityAttributableToOwnersOfParent")
    assert raw_line["account_nm"] == "납입자본"
    assert raw_line["thstrm_amount"] == "117012205000"
    assert values["total_equity"] == 4636446671000


def test_real_000020_2022_annual_parent_equity_unchanged():
    path = fin_norm.RAW_DART / "000020" / "2022_0_CFS.json.gz"
    if not path.exists():
        pytest.skip("DART raw fixture unavailable")
    rows = json.loads(gzip.decompress(path.read_bytes()))
    assert fin_norm.canonical_values_from_rows(rows, "CFS")["total_equity"] == 364400426783
