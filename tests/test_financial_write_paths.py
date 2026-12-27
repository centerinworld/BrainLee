import data_write_gate

def test_data_write_gate_blocks_fx_dart(monkeypatch):
    class C:
        def execute(self, sql, params=()):
            class R(list):
                def fetchall(self): return self
            return R([("008700",)]) if "stock_collection_config" in sql else R()
    p={"stock_code":"008700","data_source":"dart_recollect","revenue":1}
    assert data_write_gate.gate_financial_row(C(),p)[2] == "FX_DART_RAW_BLOCKED"
    assert data_write_gate.gate_cashflow_row(C(),{"stock_code":"008700","data_source":"dart_recollect","operating_cf":1})[2] == "FX_DART_RAW_BLOCKED"

def test_data_write_gate_keeps_krw_and_non_dart(monkeypatch):
    class C:
        def execute(self, sql, params=()):
            class R(list):
                def fetchall(self): return self
            return R([("008700",)]) if "stock_collection_config" in sql else R()
    assert data_write_gate.gate_financial_row(C(),{"stock_code":"005930","data_source":"dart_recollect","revenue":1})[0]

def test_cache_failure_fallback_and_fx_correction(monkeypatch):
    class C:
        def execute(self, sql, params=()):
            if "stock_collection_config" in sql: raise RuntimeError("db down")
            return []
    data_write_gate._FX_CODES = None
    assert data_write_gate.gate_financial_row(C(),{"stock_code":"008700","data_source":"dart_recollect","revenue":1})[2] == "FX_DART_RAW_BLOCKED"
    assert data_write_gate._FX_CODES is None

def test_fx_financial_tag_allowed_and_raw_blocked(monkeypatch):
    class R(list):
        def fetchall(self): return self
    class C:
        def execute(self, sql, params=()): return R([("900340",)]) if "stock_collection_config" in sql else R()
    assert data_write_gate.gate_financial_row(C(),{"stock_code":"900340","data_source":"dart_q2_verified+fx_h3_fix_20261026","revenue":1})[0]
    assert data_write_gate.gate_financial_row(C(),{"stock_code":"900340","data_source":"dart_q2_verified","revenue":1})[2] == "FX_DART_RAW_BLOCKED"

def test_fnguide_write_is_blocked_when_dart_raw_exists(monkeypatch):
    class R(list):
        def fetchall(self): return self
    class C:
        def execute(self, sql, params=()): return R()
    monkeypatch.setattr(data_write_gate.fin_truth.fin_norm, "raw", lambda *args: 65700000000)
    ok, _, reason = data_write_gate.gate_financial_row(C(), {
        "stock_code":"042700", "year":2025, "quarter":3, "is_annual":0,
        "report_type":"CFS", "data_source":"fnguide", "net_income":65700000000,
    }, enforce_fnguide=True)
    assert not ok and reason == "FNGUIDE_DART_RAW_PRESENT"

def test_fnguide_eok_unit_is_allowed_without_dart_raw(monkeypatch):
    class R(list):
        def fetchall(self): return self
    class C:
        def execute(self, sql, params=()): return R()
    monkeypatch.setattr(data_write_gate.fin_truth.fin_norm, "raw", lambda *args: None)
    ok, _, reason = data_write_gate.gate_financial_row(C(), {
        "stock_code":"999999", "year":2025, "quarter":3, "is_annual":0, "report_type":"CFS",
        "data_source":"fnguide", "source_unit":"억원", "revenue":123, "operating_profit":1,
    }, enforce_fnguide=True)
    assert ok and reason == "OK"

def test_fnguide_normalized_value_passes_when_no_dart_raw(monkeypatch):
    class R(list):
        def fetchall(self): return self
    class C:
        def execute(self, sql, params=()): return R()
    monkeypatch.setattr(data_write_gate.fin_truth.fin_norm, "raw", lambda *args: None)
    ok, _, reason = data_write_gate.gate_financial_row(C(), {
        "stock_code":"999999", "year":2025, "quarter":3, "is_annual":0,
        "report_type":"CFS", "data_source":"fnguide", "source_unit":"백만원",
        "revenue":123456789, "operating_profit":1000000,
    }, enforce_fnguide=True)
    assert ok and reason != "FNGUIDE_EOK_UNIT_BLOCKED"


def test_fnguide_cashflow_unit_error_is_blocked(monkeypatch):
    class R(list):
        def fetchall(self): return self
    class C:
        def execute(self, sql, params=()): return R()
    ok, _, reason = data_write_gate.gate_cashflow_row(C(), {
        "stock_code": "999999", "year": 2025, "quarter": 3,
        "is_annual": 0, "report_type": "CFS", "data_source": "fnguide",
        "source_unit": "억원", "operating_cf": 1,
    }, enforce_fnguide=True)
    assert not ok and reason == "FNGUIDE_CF_UNIT_ERROR"


