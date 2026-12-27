from __future__ import annotations

import importlib.util
import sqlite3
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT
sys.path.insert(0, str(TARGET))
sys.path.insert(0, str(ROOT))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


collector = load("cw_collector", TARGET / "collectors/fnguide_financial_collector.py")
q4 = load("cw_q4", TARGET / "q4_d6_writer.py")


class TypedDB:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            """
            CREATE TABLE financial_data (
              id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
              is_annual BOOLEAN, report_type TEXT, revenue REAL, operating_profit REAL,
              net_income REAL, eps REAL, bps REAL, total_assets REAL, total_equity REAL,
              total_liabilities REAL, depreciation_amortization REAL, data_source TEXT,
              created_at TEXT
            );
            CREATE TABLE cash_flow_data (
              id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
              is_annual BOOLEAN, report_type TEXT, operating_cf REAL, investing_cf REAL,
              financing_cf REAL, capex REAL, cash_end REAL, depreciation REAL,
              operating_cf_q REAL, investing_cf_q REAL, financing_cf_q REAL,
              capex_q REAL, depreciation_q REAL, data_source TEXT, created_at TEXT
            );
            CREATE TABLE financial_source_snapshot (
              id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
              is_annual NUMERIC, report_type TEXT, data_source TEXT, source_url TEXT,
              fetched_at TEXT, revenue REAL, operating_profit REAL, net_income REAL,
              eps REAL, bps REAL, total_assets REAL, total_equity REAL, cash REAL,
              operating_cf REAL, investing_cf REAL, financing_cf REAL, capex REAL,
              verification_status TEXT, verification_note TEXT, raw_data_json TEXT,
              UNIQUE(stock_code, year, quarter, is_annual, report_type, data_source, fetched_at)
            );
            """
        )

    def execute(self, sql, params=()):
        normalized = " ".join(str(sql).lower().split())
        params = tuple(params)
        if "insert into financial_source_snapshot" in normalized:
            assert type(params[3]) is int, "snapshot NUMERIC is_annual must be int"
        if "insert into financial_data" in normalized or "insert into cash_flow_data" in normalized:
            assert type(params[3]) is bool, "ledger BOOLEAN is_annual must be bool"
        if "financial_data" in normalized and "and is_annual=?" in normalized and "quarter in" in normalized:
            assert type(params[2]) is bool
        if "cash_flow_data" in normalized and "and is_annual=?" in normalized:
            assert type(params[3]) is bool
        return self.db.execute(sql, params)

    def executescript(self, sql):
        return self.db.executescript(sql)


def insert_fin(conn, annual, **values):
    cols = ["stock_code", "year", "quarter", "is_annual", "report_type"] + list(values)
    vals = ["000001", 2025, 4 if annual else 2, bool(annual), "CFS"] + list(values.values())
    conn.execute(
        f"INSERT INTO financial_data ({','.join(cols)},data_source) VALUES ({','.join('?' for _ in cols)},'dart')",
        vals,
    )


def insert_cf(conn, annual, **values):
    cols = ["stock_code", "year", "quarter", "is_annual", "report_type"] + list(values)
    vals = ["000001", 2025, 0 if annual else 2, bool(annual), "CFS"] + list(values.values())
    conn.execute(
        f"INSERT INTO cash_flow_data ({','.join(cols)},data_source) VALUES ({','.join('?' for _ in cols)},'dart')",
        vals,
    )


def no_gate(monkeypatch):
    import data_write_gate

    monkeypatch.setattr(data_write_gate, "fnguide_gate_enabled", lambda: False)
    updates = []

    def update(conn, table, row_id, values):
        updates.append((table, row_id, dict(values)))
        if values:
            assignments = ", ".join(f"{key}=?" for key in values)
            conn.execute(f"UPDATE {table} SET {assignments} WHERE id=?", (*values.values(), row_id))
        return {"updated": bool(values), "protected_fields": []}

    monkeypatch.setattr(collector, "safe_collector_update", update)
    return updates


def test_type_fix_and_fill_only_protects_annual_and_quarterly(monkeypatch):
    conn = TypedDB()
    insert_fin(conn, True, revenue=100.0)
    insert_cf(conn, True, operating_cf=200.0)
    insert_fin(conn, False, revenue=300.0)
    insert_cf(conn, False, operating_cf=400.0)
    updates = no_gate(monkeypatch)

    assert collector.upsert_financial(conn, "000001", 2025, 0, 1, "CFS", {"revenue": 999.0}, True) == "skipped"
    assert collector.upsert_cashflow(conn, "000001", 2025, 0, 1, "CFS", {"operating_cf": 999.0}, True) == "skipped"
    assert collector.upsert_financial(conn, "000001", 2025, 2, 0, "CFS", {"revenue": 999.0}, True) == "skipped"
    assert collector.upsert_cashflow(conn, "000001", 2025, 2, 0, "CFS", {"operating_cf": 999.0}, True) == "skipped"
    assert all(set(values) <= {"data_source"} for _, _, values in updates)
    assert conn.execute("SELECT revenue FROM financial_data ORDER BY id").fetchall()[0][0] == 100.0
    assert conn.execute("SELECT operating_cf FROM cash_flow_data ORDER BY id").fetchall()[0][0] == 200.0


