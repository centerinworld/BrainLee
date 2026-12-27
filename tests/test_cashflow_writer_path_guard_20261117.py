"""CLI-level fail-closed fixtures for the four legacy cash-flow writers.

These tests never use DART, PostgreSQL, the runtime service, or production
files.  Each test calls the real argparse entrypoint against a temporary SQLite
fixture; only the DB connector, gate, DART parser, and notification sinks are
monkeypatched.
"""

from __future__ import annotations

import importlib
import datetime
import os
import pytest
import os
import sqlite3
import subprocess
import sys
from datetime import date

import data_write_gate


migrate = importlib.import_module("migrate_datasource")
convert = importlib.import_module("scripts.convert_cf_cumulative_to_quarterly")

@pytest.fixture(autouse=True)
def owner_token(monkeypatch):
    monkeypatch.setenv("OWNER_APPLY_TOKEN", "YES-" + datetime.date.today().strftime("%Y%m%d"))
legacy = importlib.import_module("scripts.ops.legacy_dart_recollect")
integrity = importlib.import_module("check_financial_integrity")
fiscal_period = importlib.import_module("fiscal_period")


def _open(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _factory(path, calls=None, *, allow_write=True):
    def connect(**kwargs):
        if calls is not None:
            calls.append(bool(kwargs.get("readonly")))
        if not allow_write and not kwargs.get("readonly"):
            raise AssertionError("writable connection opened")
        return _open(path)
    return connect


def _scalar(path, sql, params=()):
    conn = _open(path)
    try:
        return conn.execute(sql, params).fetchone()[0]
    finally:
        conn.close()


def _rows(path, sql, params=()):
    conn = _open(path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _make_migrate_db(path):
    conn = _open(path)
    conn.executescript("""
        CREATE TABLE financial_data (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
            is_annual INT, report_type TEXT, revenue REAL, operating_profit REAL,
            net_income REAL, total_assets REAL, total_liabilities REAL, total_equity REAL
        );
        CREATE TABLE cash_flow_data (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
            is_annual INT, report_type TEXT, operating_cf REAL, investing_cf REAL,
            financing_cf REAL, capex REAL, cash_end REAL, depreciation REAL
        );
        CREATE TABLE financial_source_snapshot (
            stock_code TEXT, year INT, quarter INT, is_annual INT,
            report_type TEXT, data_source TEXT
        );
        CREATE TABLE stock_collection_config (stock_code TEXT, config_key TEXT);
    """)
    for report_type in ("CFS", "OFS"):
        conn.execute(
            "INSERT INTO financial_source_snapshot VALUES (?,?,?,?,?,?)",
            ("000001", 2024, 1, 0, report_type, "fnguide"),
        )
        conn.execute(
            "INSERT INTO financial_data "
            "(stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,net_income) "
            "VALUES (?,?,?,?,?,?,?,?)",
            ("000001", 2024, 1, 0, report_type, 100, 20, 10),
        )
        conn.execute(
            "INSERT INTO cash_flow_data "
            "(stock_code,year,quarter,is_annual,report_type,operating_cf,investing_cf,"
            "financing_cf,capex,cash_end,depreciation) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("000001", 2024, 1, 0, report_type, 10, -2, 3, 4, 5, 1),
        )
    conn.commit()
    conn.close()


def test_migrate_datasource_cli_is_read_only_and_requires_approval(tmp_path, monkeypatch):
    db = tmp_path / "migrate.db"
    _make_migrate_db(db)
    calls = []
    monkeypatch.setattr(migrate, "connect_primary_db", _factory(db, calls))
    monkeypatch.setattr(data_write_gate, "_FX_CODES", set())

    assert migrate.main([]) == 0
    assert calls == [True]
    assert not any(r["name"] == "data_source" for r in _rows(db, "PRAGMA table_info(cash_flow_data)"))

    assert migrate.main(["--apply"]) == 2
    assert calls == [True]
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == 2


def test_migrate_datasource_gate_rejection_writes_nothing(tmp_path, monkeypatch):
    db = tmp_path / "migrate_gate.db"
    _make_migrate_db(db)
    monkeypatch.setattr(migrate, "connect_primary_db", _factory(db))
    monkeypatch.setattr(migrate, "VERIFY_DIR", tmp_path / "verify")
    monkeypatch.setattr(data_write_gate, "gate_cashflow_row", lambda *_a, **_k: (False, {}, "BLOCKED"))

    assert migrate.main(["--apply", "--approval-ref", "fixture-approval"]) == 3
    assert not any(r["name"] == "data_source" for r in _rows(db, "PRAGMA table_info(cash_flow_data)"))
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == 2


def test_migrate_datasource_apply_preserves_cfs_and_ofs_rows(tmp_path, monkeypatch):
    db = tmp_path / "migrate_apply.db"
    _make_migrate_db(db)
    monkeypatch.setattr(migrate, "connect_primary_db", _factory(db))
    monkeypatch.setattr(migrate, "VERIFY_DIR", tmp_path / "verify")
    monkeypatch.setattr(data_write_gate, "_FX_CODES", set())
    seen_report_types = []
    real_gate = data_write_gate.gate_cashflow_row

    def recording_gate(conn, payload, **kwargs):
        seen_report_types.append(payload.get("report_type"))
        return real_gate(conn, payload, **kwargs)

    monkeypatch.setattr(data_write_gate, "gate_cashflow_row", recording_gate)

    assert migrate.main(["--apply", "--approval-ref", "fixture-approval"]) == 0
    assert sorted(seen_report_types) == ["CFS", "OFS"]
    rows = _rows(db, "SELECT report_type, data_source FROM cash_flow_data ORDER BY report_type")
    assert [(r["report_type"], r["data_source"]) for r in rows] == [("CFS", "fnguide"), ("OFS", "fnguide")]


def _make_convert_db(path):
    conn = _open(path)
    conn.executescript("""
        CREATE TABLE cash_flow_data (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
            is_annual INT, report_type TEXT, operating_cf REAL, investing_cf REAL,
            financing_cf REAL, capex REAL, cash_end REAL, depreciation REAL,
            operating_cf_q REAL, investing_cf_q REAL, financing_cf_q REAL,
            capex_q REAL, value_type TEXT, data_source TEXT
        );
        CREATE TABLE stock_collection_config (stock_code TEXT, config_key TEXT);
    """)

    def add(code, quarter, annual, report_type, op, inv, fin, cap):
        conn.execute(
            "INSERT INTO cash_flow_data "
            "(stock_code,year,quarter,is_annual,report_type,operating_cf,investing_cf,"
            "financing_cf,capex,data_source) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (code, 2024, quarter, annual, report_type, op, inv, fin, cap, "fixture"),
        )

    for report_type, base in (("CFS", (10, 30, 60, 100, 40)), ("OFS", (5, 15, 30, 50, 20))):
        add("000001", 1, 0, report_type, base[0], -1, 2, 3)
        add("000001", 2, 0, report_type, base[1], -2, 3, 4)
        add("000001", 3, 0, report_type, base[2], -3, 4, 5)
        add("000001", 4, 1, report_type, base[3], -4, 5, 6)
        add("000001", 4, 0, report_type, base[4], -5, 6, 7)
    add("000002", 1, 0, "CFS", 10, -1, 2, 3)
    add("000002", 3, 0, "CFS", 60, -3, 4, 5)
    add("000002", 4, 1, "CFS", 100, -4, 5, 6)
    add("000003", 1, 0, "CFS", 10, -1, 2, 3)
    add("000003", 2, 0, "CFS", 30, -2, 3, 4)
    add("000003", 3, 0, "CFS", 60, -3, 4, 5)
    add("000003", 4, 1, "CFS", 100, -4, 5, 6)
    conn.commit()
    conn.close()


def test_convert_cli_dry_run_and_missing_approval_write_nothing(tmp_path, monkeypatch):
    db = tmp_path / "convert.db"
    _make_convert_db(db)
    calls = []
    monkeypatch.setattr(convert, "connect_primary_db", _factory(db, calls))
    monkeypatch.setattr(data_write_gate, "_FX_CODES", set())
    before = _scalar(db, "SELECT COUNT(*) FROM cash_flow_data")

    assert convert.main(["--years", "2024-2024"]) == 0
    assert set(calls) == {True}
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == before
    assert _scalar(db, "SELECT COUNT(operating_cf_q) FROM cash_flow_data") == 0

    assert convert.main(["--apply", "--years", "2024-2024"]) == 2
    assert _scalar(db, "SELECT COUNT(operating_cf_q) FROM cash_flow_data") == 0
    assert not any(r["name"].startswith("cash_flow_data_backup_") for r in _rows(db, "SELECT name FROM sqlite_master WHERE type='table'"))


def test_convert_cli_gate_rejection_writes_nothing(tmp_path, monkeypatch):
    db = tmp_path / "convert_gate.db"
    _make_convert_db(db)
    monkeypatch.setattr(convert, "connect_primary_db", _factory(db))
    monkeypatch.setattr(data_write_gate, "gate_cashflow_row", lambda *_a, **_k: (False, {}, "BLOCKED"))

    assert convert.main(["--apply", "--approval-ref", "fixture-approval", "--years", "2024-2024"]) == 3
    assert _scalar(db, "SELECT COUNT(operating_cf_q) FROM cash_flow_data") == 0
    assert not any(r["name"].startswith("cash_flow_data_backup_") for r in _rows(db, "SELECT name FROM sqlite_master WHERE type='table'"))


def test_convert_cli_valid_quarters_are_cfs_ofs_separated_and_never_insert_q4(tmp_path, monkeypatch):
    db = tmp_path / "convert_apply.db"
    _make_convert_db(db)
    monkeypatch.setattr(convert, "connect_primary_db", _factory(db))
    monkeypatch.setattr(data_write_gate, "_FX_CODES", set())
    before = _scalar(db, "SELECT COUNT(*) FROM cash_flow_data")

    assert convert.main(["--apply", "--approval-ref", "fixture-approval", "--years", "2024-2024"]) == 0
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == before

    rows = _rows(db, """
        SELECT report_type, quarter, operating_cf_q FROM cash_flow_data
        WHERE stock_code='000001' AND is_annual=0 ORDER BY report_type, quarter
    """)
    got = {(r["report_type"], r["quarter"]): r["operating_cf_q"] for r in rows}
    assert got == {
        ("CFS", 1): 10, ("CFS", 2): 20, ("CFS", 3): 30, ("CFS", 4): 40,
        ("OFS", 1): 5, ("OFS", 2): 10, ("OFS", 3): 15, ("OFS", 4): 20,
    }

    missing_prior = _rows(db, """
        SELECT quarter, operating_cf_q FROM cash_flow_data
        WHERE stock_code='000002' AND is_annual=0 ORDER BY quarter
    """)
    assert [(r["quarter"], r["operating_cf_q"]) for r in missing_prior] == [(1, 10), (3, None)]

    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data WHERE stock_code='000003' AND quarter=4 AND is_annual=0") == 0
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data WHERE stock_code='000002' AND quarter IN (2,3) AND is_annual=0") == 1


def test_convert_q3_without_annual_derives_from_matching_q2_and_preserves_existing_q(tmp_path, monkeypatch):
    db = tmp_path / "convert_q3_current.db"
    _make_convert_db(db)
    conn = _open(db)
    conn.execute("DELETE FROM cash_flow_data WHERE stock_code='000001'")
    for quarter, op in ((1, 100), (2, 250), (3, 420)):
        conn.execute(
            "INSERT INTO cash_flow_data "
            "(stock_code,year,quarter,is_annual,report_type,operating_cf) "
            "VALUES (?,?,?,?,?,?)", ("000010", 2026, quarter, 0, "CFS", op)
        )
    conn.execute(
        "INSERT INTO cash_flow_data "
        "(stock_code,year,quarter,is_annual,report_type,operating_cf,operating_cf_q) "
        "VALUES (?,?,?,?,?,?,?)", ("000011", 2026, 1, 0, "CFS", 90, 999)
    )
    conn.execute(
        "INSERT INTO cash_flow_data "
        "(stock_code,year,quarter,is_annual,report_type,operating_cf) "
        "VALUES (?,?,?,?,?,?)", ("000011", 2026, 2, 0, "CFS", 190)
    )
    conn.execute(
        "INSERT INTO cash_flow_data "
        "(stock_code,year,quarter,is_annual,report_type,operating_cf) "
        "VALUES (?,?,?,?,?,?)", ("000011", 2026, 3, 0, "CFS", 300)
    )
    conn.commit(); conn.close()
    monkeypatch.setattr(convert, "connect_primary_db", _factory(db))
    monkeypatch.setattr(data_write_gate, "_FX_CODES", set())

    assert convert.main(["--apply", "--approval-ref", "fixture-approval", "--years", "2026-2026"]) == 0
    rows = _rows(db, "SELECT stock_code, quarter, operating_cf_q FROM cash_flow_data WHERE year=2026 ORDER BY stock_code, quarter")
    assert [(r["stock_code"], r["quarter"], r["operating_cf_q"]) for r in rows] == [
        ("000010", 1, 100), ("000010", 2, 150), ("000010", 3, 170),
        ("000011", 1, 999), ("000011", 2, 100), ("000011", 3, 110),
    ]


def _make_legacy_db(path):
    conn = _open(path)
    conn.executescript("""
        CREATE TABLE stock_universe (
            stock_code TEXT, stock_name TEXT, stock_type TEXT, market TEXT,
            base_date TEXT, shares_issued REAL
        );
        CREATE TABLE price_history (stock_code TEXT, date TEXT);
        CREATE TABLE financial_data (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
            is_annual INT, report_type TEXT, revenue REAL, operating_profit REAL,
            net_income REAL, total_assets REAL, total_liabilities REAL,
            total_equity REAL, eps REAL, data_source TEXT, updated_at TEXT
        );
        CREATE TABLE cash_flow_data (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
            is_annual INT, report_type TEXT, operating_cf REAL, investing_cf REAL,
            financing_cf REAL, capex REAL, cash_end REAL, depreciation REAL,
            operating_cf_q REAL, investing_cf_q REAL, financing_cf_q REAL,
            capex_q REAL, depreciation_q REAL, value_type TEXT, data_source TEXT
        );
        CREATE TABLE stock_collection_config (stock_code TEXT, config_key TEXT);
        CREATE TABLE write_gate_log (
            gate_ts TEXT, table_name TEXT, stock_code TEXT, year INT, quarter INT,
            is_annual INT, report_type TEXT, level TEXT, reason_code TEXT,
            message TEXT, payload_json TEXT
        );
    """)
    conn.execute("INSERT INTO stock_universe VALUES (?,?,?,?,?,?)",
                 ("000001", "Fixture", "보통주", "KOSPI", date.today().isoformat(), 1000))
    conn.execute("INSERT INTO price_history VALUES (?,?)", ("000001", date.today().isoformat()))
    conn.execute(
        "INSERT INTO financial_data "
        "(stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,net_income,data_source,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("000001", 2024, 1, 0, "CFS", 100, 10, 5, "legacy_collected", "2024-01-01"),
    )
    conn.commit()
    conn.close()


def _patch_legacy_cli(monkeypatch, db, tmp_path):
    monkeypatch.setattr(legacy, "connect_primary_db", _factory(db))
    monkeypatch.setattr(legacy, "CKPT_PATH", tmp_path / "checkpoint.json")
    monkeypatch.setattr(legacy, "OUT_DIR", tmp_path)
    monkeypatch.setattr(data_write_gate, "_FX_CODES", set())

    def corp_map():
        legacy._CORP_MAP = {"000001": "corp"}
    monkeypatch.setattr(legacy, "build_corp_map", corp_map)


def test_legacy_cli_dry_run_and_missing_approval_write_nothing(tmp_path, monkeypatch):
    db = tmp_path / "legacy.db"
    _make_legacy_db(db)
    _patch_legacy_cli(monkeypatch, db, tmp_path)
    planned = []
    monkeypatch.setattr(legacy, "process_stock_year", lambda *a, **k: planned.append((a[1], a[2])) or "planned")

    assert legacy.main(["--code", "000001", "--year", "2024", "--dry-run"]) == 0
    assert planned == [("000001", 2024)]
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == 0
    assert not (tmp_path / "checkpoint.json").exists()

    called = []
    monkeypatch.setattr(legacy, "build_corp_map", lambda: called.append(True))
    assert legacy.main(["--apply", "--code", "000001", "--year", "2024"]) == 2
    assert called == []
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == 0


def test_legacy_cli_gate_rejection_writes_nothing(tmp_path, monkeypatch):
    db = tmp_path / "legacy_gate.db"
    _make_legacy_db(db)
    _patch_legacy_cli(monkeypatch, db, tmp_path)
    monkeypatch.setattr(data_write_gate, "gate_cashflow_row", lambda *_a, **_k: (False, {}, "BLOCKED"))
    monkeypatch.setattr(legacy, "gate_cashflow_row", lambda *_a, **_k: (False, {}, "BLOCKED"))

    def rejected_process(conn, sc, year, corp_code, log_rows, with_ofs=False):
        candidate = legacy.normalize_quarterly_cashflows({1: {"ocf": 10}})[1]
        assert legacy.update_cf_quarter(conn, sc, year, 1, candidate, report_type="CFS") is False
        log_rows.append({"stock_code": sc, "year": year, "status": "CF_GATE_BLOCKED"})
        return "CF_GATE_BLOCKED"

    monkeypatch.setattr(legacy, "process_stock_year", rejected_process)
    assert legacy.main(["--apply", "--approval-ref", "fixture-approval", "--code", "000001", "--year", "2024"]) == 0
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == 0
    assert _scalar(db, "SELECT data_source FROM financial_data WHERE stock_code='000001'") == "legacy_collected"


def test_legacy_cli_quarterly_writes_keep_cfs_and_ofs_separate(tmp_path, monkeypatch):
    db = tmp_path / "legacy_apply.db"
    _make_legacy_db(db)
    _patch_legacy_cli(monkeypatch, db, tmp_path)

    def valid_process(conn, sc, year, corp_code, log_rows, with_ofs=False):
        for report_type, bump in (("CFS", 0), ("OFS", 100)):
            candidates = legacy.normalize_quarterly_cashflows({
                1: {"ocf": 10 + bump}, 2: {"ocf": 30 + bump}, 3: {"ocf": 60 + bump},
            })
            for q in (1, 2, 3):
                assert legacy.update_cf_quarter(conn, sc, year, q, candidates[q], report_type=report_type)
        log_rows.append({"stock_code": sc, "year": year, "status": "fixture"})
        return "CFS/OFS processed"

    monkeypatch.setattr(legacy, "process_stock_year", valid_process)
    assert legacy.main(["--apply", "--approval-ref", "fixture-approval", "--code", "000001", "--year", "2024"]) == 0
    rows = _rows(db, """
        SELECT report_type, quarter, operating_cf_q FROM cash_flow_data
        ORDER BY report_type, quarter
    """)
    assert [(r["report_type"], r["quarter"], r["operating_cf_q"]) for r in rows] == [
        ("CFS", 1, 10), ("CFS", 2, 20), ("CFS", 3, 30),
        ("OFS", 1, 110), ("OFS", 2, 20), ("OFS", 3, 30),
    ]
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data WHERE quarter=4") == 0


def test_legacy_cf_quarter_persists_gate_normalized_q1_fill(tmp_path, monkeypatch):
    """The gate's Q1 cumulative-to-quarter fill must reach the stored row."""
    db = tmp_path / "legacy_q1_fill.db"
    _make_legacy_db(db)
    monkeypatch.setattr(legacy, "DRY_RUN", False)
    monkeypatch.setattr(legacy, "WRITE_APPROVAL_REF", "fixture-approval")
    conn = _open(db)
    try:
        assert legacy.update_cf_quarter(conn, "000001", 2024, 1, {"ocf": 11}, report_type="CFS")
        conn.commit()
        row = conn.execute(
            "SELECT operating_cf_q FROM cash_flow_data "
            "WHERE stock_code='000001' AND year=2024 AND quarter=1 AND is_annual=0 "
            "AND report_type='CFS'"
        ).fetchone()
        assert row is not None and row["operating_cf_q"] == 11
    finally:
        conn.close()


def test_legacy_real_process_preflight_blocks_before_financial_write(tmp_path, monkeypatch):
    """The real stock-year path must reject CF before touching financial_data."""
    db = tmp_path / "legacy_preflight.db"
    _make_legacy_db(db)
    monkeypatch.setattr(legacy, "DRY_RUN", False)
    monkeypatch.setattr(legacy, "WRITE_APPROVAL_REF", "fixture-approval")
    monkeypatch.setattr(legacy.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(fiscal_period, "fiscal_month", lambda _code: 12)
    monkeypatch.setattr(legacy, "gate_cashflow_row", lambda *_a, **_k: (False, {}, "BLOCKED"))

    def fake_fetch(_corp, _year, code, fs_div):
        return [] if fs_div == "OFS" else [{"reprt_code": code}]

    cf_by_report = {
        "11013": {"ocf": 10}, "11012": {"ocf": 30},
        "11014": {"ocf": 60}, "11011": {"ocf": 100},
    }
    monkeypatch.setattr(legacy, "fetch_dart", fake_fetch)
    monkeypatch.setattr(legacy, "extract_cf", lambda rows: cf_by_report.get(rows[0]["reprt_code"], {}))
    monkeypatch.setattr(legacy, "extract_pl", lambda _rows, _fs: {})

    conn = _open(db)
    try:
        log_rows = []
        result = legacy.process_stock_year(conn, "000001", 2024, "corp", log_rows)
        assert result == "CFS/OFS processed"
        assert any("CF_GATE_BLOCKED" in str(row.get("status", "")) for row in log_rows)
    finally:
        conn.close()

    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == 0
    assert _scalar(db, "SELECT COUNT(*) FROM financial_data") == 1
    assert _scalar(db, "SELECT data_source FROM financial_data WHERE stock_code='000001'") == "legacy_collected"
    assert _scalar(db, "SELECT operating_profit FROM financial_data WHERE stock_code='000001'") == 10


def _make_integrity_db(path):
    conn = _open(path)
    conn.executescript("""
        CREATE TABLE stock_universe (
            stock_code TEXT, stock_name TEXT, stock_type TEXT, market TEXT,
            base_date TEXT, shares_issued REAL
        );
        CREATE TABLE financial_data (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
            is_annual INT, report_type TEXT, revenue REAL, operating_profit REAL,
            net_income REAL, total_assets REAL, total_liabilities REAL,
            total_equity REAL, eps REAL, roe REAL, bps REAL, capital_stock REAL,
            data_source TEXT
        );
        CREATE TABLE cash_flow_data (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INT, quarter INT,
            is_annual INT, report_type TEXT, operating_cf REAL, investing_cf REAL,
            financing_cf REAL, capex REAL, cash_end REAL, depreciation REAL,
            data_source TEXT
        );
    """)
    year = date.today().year
    conn.execute(
        "INSERT INTO stock_universe VALUES (?,?,?,?,?,?)",
        ("000001", "Fixture", "보통주", "KOSPI", date.today().isoformat(), 1000),
    )
    conn.execute(
        "INSERT INTO cash_flow_data "
        "(stock_code,year,quarter,is_annual,report_type,operating_cf,depreciation,data_source) "
        "VALUES (?,?,?,?,?,?,?,?)",
        ("000001", year, 1, 0, "CFS", 10, None, "dart"),
    )
    conn.commit()
    conn.close()


def test_integrity_cli_is_read_only_and_requires_approval(tmp_path, monkeypatch):
    db = tmp_path / "integrity.db"
    _make_integrity_db(db)
    calls = []

    def guarded_conn(readonly=False):
        calls.append(bool(readonly))
        if not readonly:
            raise AssertionError("writable connection opened in read-only CLI")
        return _open(db)

    monkeypatch.setattr(integrity, "get_conn", guarded_conn)
    assert integrity.main(["--quarters", "2"]) == 0
    assert calls and set(calls) == {True}
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == 1

    monkeypatch.setattr(integrity, "get_conn", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("DB must not be opened")))
    assert integrity.main(["--apply"]) == 2


def test_integrity_cli_gate_rejection_opens_no_writable_connection(tmp_path, monkeypatch):
    db = tmp_path / "integrity_gate.db"
    _make_integrity_db(db)
    calls = []

    def guarded_conn(readonly=False):
        calls.append(bool(readonly))
        if not readonly:
            raise AssertionError("writable connection opened after gate rejection")
        return _open(db)

    monkeypatch.setattr(integrity, "get_conn", guarded_conn)
    monkeypatch.setattr(data_write_gate, "gate_cashflow_row", lambda *_a, **_k: (False, {}, "BLOCKED"))
    assert integrity.main(["--apply", "--approval-ref", "fixture-approval", "--quarters", "2"]) == 3
    assert calls and set(calls) == {True}
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data") == 1
    assert _scalar(db, "SELECT COUNT(*) FROM cash_flow_data WHERE depreciation IS NULL") == 1


def test_integrity_derivation_keeps_cfs_and_ofs_separate(tmp_path, monkeypatch):
    db = tmp_path / "integrity_cfs_ofs.db"
    _make_integrity_db(db)
    year = date.today().year
    conn = _open(db)

    def add(quarter, is_annual, report_type, net_income):
        conn.execute(
            "INSERT INTO financial_data "
            "(stock_code,year,quarter,is_annual,report_type,net_income,data_source) "
            "VALUES (?,?,?,?,?,?,?)",
            ("000001", year, quarter, is_annual, report_type, net_income, "fixture"),
        )

    add(1, 0, "CFS", 10)
    add(2, 1, "CFS", 30)
    add(2, 0, "CFS", None)
    add(1, 0, "OFS", 100)
    add(2, 1, "OFS", 300)
    add(2, 0, "OFS", None)
    conn.commit()

    def direct_update(target, table, row_id, updates):
        columns = sorted(updates)
        target.execute(
            f"UPDATE {table} SET {', '.join(f'{col}=?' for col in columns)} WHERE id=?",
            [updates[col] for col in columns] + [row_id],
        )
        return {"updated": True}

    monkeypatch.setattr(integrity, "_safe_update_id", direct_update)
    try:
        assert integrity.derive_quarterly_from_cumulative(conn, ["000001"], [(year, 2)]) == 2
    finally:
        conn.close()

    rows = _rows(
        db,
        "SELECT report_type, net_income FROM financial_data "
        "WHERE stock_code='000001' AND year=? AND quarter=2 AND is_annual=0 "
        "ORDER BY report_type",
        (year,),
    )
    assert [(r["report_type"], r["net_income"]) for r in rows] == [("CFS", 20), ("OFS", 200)]


def test_all_four_entrypoints_use_primary_connector_not_direct_sqlite():
    for module in (migrate, convert, legacy, integrity):
        source = open(module.__file__, encoding="utf-8").read()
        assert "connect_primary_db" in source
        assert "sqlite3.connect(" not in source


def test_scheduled_batch_and_wrappers_are_read_only_without_explicit_apply(tmp_path):
    """The real scheduler/resume/wrapper commands must fail closed before I/O."""
    root = __file__.split("/tests/")[0]
    env = os.environ.copy()
    env.update({
        "DART_API_KEY": "fixture",
        "KIS_APP_KEY": "fixture",
        "KIS_APP_SECRET": "fixture",
        "KIS_ACCOUNT_NO": "fixture",
        "TELEGRAM_API_ID": "1",
        "TELEGRAM_API_HASH": "fixture",
        "TELEGRAM_PHONE": "fixture",
    })
    result = subprocess.run(
        [sys.executable, f"{root}/collect_dart_cashflow_batch.py", "--fill-missing", "--limit", "1"],
        cwd=root, env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0
    assert "no DB/network access" in result.stdout

    scheduler_source = open(f"{root}/scheduler.py", encoding="utf-8").read()
    assert '"collect_dart_cashflow_batch.py", "--fill-missing", "--years", "5"' in scheduler_source
    assert '"collect_dart_cashflow_batch.py", "--fill-missing", "--years", "5", "--apply"' not in scheduler_source
    assert "--apply" not in open(f"{root}/scripts/run_dart_2020_backfill_all.sh", encoding="utf-8").read()
    assert "--apply" not in open(f"{root}/scripts/run_cf_conversion_after_fnguide.sh", encoding="utf-8").read()