def test_fnguide_cashflow_protected_cell_is_not_overwritten():
    class R(list):
        def fetchall(self): return self
    class C:
        def execute(self, sql, params=()): return R()
    ok, _, reason = data_write_gate.gate_cashflow_row(C(), {
        "stock_code": "999999", "year": 2025, "quarter": 3,
        "is_annual": 0, "report_type": "CFS", "data_source": "fnguide",
        "existing_data_source": "fnguide_direct_20261107",
        "operating_cf": 100000000,
    }, enforce_fnguide=True)
    assert not ok and reason == "PROTECTED_FROM_OVERRIDE"


def test_collector_gate_rejection_leaves_cashflow_ledger_unchanged(monkeypatch):
    import collectors.fnguide_financial_collector as collector

    class R(list):
        def fetchall(self): return self
        def fetchone(self): return None
    class C:
        def __init__(self): self.sql = []
        def execute(self, sql, params=()):
            self.sql.append(sql)
            return R()

    monkeypatch.setenv("FNGUIDE_WRITE_GATE", "1")
    conn = C()
    result = collector.upsert_cashflow(
        conn, "999999", 2025, 3, 0, "CFS",
        {"operating_cf": 1}, False,
    )
    assert result == "skipped"
    assert not any("INSERT INTO cash_flow_data" in sql or "UPDATE cash_flow_data" in sql for sql in conn.sql)

def test_dart_batch_cashflow_gate_rejection_leaves_ledger_unchanged(monkeypatch):
    import collect_dart_cashflow_batch as batch
    class R(list):
        def fetchone(self): return None
    class C:
        def __init__(self): self.sql=[]
        def execute(self, sql, params=()): self.sql.append(sql); return R()
    monkeypatch.setattr(batch, "gate_cashflow_row", lambda *a, **k: (False, {}, "BLOCKED"))
    conn = C()
    assert batch._upsert_cashflow_row(conn, "999999", 2025, 3, 0, {"operating_cf": 1}, "dart") == 0
    assert not any("cash_flow_data" in sql and ("INSERT" in sql or "UPDATE" in sql) for sql in conn.sql)

def test_q4_writer_gate_rejection_does_not_insert_or_update(monkeypatch):
    import q4_d6_writer as writer
    monkeypatch.setattr(writer, "gate_cashflow_row", lambda *a, **k: (False, {}, "BLOCKED"))
    monkeypatch.setattr(writer, "expected_financial_fnguide_basis", lambda *a, **k: 100000)
    monkeypatch.setattr(writer, "_raw_cf", lambda *a, **k: 100000)
    monkeypatch.setattr(writer, "_raw_financial", lambda *a, **k: 100000)
    class C:
        def execute(self, *a, **k): raise AssertionError("ledger write must not be reached")
    assert writer.build_q4(C(), "999999", 2025, "CFS")["reason"] == "BLOCKED"


def test_dart_batch_refill_cash_end_uses_protected_update(monkeypatch):
    """--refill-cash 경로는 보호표식 행의 cash_end를 직접 UPDATE하지 않고 safe_update를 거쳐야 한다."""
    import collect_dart_cashflow_batch as batch
    calls = []
    monkeypatch.setattr(batch, "safe_update", lambda conn, table, rid, updates: calls.append((table, rid, updates)) or {"updated": False, "protected": True})
    class R:
        def fetchone(self): return (77,)
    class C:
        def __init__(self): self.sql = []
        def execute(self, sql, params=()):
            self.sql.append(sql); return R()
    conn = C()
    assert batch._safe_refill_cash_end(conn, "999999", 2025, 3, 0, 123456789) == 0
    assert calls == [("cash_flow_data", 77, {"cash_end": 123456789})]
    assert not any("UPDATE cash_flow_data" in sql for sql in conn.sql)


def test_unused_fnguide_fill_cashflow_fails_closed_without_writing(monkeypatch):
    """호출처 없는 fnguide_fill_cashflow는 게이트·보호 없이 cash_flow_data를 쓰므로 실행 시 거부하고 DB를 열지 않는다."""
    import pytest
    import check_financial_integrity as cfi
    monkeypatch.setattr(cfi, "get_conn", lambda *a, **k: (_ for _ in ()).throw(AssertionError("DB must not be opened")))
    with pytest.raises(RuntimeError, match="게이트"):
        cfi.fnguide_fill_cashflow(["005930"])