def test_zero_is_non_null_and_null_is_fillable(monkeypatch):
    conn = TypedDB()
    insert_fin(conn, False, revenue=0.0, operating_profit=None)
    insert_cf(conn, False, operating_cf=0.0, investing_cf=None)
    updates = no_gate(monkeypatch)

    assert collector.upsert_financial(conn, "000001", 2025, 2, 0, "CFS", {"revenue": 11.0, "operating_profit": 12.0}, True) == "fill_only"
    assert collector.upsert_cashflow(conn, "000001", 2025, 2, 0, "CFS", {"operating_cf": 13.0, "investing_cf": 14.0}, True) == "fill_only"
    assert tuple(conn.execute("SELECT revenue,operating_profit FROM financial_data").fetchone()) == (0.0, 12.0)
    assert tuple(conn.execute("SELECT operating_cf,investing_cf FROM cash_flow_data").fetchone()) == (0.0, 14.0)
    assert all(set(values) <= {"operating_profit", "investing_cf", "data_source"} for _, _, values in updates)


def test_existing_provenance_is_untouched_without_a_fill(monkeypatch):
    conn = TypedDB()
    insert_fin(conn, False, revenue=10.0)
    insert_cf(conn, False, operating_cf=20.0)
    conn.execute("UPDATE financial_data SET data_source='dart'")
    conn.execute("UPDATE cash_flow_data SET data_source='dart'")
    updates = no_gate(monkeypatch)

    assert collector.upsert_financial(conn, "000001", 2025, 2, 0, "CFS", {"revenue": 99.0}, True) == "skipped"
    assert collector.upsert_cashflow(conn, "000001", 2025, 2, 0, "CFS", {"operating_cf": 99.0}, True) == "skipped"
    assert not any("data_source" in values for _, _, values in updates)
    assert conn.execute("SELECT data_source FROM financial_data").fetchone()[0] == "dart"
    assert conn.execute("SELECT data_source FROM cash_flow_data").fetchone()[0] == "dart"


def test_existing_provenance_is_appended_after_a_fill(monkeypatch):
    conn = TypedDB()
    insert_fin(conn, False, revenue=None)
    insert_cf(conn, False, operating_cf=None)
    conn.execute("UPDATE financial_data SET data_source='dart'")
    conn.execute("UPDATE cash_flow_data SET data_source='dart'")
    no_gate(monkeypatch)

    assert collector.upsert_financial(conn, "000001", 2025, 2, 0, "CFS", {"revenue": 99.0}, True) == "fill_only"
    assert collector.upsert_cashflow(conn, "000001", 2025, 2, 0, "CFS", {"operating_cf": 99.0}, True) == "fill_only"
    assert tuple(conn.execute("SELECT revenue,data_source FROM financial_data").fetchone()) == (99.0, "dart+fnguide_fill")
    assert tuple(conn.execute("SELECT operating_cf,data_source FROM cash_flow_data").fetchone()) == (99.0, "dart+fnguide_fill")


def test_snapshot_is_fill_only_for_annual_and_quarterly(monkeypatch):
    conn = TypedDB()
    collector.save_snapshot(conn, "000001", 2025, 0, True, "CFS", "u", {"revenue": 10.0}, "t")
    collector.save_snapshot(conn, "000001", 2025, 0, 1, "CFS", "u", {"revenue": 99.0, "operating_cf": 2.0}, "t")
    collector.save_snapshot(conn, "000001", 2025, 2, False, "CFS", "u", {"revenue": 20.0}, "t")
    collector.save_snapshot(conn, "000001", 2025, 2, 0, "CFS", "u", {"revenue": 88.0, "operating_cf": 3.0}, "t")
    rows = conn.execute("SELECT is_annual,revenue,operating_cf FROM financial_source_snapshot ORDER BY quarter").fetchall()
    assert [(type(r[0]), r[0], r[1], r[2]) for r in rows] == [(int, 1, 10.0, 2.0), (int, 0, 20.0, 3.0)]


def test_q4_writer_filters_existing_non_null_values(monkeypatch):
    updates = []
    frow = [7, "000001", 2025, 4, False, "CFS", 100.0, 200.0, 300.0, None, None, None, None]
    crow = [8, "000001", 2025, 4, False, "CFS", 400.0, 500.0, 600.0, 700.0, None, None, None, None, None, None, None]
    monkeypatch.setattr(q4, "read_financial_rows", lambda *a, **k: [frow])
    monkeypatch.setattr(q4, "read_cashflow_rows", lambda *a, **k: [crow])
    monkeypatch.setattr(q4, "_raw_cf", lambda *a, **k: 1.0)
    monkeypatch.setattr(q4, "_raw_financial", lambda *a, **k: 1.0)
    monkeypatch.setattr(q4, "expected_financial_fnguide_basis", lambda *a, **k: 999.0)
    monkeypatch.setattr(q4, "gate_cashflow_row", lambda conn, payload: (True, payload, None))
    monkeypatch.setattr(q4, "safe_collector_update", lambda conn, table, row_id, values: (updates.append((table, row_id, values)) or {"updated": bool(values)}))

    result = q4.build_q4(object(), "000001", 2025, "CFS")
    assert result["status"] == "held"
    assert updates == []

