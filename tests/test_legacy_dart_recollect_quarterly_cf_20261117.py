import importlib
import sqlite3


legacy = importlib.import_module("scripts.ops.legacy_dart_recollect")


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE cash_flow_data (
        id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
        is_annual INT, report_type TEXT, operating_cf REAL, investing_cf REAL,
        financing_cf REAL, capex REAL, cash_end REAL, depreciation REAL,
        operating_cf_q REAL, investing_cf_q REAL, financing_cf_q REAL,
        capex_q REAL, depreciation_q REAL, value_type TEXT, data_source TEXT
    )""")
    return conn


def test_normalize_all_quarters_and_refuses_missing_prior_or_annual_fallback():
    src = {
        1: {"ocf": 10, "icf": -2, "fcf": 1, "capex": 3},
        2: {"ocf": 25, "icf": -5, "fcf": 4, "capex": 8},
        3: {"ocf": 42, "icf": -7, "fcf": 6, "capex": 11},
        4: {"ocf": 9, "icf": -1, "fcf": 2, "capex": 4},
    }
    result = legacy.normalize_quarterly_cashflows(src)
    assert [result[q]["operating_cf_q"] for q in (1, 2, 3, 4)] == [10, 15, 17, 9]
    assert result[2]["capex_q"] == 5
    assert 2 not in legacy.normalize_quarterly_cashflows({1: src[1], 3: src[3]})
    assert 4 not in legacy.normalize_quarterly_cashflows({1: src[1], 2: src[2], 3: src[3]})


def test_cfs_ofs_independent_and_rerun_is_idempotent(monkeypatch):
    conn = _conn()
    monkeypatch.setattr(legacy, "DRY_RUN", False)
    monkeypatch.setattr(legacy, "WRITE_APPROVAL_REF", "test-approval")
    monkeypatch.setattr(legacy, "gate_cashflow_row", lambda _c, p, **_k: (True, dict(p), "OK"))
    def safe_update(c, _t, rid, updates):
        c.execute(
            "UPDATE cash_flow_data SET operating_cf_q=?, data_source=?, report_type=? WHERE id=?",
            (updates["operating_cf_q"], updates["data_source"], updates["report_type"], rid),
        )
        return {"updated": True}
    monkeypatch.setattr(legacy, "safe_update", safe_update)
    candidate = legacy.normalize_quarterly_cashflows({1: {"ocf": 10}})[1]
    assert legacy.update_cf_quarter(conn, "008120", 2023, 1, candidate, report_type="CFS")
    assert legacy.update_cf_quarter(conn, "008120", 2023, 1, candidate, report_type="CFS")
    assert legacy.update_cf_quarter(conn, "008120", 2023, 1, candidate, report_type="OFS")
    rows = conn.execute("SELECT report_type, COUNT(*) FROM cash_flow_data GROUP BY report_type").fetchall()
    assert sorted(rows) == [("CFS", 1), ("OFS", 1)]


def test_missing_source_and_gate_rejection_do_not_write(monkeypatch):
    conn = _conn()
    candidate = legacy.normalize_quarterly_cashflows({2: {"ocf": 20}})
    assert candidate == {}
    monkeypatch.setattr(legacy, "gate_cashflow_row", lambda *_a, **_k: (False, {}, "BLOCKED"))
    assert not legacy.update_cf_quarter(conn, "288180", 2026, 1, {"ocf": 1})
    assert conn.execute("SELECT COUNT(*) FROM cash_flow_data").fetchone()[0] == 0


def test_dry_run_calls_gate_but_performs_zero_ledger_writes(monkeypatch):
    conn = _conn()
    calls = []
    monkeypatch.setattr(legacy, "DRY_RUN", True)
    monkeypatch.setattr(legacy, "gate_cashflow_row", lambda _c, p, **_k: (calls.append(p) or (True, dict(p), "OK")))
    assert legacy.update_cf_quarter(conn, "008120", 2025, 1, {"ocf": 11})
    assert len(calls) == 1
    assert conn.execute("SELECT COUNT(*) FROM cash_flow_data").fetchone()[0] == 0


def test_process_stock_year_public_entrypoint_plans_only_matching_quarters(monkeypatch):
    conn = _conn()
    monkeypatch.setattr(legacy, "DRY_RUN", True)
    monkeypatch.setattr(legacy.time, "sleep", lambda *_a: None)
    monkeypatch.setattr(legacy, "fetch_dart", lambda *_a: [{"source": "fixture"}])
    monkeypatch.setattr(legacy, "extract_pl", lambda *_a: {"revenue": 100, "operating_profit": 1, "net_income": 1})
    monkeypatch.setattr(legacy, "extract_cf", lambda rows: {"ocf": 10 if rows else None})
    monkeypatch.setattr(legacy.fin_truth, "expected_financial_fnguide_basis", lambda *_a: None)
    monkeypatch.setattr(legacy, "update_financial_quarter", lambda *_a, **_k: False)
    monkeypatch.setattr(legacy, "update_annual_pl", lambda *_a, **_k: False)
    monkeypatch.setattr(legacy, "update_cf_annual", lambda *_a, **_k: False)
    planned = []
    monkeypatch.setattr(legacy, "update_cf_quarter", lambda _c, sc, y, q, cf, **kw: planned.append((sc, y, q, kw["report_type"], cf)) or True)

    assert legacy.process_stock_year(conn, "008120", 2025, "corp", [], with_ofs=True) == "CFS/OFS processed"
    assert {(q, fs) for _sc, _y, q, fs, _cf in planned} == {(1, "CFS"), (2, "CFS"), (3, "CFS"), (1, "OFS"), (2, "OFS"), (3, "OFS")}
    assert not any(q == 4 for _sc, _y, q, _fs, _cf in planned)
    assert conn.execute("SELECT COUNT(*) FROM cash_flow_data").fetchone()[0] == 0
    monkeypatch.setattr(legacy, "DRY_RUN", False)


def test_cf_only_never_calls_financial_writers(monkeypatch):
    conn = _conn()
    monkeypatch.setattr(legacy, "DRY_RUN", True)
    monkeypatch.setattr(legacy.time, "sleep", lambda *_a: None)
    monkeypatch.setattr(legacy, "fetch_dart", lambda *_a: [{"source": "fixture"}])
    monkeypatch.setattr(legacy, "extract_pl", lambda *_a: {"revenue": 100})
    monkeypatch.setattr(legacy, "extract_cf", lambda *_a: {})
    monkeypatch.setattr(legacy, "update_financial_quarter", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(legacy, "update_annual_pl", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    assert legacy.process_stock_year(conn, "005930", 2025, "corp", [], cf_only=True) == "RETRY_CF_NO_CANDIDATE"


def test_retry_attempt_is_suppressed_for_seven_days(monkeypatch):
    now = legacy.datetime.now()
    attempts = {"005930:2025": now.isoformat(timespec="seconds")}
    assert not legacy.retry_allowed(attempts, "005930", 2025)
    attempts["005930:2025"] = (now - legacy.timedelta(days=7, seconds=1)).isoformat()
    assert legacy.retry_allowed(attempts, "005930", 2025)


def test_legacy_target_keeps_financial_writers_enabled(monkeypatch):
    conn = _conn()
    monkeypatch.setattr(legacy, "DRY_RUN", True)
    monkeypatch.setattr(legacy.time, "sleep", lambda *_a: None)
    monkeypatch.setattr(legacy, "fetch_dart", lambda *_a: [{"source": "fixture"}])
    monkeypatch.setattr(legacy, "extract_pl", lambda *_a: {"revenue": 100})
    monkeypatch.setattr(legacy, "extract_cf", lambda *_a: {})
    calls = []
    monkeypatch.setattr(legacy, "update_financial_quarter", lambda *_a, **_k: calls.append("q") or False)
    monkeypatch.setattr(legacy, "update_annual_pl", lambda *_a, **_k: calls.append("a") or False)
    monkeypatch.setattr(legacy.fin_truth, "expected_financial_fnguide_basis", lambda *_a: None)
    assert legacy.process_stock_year(conn, "005930", 2025, "corp", [], cf_only=False) == "RETRY_CF_NO_CANDIDATE"
    assert calls