def test_legacy_dart_recollect_cf_annual_gate_rejection_does_not_insert(monkeypatch):
    """00:30 정기 재수집(legacy_dart_recollect)의 연간 현금흐름 INSERT/UPDATE도 게이트 거부 시 쓰지 않는다."""
    import importlib, sys
    sys.path.insert(0, "scripts/ops")
    legacy = importlib.import_module("legacy_dart_recollect")
    monkeypatch.setattr(legacy, "DRY_RUN", False, raising=False)
    monkeypatch.setattr(legacy, "WRITE_APPROVAL_REF", "test-approval", raising=False)
    monkeypatch.setattr(legacy, "gate_cashflow_row", lambda *a, **k: (False, {}, "BLOCKED"))
    class R:
        def fetchone(self): return None
    class C:
        def __init__(self): self.sql = []
        def execute(self, sql, params=()):
            self.sql.append(sql); return R()
    conn = C()
    cf = {"ocf": 1_000_000_000, "icf": -1, "fcf": 1, "capex": 1, "cash_end": 1, "depreciation": 1}
    assert legacy.update_cf_annual(conn, "999999", 2025, cf) is False
    assert not any("INSERT INTO cash_flow_data" in sql or "UPDATE cash_flow_data" in sql for sql in conn.sql)


def test_fnguide_upsert_financial_inserts_new_row_with_matching_placeholders():
    """86d2101 이후 INSERT가 컬럼 14개/값 13개로 어긋나 신규 행 삽입이 항상 실패하던 회귀를 막는다."""
    import sqlite3
    from collectors import fnguide_financial_collector as fc
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE financial_data (id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT, is_annual INT,
        report_type TEXT, revenue REAL, operating_profit REAL, net_income REAL, eps REAL, bps REAL, total_assets REAL,
        total_equity REAL, data_source TEXT, created_at TEXT)""")
    res = fc.upsert_financial(conn, "999999", 2025, 0, 1, "CFS",
                              {"revenue": 1.0e11, "operating_profit": 1.0e10, "net_income": 5.0e9}, False)
    assert res == "inserted"
    row = conn.execute("SELECT stock_code, year, revenue, data_source FROM financial_data").fetchone()
    assert (row["stock_code"], row["year"], row["revenue"]) == ("999999", 2025, 1.0e11)


def _financial_conn_with_row(data_source, revenue=None, quarter=4):
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE financial_data (id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT, is_annual INT,
        report_type TEXT, revenue REAL, operating_profit REAL, net_income REAL, eps REAL, bps REAL, total_assets REAL,
        total_equity REAL, data_source TEXT, created_at TEXT)""")
    conn.execute("""INSERT INTO financial_data
        (stock_code, year, quarter, is_annual, report_type, revenue, data_source)
        VALUES ('999999', 2025, ?, 1, 'CFS', ?, ?)""", (quarter, revenue, data_source))
    return conn


def _patch_financial_safe_update(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    def fake_safe_update(conn, table, row_id, updates):
        assignments = ", ".join(f"{field}=?" for field in updates)
        conn.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*updates.values(), row_id))
        return {"updated": bool(updates), "protected_fields": []}
    monkeypatch.setattr(fc, "safe_collector_update", fake_safe_update)


