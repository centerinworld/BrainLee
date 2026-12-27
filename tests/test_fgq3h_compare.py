import gzip
import json
import sqlite3
import collectors.fnguide_financial_collector as fnguide

from scripts.research.fgq3h_compare import (_dart_value, _preferred_cash_flow_row,
                                             _preferred_financial_row,
                                             _quarter_value, _snapshot_quarter,
                                             fnguide_basis,
                                             selected_codes)

def test_fnguide_cash_flow_basis_is_explicitly_standalone_from_cumulative():
    assert fnguide_basis("operating_cf_q") == "standalone_quarter_from_cumulative"
    assert fnguide_basis("capex_q") == "standalone_quarter_from_cumulative"
    assert fnguide_basis("revenue") == "quarter_snapshot"

def test_selected_codes_accepts_explicit_narrow_scope():
    assert selected_codes(["000040", "000040", "18500"]) == ["000040", "018500"]

def test_quarter_reader_keeps_balance_sheet_table():
    payload = {"data": {"quarterly": {"2026": {"3": {"total_assets": 123.0, "total_equity": 45.0, "operating_cf": 90.0}}}}}
    assert _snapshot_quarter(payload)["total_assets"] == 123.0

def test_quarter_reader_accepts_retained_snapshot_wrapper():
    payload = {"snapshot": {"q3": {"total_assets": 123.0, "total_equity": 45.0}}}
    assert _snapshot_quarter(payload)["total_equity"] == 45.0

def test_quarter_reader_derives_standalone_cf_from_cumulative():
    payload = {"data": {"quarterly": {"2026": {"2": {"operating_cf": 70.0, "capex": -20.0}, "3": {"operating_cf": 100.0, "capex": -35.0}}}}}
    assert _quarter_value(payload, "operating_cf_q") == 30.0
    assert _quarter_value(payload, "capex_q") == -15.0

def test_db_row_selection_prefers_cfs_over_ofs_for_000210_shape():
    con = sqlite3.connect(":memory:"); con.row_factory = sqlite3.Row
    con.executescript("""CREATE TABLE stock_collection_config (stock_code TEXT, config_key TEXT, config_value TEXT);
        CREATE TABLE financial_data (id INTEGER, stock_code TEXT, year INTEGER, quarter INTEGER, is_annual BOOLEAN, report_type TEXT, revenue REAL);
        INSERT INTO financial_data VALUES (1, '000210', 2026, 3, 0, 'OFS', 3437052751);
        INSERT INTO financial_data VALUES (2, '000210', 2026, 3, 0, 'CFS', 1470001165520);""")
    row = _preferred_financial_row(con, "000210")
    assert row["report_type"] == "CFS" and row["revenue"] == 1470001165520

def test_cash_flow_selection_prefers_nonannual_cfs_for_000020_shape():
    con = sqlite3.connect(":memory:"); con.row_factory = sqlite3.Row
    con.executescript("""CREATE TABLE cash_flow_data (
        id INTEGER, stock_code TEXT, year INTEGER, quarter INTEGER,
        is_annual BOOLEAN, report_type TEXT, operating_cf_q REAL);
        INSERT INTO cash_flow_data VALUES (1, '000020', 2026, 3, 0, 'OFS', 4737815409);
        INSERT INTO cash_flow_data VALUES (2, '000020', 2026, 3, 0, 'CFS', 39995457768);
        INSERT INTO cash_flow_data VALUES (3, '000020', 2026, 3, 1, 'CFS', 99999999999);
        INSERT INTO cash_flow_data VALUES (4, '000020', 2026, 2, 0, 'CFS', 19039756839);""")
    q3 = _preferred_cash_flow_row(con, "000020", 3)
    assert q3["report_type"] == "CFS" and q3["is_annual"] == 0
    assert q3["operating_cf_q"] == 39995457768

def test_dart_operating_cf_q_uses_cfs_account_id_and_ytd_delta(tmp_path, monkeypatch):
    rows = [{"sj_div": "CF", "account_id": "ifrs-full_CashFlowsFromUsedInOperatingActivities", "account_nm": "영업활동현금흐름", "thstrm_add_amount": "900"}]
    raw3, raw2 = tmp_path / "2026_3_CFS.json.gz", tmp_path / "2026_2_CFS.json.gz"
    with gzip.open(raw3, "wt", encoding="utf-8") as fh: json.dump(rows, fh, ensure_ascii=False)
    with gzip.open(raw2, "wt", encoding="utf-8") as fh: json.dump([{**rows[0], "thstrm_add_amount": "600"}], fh, ensure_ascii=False)
    monkeypatch.setattr("scripts.research.fgq3h_compare._dart_raw_paths", lambda code: [str(raw3)])
    monkeypatch.setattr("scripts.research.fgq3h_compare._dart_raw_paths_for_quarter", lambda code, quarter: [str(raw2)])
    assert _dart_value("000001", "operating_cf_q") == 300

def test_fnguide_quarter_fetch_reads_balance_sheet_and_cumulative_capex(monkeypatch):
    headers = [{"YYMM": "2026/06", "CD": "C2"}, {"YYMM": "2026/09", "CD": "C3"}]
    rows = {"getFinIncome": [{"NAME": "매출액", "C3": "100"}],
            "getFinBalance": [{"NAME": "자산총계", "C3": "123"}, {"NAME": "자본총계(지배)", "C3": "45"}],
            "getFinCashFlow": [{"NAME": "영업활동현금흐름", "C2": "70", "C3": "100"}, {"NAME": "유형자산의취득", "C2": "-20", "C3": "-35"}]}
    monkeypatch.setattr(fnguide, "_fnguide_json", lambda endpoint, code, freq, consol: (headers, rows[endpoint]))
    result = fnguide.fetch_fnguide_all("000001", "CFS")
    assert result["quarterly"][2026][3]["total_assets"] == 123e8
    assert result["quarterly"][2026][3]["total_equity"] == 45e8
    assert result["quarterly"][2026][3]["capex"] == -35e8