def test_fnguide_annual_fill_preserves_dart_provenance(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.setenv("FNGUIDE_WRITE_GATE", "0")
    _patch_financial_safe_update(monkeypatch)
    conn = _financial_conn_with_row("dart", None)
    assert fc.upsert_financial(conn, "999999", 2025, 0, 1, "CFS", {"revenue": 10.0}, False) == "fill_only"
    row = conn.execute("SELECT quarter, revenue, data_source FROM financial_data").fetchone()
    assert (row["quarter"], row["revenue"], row["data_source"]) == (4, 10.0, "dart+fnguide_fill")


def test_fnguide_annual_unchanged_dart_row_preserves_provenance(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.setenv("FNGUIDE_WRITE_GATE", "0")
    _patch_financial_safe_update(monkeypatch)
    conn = _financial_conn_with_row("dart", 10.0)
    assert fc.upsert_financial(conn, "999999", 2025, 0, 1, "CFS", {"revenue": 10.0}, False) == "skipped"
    row = conn.execute("SELECT quarter, revenue, data_source FROM financial_data").fetchone()
    assert (row["quarter"], row["revenue"], row["data_source"]) == (4, 10.0, "dart")


def test_fnguide_annual_fill_does_not_duplicate_provenance_suffix(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.delenv("FNGUIDE_WRITE_GATE", raising=False)
    _patch_financial_safe_update(monkeypatch)
    conn = _financial_conn_with_row("dart+fnguide_fill", None)
    assert fc.upsert_financial(conn, "999999", 2025, 0, 1, "CFS", {"revenue": 10.0}, False) == "fill_only"
    assert conn.execute("SELECT data_source FROM financial_data").fetchone()[0] == "dart+fnguide_fill"


def test_fnguide_annual_existing_fnguide_row_keeps_current_behavior(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.delenv("FNGUIDE_WRITE_GATE", raising=False)
    _patch_financial_safe_update(monkeypatch)
    conn = _financial_conn_with_row("fnguide", 1.0)
    assert fc.upsert_financial(conn, "999999", 2025, 0, 1, "CFS", {"revenue": 1.0e10}, True) == "overridden"
    assert conn.execute("SELECT quarter, revenue, data_source FROM financial_data").fetchone()[:3] == (4, 1.0e10, "fnguide")


def test_fnguide_annual_q0_only_row_is_filled_without_duplicate(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.delenv("FNGUIDE_WRITE_GATE", raising=False)
    _patch_financial_safe_update(monkeypatch)
    conn = _financial_conn_with_row("dart", None, quarter=0)
    assert fc.upsert_financial(conn, "999999", 2025, 0, 1, "CFS", {"revenue": 10.0}, False) == "fill_only"
    row = conn.execute("SELECT quarter, revenue FROM financial_data").fetchone()
    assert (row["quarter"], row["revenue"]) == (0, 10.0)


def test_fnguide_annual_prefers_q4_when_q0_and_q4_exist(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.delenv("FNGUIDE_WRITE_GATE", raising=False)
    _patch_financial_safe_update(monkeypatch)
    conn = _financial_conn_with_row("dart", None, quarter=0)
    conn.execute("INSERT INTO financial_data (stock_code,year,quarter,is_annual,report_type,revenue,data_source) VALUES ('999999',2025,4,1,NULL,NULL,'dart')")
    # report_type must match the writer key; make the q4 row a CFS row.
    conn.execute("UPDATE financial_data SET report_type='CFS' WHERE quarter=4")
    assert fc.upsert_financial(conn, "999999", 2025, 0, 1, "CFS", {"revenue": 10.0}, False) == "fill_only"
    assert conn.execute("SELECT revenue FROM financial_data WHERE quarter=4").fetchone()[0] == 10.0
    assert conn.execute("SELECT revenue FROM financial_data WHERE quarter=0").fetchone()[0] is None


def test_fnguide_annual_neither_row_inserts_q4(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.delenv("FNGUIDE_WRITE_GATE", raising=False)
    conn = _financial_conn_with_row("dart", None)  # remove fixture row
    conn.execute("DELETE FROM financial_data")
    assert fc.upsert_financial(conn, "999999", 2025, 0, 1, "CFS", {"revenue": 10.0}, False) == "inserted"
    assert conn.execute("SELECT quarter FROM financial_data").fetchone()[0] == 4


def test_fnguide_quarterly_updates_exact_quarter_without_touching_q4(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.setenv("FNGUIDE_WRITE_GATE", "0")
    _patch_financial_safe_update(monkeypatch)
    conn = _financial_conn_with_row("dart", 40.0, quarter=4)
    conn.execute("UPDATE financial_data SET stock_code='005930'")
    conn.execute("UPDATE financial_data SET is_annual=0, report_type='CFS' WHERE quarter=4")
    conn.execute("INSERT INTO financial_data (stock_code,year,quarter,is_annual,report_type,revenue,data_source) VALUES ('005930',2025,1,0,'CFS',NULL,'dart')")
    assert fc.upsert_financial(conn, "005930", 2025, 1, 0, "CFS", {"revenue": 1000.0}, True) == "overridden"
    rows = conn.execute("SELECT quarter, revenue FROM financial_data ORDER BY quarter").fetchall()
    assert [(row[0], row[1]) for row in rows] == [(1, 1000.0), (4, 40.0)]


def test_fnguide_quarterly_missing_row_inserts_own_quarter(monkeypatch):
    from collectors import fnguide_financial_collector as fc
    monkeypatch.setenv("FNGUIDE_WRITE_GATE", "0")
    conn = _financial_conn_with_row("dart", 40.0, quarter=4)
    conn.execute("UPDATE financial_data SET stock_code='005930'")
    conn.execute("UPDATE financial_data SET is_annual=0, report_type='CFS' WHERE quarter=4")
    assert fc.upsert_financial(conn, "005930", 2025, 2, 0, "CFS", {"revenue": 20.0}, False) == "inserted"
    rows = conn.execute("SELECT quarter, revenue FROM financial_data ORDER BY quarter").fetchall()
    assert [(row[0], row[1]) for row in rows] == [(2, 20.0), (4, 40.0)]


def test_annual_readers_support_q4_then_q0_fallback():
    from pathlib import Path
    integrity = Path("check_financial_integrity.py").read_text()
    verifier = Path("scripts/ai_verify_financials.py").read_text()
    for source in (integrity, verifier):
        assert "quarter IN (4,0)" in source
        assert "CASE WHEN" in source and "quarter=4 THEN 0 ELSE 1" in source
    assert "WHERE id = (" in verifier
    assert "ORDER BY CASE WHEN quarter=4 THEN 0 ELSE 1 END" in verifier
