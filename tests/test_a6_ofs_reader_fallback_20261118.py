"""A6 CFS→OFS reader fallback — real-entrypoint regression tests (2026-11-18).

Contract:
* explicit ``preferred_report_type=OFS`` is authoritative and never reads CFS;
* otherwise CFS wins for each exact period;
* OFS is used only when CFS has no row for that exact period;
* a NULL/missing field in a present CFS row stays NULL (no OFS borrowing).
"""
from __future__ import annotations

import sqlite3
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import db_compat
import models
import processor
from signal_data_gate import (pick_preferred_period_rows, preferred_period_source,
                              read_period_preferred, read_series_preferred,
                              preferred_report_type_period_predicate)

CODE = "005930"
CODE2 = "000660"


def _sqlite_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE stock_collection_config (
            stock_code TEXT, config_key TEXT, config_value TEXT
        );
        CREATE TABLE stock_universe (
            stock_code TEXT, stock_name TEXT, market TEXT, market_cap REAL,
            shares_issued REAL, sector_large TEXT, sector_mid TEXT, base_date TEXT
        );
        CREATE TABLE financial_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT, stock_code TEXT, year INTEGER,
            quarter INTEGER, is_annual INTEGER, report_type TEXT,
            revenue REAL, operating_profit REAL, net_income REAL,
            total_assets REAL, total_liabilities REAL, total_equity REAL,
            capital_stock REAL, eps REAL, bps REAL, dps REAL, cash REAL,
            total_shares REAL, depreciation_amortization REAL, roe REAL,
            data_source TEXT, updated_at TEXT, created_at TEXT
        );
        CREATE TABLE cash_flow_data (
            id INTEGER PRIMARY KEY AUTOINCREMENT, stock_code TEXT, year INTEGER,
            quarter INTEGER, is_annual INTEGER, report_type TEXT,
            operating_cf REAL, investing_cf REAL, financing_cf REAL,
            capex REAL, cash_end REAL, depreciation REAL,
            operating_cf_q REAL, investing_cf_q REAL, financing_cf_q REAL,
            capex_q REAL, depreciation_q REAL, value_type TEXT, data_source TEXT
        );
        CREATE TABLE price_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, stock_code TEXT, date TEXT,
            open REAL, high REAL, low REAL, close REAL, volume REAL
        );
        CREATE TABLE dart_cost_quarterly (
            stock_code TEXT, fiscal_year INTEGER, fiscal_quarter INTEGER,
            report_type TEXT, material_cost_krw REAL, inventory_assets_krw REAL
        );
        CREATE TABLE dart_material_purchase (
            stock_code TEXT, year INTEGER, material_purchase_krw REAL
        );
        CREATE TABLE order_backlog (
            stock_code TEXT, year INTEGER, quarter INTEGER,
            backlog_normalized REAL, backlog_amount REAL
        );
        CREATE TABLE data_anomaly_daily (
            check_date TEXT, check_name TEXT, stock_code TEXT, year INTEGER,
            quarter INTEGER, report_type TEXT, detail TEXT, known INTEGER,
            PRIMARY KEY (check_date, check_name, stock_code, year, quarter, report_type)
        );
        """
    )


def _open(conn: sqlite3.Connection) -> sqlite3.Connection:
    """Return a new connection to the same shared in-memory database."""
    return sqlite3.connect(conn.execute("PRAGMA database_list").fetchone()[2] or ":memory:")


def _import_main(monkeypatch):
    """Import main against throwaway SQLite connections.

    ``main`` imports ``routes.backtest``, which runs ``init_backtest_db()`` at
    import time.  Point that path at in-memory SQLite so the fixture never
    probes the configured PostgreSQL URL.
    """
    if "main" in sys.modules:
        return sys.modules["main"]
    import config
    import database
    import db_compat as _dc
    _engine = create_engine("sqlite:///:memory:")
    monkeypatch.setattr(database, "engine", _engine)
    # Route modules imported by main run their own CREATE TABLE/seed helpers at
    # import time.  Their SQLite branch creates the schema; the Postgres branch
    # assumes migration-created tables that a clean test process does not have.
    monkeypatch.setattr(config, "IS_POSTGRES", False)
    name = f"file:a6_main_{uuid.uuid4().hex}?mode=memory&cache=shared"
    anchor = sqlite3.connect(name, uri=True, check_same_thread=False)
    anchor.row_factory = sqlite3.Row
    # Pre-existing production tables referenced by import-time index creation.
    anchor.execute("CREATE TABLE IF NOT EXISTS us_price_history(date TEXT, ticker TEXT)")

    def _main_connect(*a, _name=name, _anchor=anchor, **k):
        c = sqlite3.connect(_name, uri=True, check_same_thread=False)
        c.row_factory = sqlite3.Row
        return c

    import backtest_common as _bt
    import db_utils as _du
    monkeypatch.setattr(_bt, "IS_POSTGRES", False)
    monkeypatch.setattr(_bt, "connect_primary_db", _main_connect)
    monkeypatch.setattr(_dc, "connect_primary_db", _main_connect)
    monkeypatch.setattr(_du, "connect_stock_db", _main_connect)
    import live_trading_data as _ltd
    monkeypatch.setattr(_ltd, "IS_POSTGRES", False)
    monkeypatch.setattr(_ltd, "engine", _engine)
    monkeypatch.setattr(_ltd, "connect_stock_db", _main_connect)
    # Two router modules are untracked in the deployed runtime and therefore
    # absent from a clean HEAD clone.  They are unrelated to financial readers,
    # so stub only the ``router`` symbol main.py imports.
    import types
    from fastapi import APIRouter
    for _name in ("routes.stockeasy_metrics_api", "routes.energy_outlook"):
        if _name not in sys.modules:
            _mod = types.ModuleType(_name)
            _mod.router = APIRouter()
            sys.modules[_name] = _mod
    import main
    return main


@pytest.fixture()
def db():
    name = f"file:a6_ofs_{uuid.uuid4().hex}?mode=memory&cache=shared"
    anchor = sqlite3.connect(name, uri=True, check_same_thread=False)
    anchor.row_factory = sqlite3.Row
    _sqlite_schema(anchor)
    anchor.execute("INSERT INTO stock_universe VALUES(?,?,?,?,?,?,?,?)",
                   (CODE, "삼성전자", "KOSPI", 1e14, 1e9, "IT", "반도체", "2024-01-01"))
    anchor.execute("INSERT INTO stock_universe VALUES(?,?,?,?,?,?,?,?)",
                   (CODE2, "SK하이닉스", "KOSPI", 1e14, 1e9, "IT", "반도체", "2024-01-01"))
    anchor.execute("INSERT INTO price_history(stock_code,date,close) VALUES(?,?,?)",
                   (CODE, "2024-06-01", 70000.0))
    anchor.commit()

    def connect(*args, **kwargs):
        c = sqlite3.connect(name, uri=True)
        c.row_factory = sqlite3.Row
        return c

    yield anchor, connect
    anchor.close()


def fin(db, code, year, quarter, annual, rt, **kw):
    cols = ["stock_code", "year", "quarter", "is_annual", "report_type",
            "revenue", "operating_profit", "net_income", "total_assets",
            "total_liabilities", "total_equity", "capital_stock", "eps", "bps",
            "dps", "cash", "total_shares", "depreciation_amortization", "roe",
            "data_source", "updated_at", "created_at"]
    vals = [code, year, quarter, int(bool(annual)), rt,
            kw.get("revenue"), kw.get("operating_profit"), kw.get("net_income"),
            kw.get("total_assets"), kw.get("total_liabilities"), kw.get("total_equity"),
            kw.get("capital_stock"), kw.get("eps"), kw.get("bps"), kw.get("dps"),
            kw.get("cash"), kw.get("total_shares"), kw.get("depreciation_amortization"),
            kw.get("roe"), kw.get("data_source", "dart"), kw.get("updated_at", "2024-01-01"),
            kw.get("created_at", "2024-01-01")]
    db.execute(f"INSERT INTO financial_data({','.join(cols)}) VALUES({','.join('?'*len(cols))})", vals)


def cf(db, code, year, quarter, annual, rt, **kw):
    cols = ["stock_code", "year", "quarter", "is_annual", "report_type",
            "operating_cf", "investing_cf", "financing_cf", "capex", "cash_end",
            "depreciation", "operating_cf_q", "investing_cf_q", "financing_cf_q",
            "capex_q", "depreciation_q", "value_type", "data_source"]
    vals = [code, year, quarter, int(bool(annual)), rt,
            kw.get("operating_cf"), kw.get("investing_cf"), kw.get("financing_cf"),
            kw.get("capex"), kw.get("cash_end"), kw.get("depreciation"),
            kw.get("operating_cf_q"), kw.get("investing_cf_q"), kw.get("financing_cf_q"),
            kw.get("capex_q"), kw.get("depreciation_q"), kw.get("value_type", "cumulative"),
            kw.get("data_source", "dart")]
    db.execute(f"INSERT INTO cash_flow_data({','.join(cols)}) VALUES({','.join('?'*len(cols))})", vals)


def add_quarters(db, code, rt, *, rev_base=100.0, ni=10.0, eps=10.0, bps=None,
                 revenue_mult=1.0, net_income=10.0):
    """Four consecutive 2023 quarters for TTM/Graham tests."""
    for q in (1, 2, 3, 4):
        fin(db, code, 2023, q, False, rt,
            revenue=(rev_base * q * revenue_mult), operating_profit=5.0 * q,
            net_income=net_income, total_equity=1000.0,
            eps=(eps * q if eps is not None else None), bps=(bps if bps is not None else 100.0),
            roe=1.0, data_source="dart")


# ══════════════════════════════ shared helper ══════════════════════════════
def test_shared_selector_cfs_only(db):
    anchor, _ = db
    fin(anchor, "A", 2024, 0, True, "CFS", revenue=100, net_income=10)
    anchor.commit()
    basis, rows = read_series_preferred(anchor, "A", is_annual=True)
    assert basis == "CFS" and len(rows) == 1 and rows[0]["net_income"] == 10
    assert (rows[0]["year"], rows[0]["quarter"]) == (2024, 0)


def test_shared_selector_ofs_only(db):
    anchor, _ = db
    fin(anchor, "A", 2024, 0, True, "OFS", revenue=200, net_income=20)
    anchor.commit()
    basis, rows = read_series_preferred(anchor, "A", is_annual=True)
    assert basis == "OFS" and rows[0]["revenue"] == 200


def test_shared_selector_both_present_cfs_wins(db):
    anchor, _ = db
    fin(anchor, "A", 2024, 0, True, "CFS", revenue=100, net_income=10)
    fin(anchor, "A", 2024, 0, True, "OFS", revenue=200, net_income=20)
    anchor.commit()
    basis, rows = read_series_preferred(anchor, "A", is_annual=True)
    assert basis == "CFS" and rows[0]["revenue"] == 100


def test_shared_selector_explicit_ofs_is_authoritative(db):
    anchor, _ = db
    anchor.execute("INSERT INTO stock_collection_config VALUES('A','preferred_report_type','OFS')")
    fin(anchor, "A", 2024, 0, True, "CFS", revenue=100, net_income=10)
    fin(anchor, "A", 2024, 0, True, "OFS", revenue=200, net_income=20)
    anchor.commit()
    basis, rows = read_series_preferred(anchor, "A", is_annual=True)
    assert basis == "OFS" and rows[0]["revenue"] == 200
    assert read_period_preferred(anchor, "A", year=2024, is_annual=True)[0] == "OFS"


def test_shared_selector_missing_cfs_field_stays_null(db):
    anchor, _ = db
    fin(anchor, "A", 2024, 0, True, "CFS", revenue=100, net_income=None)
    fin(anchor, "A", 2024, 0, True, "OFS", revenue=200, net_income=20)
    anchor.commit()
    basis, rows = read_series_preferred(anchor, "A", is_annual=True)
    assert basis == "CFS" and rows[0]["net_income"] is None


def test_shared_selector_missing_period_is_empty_and_mixed_is_reported(db):
    anchor, _ = db
    fin(anchor, "A", 2024, 0, True, "CFS", revenue=100)
    fin(anchor, "A", 2023, 0, True, "OFS", revenue=90)
    anchor.commit()
    assert read_period_preferred(anchor, "A", year=2022, is_annual=True)[1] == []
    basis, rows = read_series_preferred(anchor, "A", is_annual=True)
    assert basis == "MIXED" and [r["basis_used"] for r in rows] == ["CFS", "OFS"]


def test_pick_preferred_rows_supports_callable_period_key(db):
    rows = [
        {"year": 2024, "quarter": 1, "report_type": "OFS", "v": 1},
        {"year": 2024, "quarter": 1, "report_type": "CFS", "v": 2},
        {"year": 2024, "quarter": 2, "report_type": "OFS", "v": 3},
    ]
    picked = pick_preferred_period_rows(rows, period_key=lambda r: (r["year"], r["quarter"]))
    assert [(r["v"]) for r in picked] == [2, 3]


# ══════════════════════════════════ main.py ══════════════════════════════════
def test_main_ttm_cfs_first_period_fallback_and_explicit_ofs(db, monkeypatch):
    anchor, connect = db
    add_quarters(anchor, CODE, "CFS", rev_base=100.0, eps=10.0)
    add_quarters(anchor, CODE, "OFS", rev_base=200.0, eps=20.0)
    anchor.commit()
    main = _import_main(monkeypatch)
    monkeypatch.setattr(main, "connect_stock_db", lambda *a, **k: connect())
    base = main._calc_ttm_fundamentals(CODE)
    assert base["report_basis"] == "CFS" and base["revenue"] == pytest.approx(1000.0)
    explicit = main._calc_ttm_fundamentals(CODE, report_type="OFS")
    assert explicit["report_basis"] == "OFS" and explicit["revenue"] == pytest.approx(2000.0)

    anchor.execute("DELETE FROM financial_data WHERE report_type='CFS'")
    anchor.commit()
    fallback = main._calc_ttm_fundamentals(CODE)
    assert fallback["report_basis"] == "OFS" and fallback["revenue"] == pytest.approx(2000.0)


def test_main_ttm_missing_cfs_field_does_not_borrow_ofs(db, monkeypatch):
    anchor, connect = db
    add_quarters(anchor, CODE, "CFS", net_income=None, eps=None)
    add_quarters(anchor, CODE, "OFS", net_income=20.0, eps=20.0)
    anchor.commit()
    main = _import_main(monkeypatch)
    monkeypatch.setattr(main, "connect_stock_db", lambda *a, **k: connect())
    out = main._calc_ttm_fundamentals(CODE)
    assert out["net_income"] is None and out["report_basis"] == "CFS"


def test_main_cashflow_table_period_fallback_and_explicit_ofs(db, monkeypatch):
    anchor, connect = db
    # KRW values: get_cashflow_table reports 억원 (value / 1e8, 0 decimals).
    cf(anchor, CODE, 2024, 0, True, "CFS", operating_cf=1e8, capex=0.1e8, cash_end=0.5e8)
    cf(anchor, CODE, 2024, 0, True, "OFS", operating_cf=2e8, capex=0.2e8, cash_end=0.6e8)
    cf(anchor, CODE, 2023, 0, True, "OFS", operating_cf=2.6e8, capex=0.7e8, cash_end=0.9e8)
    anchor.commit()
    main = _import_main(monkeypatch)
    monkeypatch.setattr(main, "connect_primary_db", lambda *a, **k: connect())
    rows = main.get_cashflow_table(CODE, type="annual", db=None)
    by_year = {r["period"]: r for r in rows}
    assert by_year["2024년"]["operating_cf"] == 1.0   # CFS (억원)
    assert by_year["2023년"]["operating_cf"] == 3.0   # CFS absent -> OFS
    assert by_year["2023년"]["capex"] == 1.0
    assert by_year["2023년"]["cash_end"] == 1.0
    ofs = main.get_cashflow_table(CODE, type="annual", report_type="OFS", db=None)
    assert {r["period"]: r["operating_cf"] for r in ofs}["2024년"] == 2.0


def test_main_financial_table_route_uses_processor_period_fallback(db, monkeypatch):
    anchor, _ = db
    engine = create_engine("sqlite:///:memory:")
    models.FinancialData.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    session.add(models.FinancialData(stock_code="RX", year=2024, quarter=0, is_annual=True,
                                     report_type="CFS", revenue=100e8, operating_profit=10e8,
                                     net_income=5e8, total_assets=1e11, total_equity=5e10))
    session.add(models.FinancialData(stock_code="RX", year=2024, quarter=0, is_annual=True,
                                     report_type="OFS", revenue=200e8, operating_profit=20e8,
                                     net_income=10e8, total_assets=2e11, total_equity=1e11))
    session.commit()

    class Fake:
        def execute(self, sql, params=()):
            class R:
                def fetchone(self_inner): return None
            return R()
        def close(self): pass

    monkeypatch.setattr(db_compat, "connect_primary_db", lambda *a, **k: Fake())
    main = _import_main(monkeypatch)
    from fastapi import Response
    response = Response()
    rows = main.get_financial_table("RX", response, type="annual", report_type="CFS", db=session)
    assert rows and rows[0]["revenue"] == 100.0
    assert response.headers["X-Report-Type-Used"] == "CFS"
    response2 = Response()
    rows2 = main.get_financial_table("RX", response2, type="annual", report_type="OFS", db=session)
    assert rows2 and rows2[0]["revenue"] == 200.0
    assert response2.headers["X-Report-Type-Used"] == "OFS"


def test_main_stock_fundamentals_card_is_period_level_not_series_level(db, monkeypatch):
    """The dashboard card must not let an old CFS year hide a newer OFS-only year."""
    anchor, connect = db
    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.execute(models.FinancialData.__table__.insert(), [
        dict(stock_code="FUND", year=2023, quarter=0, is_annual=True, report_type="CFS",
             revenue=100e8, operating_profit=10e8, net_income=5e8, eps=100, bps=1000),
        dict(stock_code="FUND", year=2024, quarter=0, is_annual=True, report_type="OFS",
             revenue=200e8, operating_profit=20e8, net_income=10e8, eps=200, bps=2000),
    ])
    session.execute(models.PriceHistory.__table__.insert(), [
        dict(stock_code="FUND", date="2024-06-01", close=10000.0, open=10000.0,
             high=10000.0, low=10000.0, volume=1000.0),
    ])
    session.execute(text("CREATE TABLE stock_collection_config "
                         "(stock_code TEXT, config_key TEXT, config_value TEXT)"))
    session.commit()

    main = _import_main(monkeypatch)
    monkeypatch.setattr(main, "connect_primary_db", lambda *a, **k: connect())
    monkeypatch.setattr(main, "connect_stock_db", lambda *a, **k: connect())
    monkeypatch.setattr(main, "_get_cached_valuation", lambda *a, **k: {})
    monkeypatch.setattr(main, "_calc_ttm_fundamentals", lambda *a, **k: {"available": False})
    monkeypatch.setattr(main, "_load_latest_forward_estimate", lambda *a, **k: {})
    monkeypatch.setattr(main, "_calc_vol_momentum", lambda *a, **k: {})
    monkeypatch.setattr(main, "_load_shareholder_profile", lambda *a, **k: {})

    out = main.get_stock_fundamentals("FUND", db=session)
    assert out["revenue"] == pytest.approx(200e8)   # 2024 OFS (no CFS for 2024)

    session.add(models.FinancialData(stock_code="FUND", year=2024, quarter=0, is_annual=True,
                                     report_type="CFS", revenue=300e8, operating_profit=30e8,
                                     net_income=15e8, eps=300, bps=3000))
    session.commit()
    out = main.get_stock_fundamentals("FUND", db=session)
    assert out["revenue"] == pytest.approx(300e8)   # both present -> CFS wins

    session.execute(text("UPDATE financial_data SET revenue=NULL "
                         "WHERE stock_code='FUND' AND year=2024 AND report_type='CFS'"))
    session.commit()
    out = main.get_stock_fundamentals("FUND", db=session)
    assert out["revenue"] is None                   # present CFS row with NULL field


# ═════════════════════════════ routes/dart_excel.py ════════════════════════
def test_dart_excel_collect_from_db_prefers_cfs_and_falls_back(db, monkeypatch):
    anchor, connect = db
    fin(anchor, CODE, 2024, 0, True, "CFS", revenue=1e11, operating_profit=1e10, net_income=5e9,
        total_assets=2e11, total_equity=1e11)
    fin(anchor, CODE, 2024, 0, True, "OFS", revenue=2e11, operating_profit=2e10, net_income=1e10,
        total_assets=3e11, total_equity=2e11)
    fin(anchor, CODE, 2023, 0, True, "OFS", revenue=1.5e11, operating_profit=1e10, net_income=5e9,
        total_assets=2.5e11, total_equity=1.5e11)
    cf(anchor, CODE, 2024, 0, True, "CFS", operating_cf=9e9, investing_cf=-1e9, financing_cf=0, capex=2e9)
    anchor.commit()
    import routes.dart_excel as de
    monkeypatch.setattr(de, "connect_primary_db", lambda *a, **k: connect())
    out = de._collect_from_db(CODE, [2024, 2023])
    assert out["annual"][2024]["매출액"] == int(1e11)      # CFS
    assert out["annual"][2023]["매출액"] == int(1.5e11)    # OFS fallback
    assert out["cf"][(2024, "11011")]["영업활동CF"] == 9_000_000_000


def test_dart_excel_missing_cfs_field_and_configured_ofs(db, monkeypatch):
    anchor, connect = db
    fin(anchor, CODE, 2024, 0, True, "CFS", revenue=None, operating_profit=1e10,
        net_income=5e9, total_assets=2e11, total_equity=1e11)
    fin(anchor, CODE, 2024, 0, True, "OFS", revenue=2e11, operating_profit=2e10,
        net_income=1e10, total_assets=3e11, total_equity=2e11)
    anchor.commit()
    import routes.dart_excel as de
    monkeypatch.setattr(de, "connect_primary_db", lambda *a, **k: connect())
    out = de._collect_from_db(CODE, [2024, 2022])
    # The CFS row exists but its revenue is NULL: do not borrow the OFS value.
    assert 2024 not in out["annual"] and 2022 not in out["annual"]
    anchor.execute("INSERT INTO stock_collection_config VALUES(?,?,?)",
                   (CODE, "preferred_report_type", "OFS"))
    anchor.commit()
    out = de._collect_from_db(CODE, [2024])
    assert out["annual"][2024]["매출액"] == int(2e11)


def test_dart_excel_verify_data_compares_sources_within_one_basis(db, monkeypatch):
    """CFS and OFS in one year are two bases, not two conflicting data sources."""
    anchor, connect = db
    fin(anchor, CODE, 2024, 0, True, "CFS", revenue=1e11, operating_profit=1e10,
        net_income=5e9, total_assets=2e11, total_equity=1e11, data_source="dart")
    fin(anchor, CODE, 2024, 0, True, "OFS", revenue=3e11, operating_profit=2e10,
        net_income=1e10, total_assets=2e11, total_equity=1e11, data_source="fnguide")
    anchor.commit()
    import routes.dart_excel as de
    monkeypatch.setattr(de, "connect_primary_db", lambda *a, **k: connect())
    monkeypatch.setattr(de, "get_stock_info", lambda *a, **k: {"stock_name": "테스트"})
    monkeypatch.setattr(de, "_load_corp_code", lambda *a, **k: None)
    out = de.verify_data(CODE, year=2024)
    # Only the CFS row is compared; the OFS value must not masquerade as a second source.
    assert len(out["db_sources"]) == 1
    assert out["db_sources"][0]["매출액"] == 1000
    assert out["source_consistency"] == "N/A"

    anchor.execute("DELETE FROM financial_data WHERE report_type='CFS'")
    anchor.commit()
    out = de.verify_data(CODE, year=2024)
    assert len(out["db_sources"]) == 1
    assert out["db_sources"][0]["매출액"] == 3000


# ═════════════════════════════ routes/market_radar.py ══════════════════════
def test_market_radar_history_prefers_cfs_and_falls_back(db, monkeypatch):
    anchor, connect = db
    fin(anchor, CODE, 2024, 0, True, "CFS", revenue=1e11, operating_profit=1e10, net_income=5e9, eps=100)
    fin(anchor, CODE, 2024, 0, True, "OFS", revenue=2e11, operating_profit=2e10, net_income=1e10, eps=200)
    fin(anchor, CODE, 2023, 0, True, "OFS", revenue=1.5e11, operating_profit=1e10, net_income=5e9, eps=50)
    cf(anchor, CODE, 2024, 0, True, "CFS", operating_cf=1e10, capex=1e9, depreciation=5e8)
    anchor.commit()
    import routes.market_radar as mr
    monkeypatch.setattr(mr, "_db", lambda *a, **k: connect())
    out = mr.get_semiconductor_financial_history(stock_code=CODE)
    assert out["ok"] is True
    annual = {r["year"]: r for r in out["annual"]}
    assert annual[2024]["revenue"] == 1000
    assert annual[2023]["revenue"] == 1500


# ═════════════════════════════ routes/sector_rotation.py ═══════════════════
def test_sector_rotation_earnings_yoy_uses_period_preference(db):
    anchor, _ = db
    fin(anchor, CODE, 2024, 2, False, "CFS", revenue=1e11, operating_profit=120e8)
    fin(anchor, CODE, 2023, 2, False, "CFS", revenue=1e11, operating_profit=100e8)
    fin(anchor, CODE, 2024, 2, False, "OFS", revenue=1e11, operating_profit=200e8)
    fin(anchor, CODE, 2023, 2, False, "OFS", revenue=1e11, operating_profit=100e8)
    anchor.commit()
    import routes.sector_rotation as sr
    assert sr._get_sector_earnings_yoy(anchor, [CODE], "2024-08-20") == pytest.approx(20.0)
    anchor.execute("DELETE FROM financial_data WHERE report_type='CFS'")
    anchor.commit()
    assert sr._get_sector_earnings_yoy(anchor, [CODE], "2024-08-20") == pytest.approx(100.0)


# ═════════════════════════════ routes/tenbagger.py ═════════════════════════
def test_tenbagger_quarterly_readers_prefer_cfs_and_fall_back(db):
    anchor, _ = db
    for q in (1, 2):
        fin(anchor, CODE, 2024, q, False, "CFS", revenue=100.0 * q, operating_profit=10.0, net_income=5.0)
        fin(anchor, CODE, 2024, q, False, "OFS", revenue=200.0 * q, operating_profit=20.0, net_income=10.0)
    fin(anchor, CODE, 2023, 1, False, "OFS", revenue=50.0, operating_profit=5.0, net_income=2.0)
    anchor.commit()
    import routes.tenbagger as tb
    rows = tb._load_quarterly_rows_for_codes(anchor, [CODE])[CODE]
    by_period = {(r["year"], r["quarter"]): r for r in rows}
    assert by_period[(2024, 1)]["revenue"] == 100.0
    assert by_period[(2024, 1)]["net_income"] == 5.0
    assert by_period[(2023, 1)]["revenue"] == 50.0
    allrows = tb._quarterly_rows(anchor)[CODE]
    assert {(r["year"], r["quarter"]): r["revenue"] for r in allrows}[(2024, 2)] == 200.0


# ═════════════════════════════ routes/cherry_screener.py ═══════════════════
def test_cherry_screener_panel_and_recent_financials(db):
    anchor, _ = db
    fin(anchor, CODE, 2024, 1, False, "CFS", revenue=100.0, operating_profit=10.0, net_income=5.0, cash=50.0)
    fin(anchor, CODE, 2024, 1, False, "OFS", revenue=200.0, operating_profit=20.0, net_income=10.0, cash=60.0)
    fin(anchor, CODE, 2023, 1, False, "OFS", revenue=80.0, operating_profit=8.0, net_income=4.0, cash=40.0)
    anchor.execute("INSERT INTO stock_collection_config VALUES(?,?,?)", (CODE, "preferred_report_type", "OFS"))
    anchor.commit()
    import routes.cherry_screener as cs
    panel, overrides = cs._build_quarterly_panel(anchor)
    rows = {r[0]: r for r in panel[CODE]}
    assert rows[2024][2] == 10.0   # NI follows authoritative OFS
    assert rows[2024][3] == 100.0  # revenue intentionally CFS-first
    assert rows[2023][2] == 4.0
    recent = cs._load_recent_financials(anchor, CODE)
    assert recent[0]["year"] == 2024 and recent[0]["quarter"] == 1
    # Fixture values are already 억원-scale (< 1e6), so _safe_eok leaves them as-is;
    # 10.0 vs the CFS 5.0 proves the authoritative OFS row was used.
    assert recent[0]["report_basis"] == "OFS" and recent[0]["net_income_억"] == 10.0


def test_cherry_screener_missing_cfs_field_does_not_borrow_ofs(db):
    anchor, _ = db
    fin(anchor, CODE, 2024, 1, False, "CFS", revenue=100.0, operating_profit=10.0, net_income=None)
    fin(anchor, CODE, 2024, 1, False, "OFS", revenue=200.0, operating_profit=20.0, net_income=10.0)
    anchor.commit()
    import routes.cherry_screener as cs
    panel, _ = cs._build_quarterly_panel(anchor)
    assert panel[CODE][0][3] == 100.0  # revenue CFS present
    recent = cs._load_recent_financials(anchor, CODE)
    assert recent[0]["report_basis"] == "CFS" and recent[0]["net_income_억"] is None


# ═════════════════════════════ routes/company_intelligence.py ══════════════
def test_company_intelligence_snapshot_prefers_cfs_and_falls_back(db):
    anchor, _ = db
    fin(anchor, CODE, 2024, 2, False, "CFS", revenue=100.0, operating_profit=10.0, net_income=5.0)
    fin(anchor, CODE, 2024, 2, False, "OFS", revenue=200.0, operating_profit=20.0, net_income=10.0)
    fin(anchor, CODE, 2023, 2, False, "OFS", revenue=150.0, operating_profit=15.0, net_income=7.0)
    anchor.commit()
    import routes.company_intelligence as ci
    snap = ci._load_recent_financial_snapshot(anchor, CODE)
    # Fixture values are 억원-scale; the CFS row (100/5) must win over OFS (200/10).
    assert snap["report_basis"] == "CFS" and snap["revenue_억"] == 100.0
    anchor.execute("DELETE FROM financial_data WHERE report_type='CFS'")
    anchor.commit()
    snap = ci._load_recent_financial_snapshot(anchor, CODE)
    assert snap["report_basis"] == "OFS" and snap["net_income_억"] == 10.0


# ═════════════════════════════ tenbagger_engine.py ═════════════════════════
def test_tenbagger_engine_financials_and_consecutive_quarters(db):
    anchor, _ = db
    for y, rt, rev in ((2024, "CFS", 1200.0), (2023, "CFS", 1000.0)):
        fin(anchor, CODE, y, 4, True, rt, revenue=rev, operating_profit=rev / 10,
            net_income=rev / 20, total_equity=5000.0, total_assets=10000.0, eps=10.0)
    fin(anchor, CODE, 2024, 1, False, "CFS", revenue=300.0, operating_profit=30.0, net_income=15.0)
    fin(anchor, CODE, 2023, 4, False, "CFS", revenue=280.0, operating_profit=28.0, net_income=14.0)
    cf(anchor, CODE, 2024, 1, False, "CFS", operating_cf_q=50.0, capex_q=5.0)
    fin(anchor, CODE, 2023, 4, True, "OFS", revenue=100.0, operating_profit=10.0,
        net_income=5.0, total_equity=1000.0, total_assets=2000.0, eps=1.0)
    anchor.commit()
    import tenbagger_engine as te
    out = te._fetch_financials(anchor, CODE)
    assert out["report_basis"] == "CFS"
    assert out["latest_revenue"] == 1200.0 and out["latest_q_operating_cf"] == 50.0
    pair = te._last_two_consecutive_quarters(anchor, "financial_data", CODE, "revenue")
    assert pair == (300.0, 280.0)

    fin(anchor, CODE, 2024, 4, True, "OFS", revenue=1100.0, operating_profit=110.0,
        net_income=55.0, total_equity=5000.0, total_assets=10000.0, eps=10.0)
    anchor.execute("DELETE FROM financial_data WHERE report_type='CFS'")
    anchor.execute("DELETE FROM cash_flow_data WHERE report_type='CFS'")
    anchor.commit()
    out = te._fetch_financials(anchor, CODE)
    assert out["report_basis"] == "OFS" and out["latest_revenue"] == 1100.0


# ═════════════════════════════ signal_engine.py ════════════════════════════
def test_signal_engine_financial_quality_and_graham(db):
    anchor, _ = db
    add_quarters(anchor, CODE, "CFS", rev_base=100.0, eps=10.0, bps=100.0, net_income=10.0)
    add_quarters(anchor, CODE, "OFS", rev_base=200.0, eps=20.0, bps=200.0, net_income=20.0)
    # The 5-quarter pivot needs one older quarter; it must not change rev0.
    for rt in ("CFS", "OFS"):
        fin(anchor, CODE, 2022, 4, False, rt, revenue=50.0, operating_profit=5.0,
            net_income=5.0, eps=5.0, bps=100.0, roe=1.0)
    anchor.commit()
    import signal_engine as se
    sig, value, _ = se._calc_financial(anchor, {}, CODE)
    assert sig in {"green", "yellow", "red"} and value is not None
    quality = se._calc_earnings_quality(anchor, CODE)
    assert isinstance(quality, tuple) and len(quality) == 2
    graham = se._get_graham_data(anchor, CODE)
    assert graham["eps"] == 100.0 and graham["bps"] == 100.0

    pivot = se._load_quarterly_pl_pivot(anchor, require_revenue=True)
    row = next(r for r in pivot if r["stock_code"] == CODE)
    assert row["rev0"] == 400.0  # CFS 2023Q4

    anchor.execute("DELETE FROM financial_data WHERE report_type='CFS'")
    anchor.commit()
    graham = se._get_graham_data(anchor, CODE)
    assert graham["eps"] == 200.0 and graham["bps"] == 200.0


def test_signal_engine_missing_cfs_field_stays_missing(db):
    anchor, _ = db
    add_quarters(anchor, CODE, "CFS", eps=None, bps=None, net_income=None)
    add_quarters(anchor, CODE, "OFS", eps=20.0, bps=200.0, net_income=20.0)
    anchor.commit()
    import signal_engine as se
    assert se._get_graham_data(anchor, CODE) == {}


def test_single_quarter_series_returns_no_consecutive_pair(db):
    """One visible period is not a pair: both engines must return None, not IndexError."""
    anchor, _ = db
    fin(anchor, CODE2, 2024, 3, False, "OFS", revenue=70.0, operating_profit=7.0, net_income=3.0)
    anchor.commit()
    import signal_engine as se
    import tenbagger_engine as te
    assert te._last_two_consecutive_quarters(anchor, "financial_data", CODE2, "revenue") is None
    assert se._last_two_consecutive_q(anchor, "financial_data", CODE2, "revenue") is None


# ═════════════════════════════ backtest_common.py ══════════════════════════
def test_backtest_common_as_of_prefers_cfs_per_period():
    import backtest_common as bc
    cfs = (2024, 4, 100.0, 10.0, 1.0, 100.0, 500.0, 5.0, 1.0, True, "2025-03-31", "", "CFS")
    ofs = (2024, 4, 200.0, 20.0, 2.0, 200.0, 600.0, 10.0, 2.0, True, "2025-03-31", "", "OFS")
    assert bc._get_financial_as_of([ofs, cfs], "2025-04-01") == cfs
    only_ofs = [ofs]
    assert bc._get_financial_as_of(only_ofs, "2025-04-01") == ofs
    # PIT rows: a CFS row must win when both bases are visible for the period.
    pit_cfs = tuple(list(cfs) + ["2025-03-30", "2025-04-30", "rev1", "2025-03-31", "2025-04-29"])
    pit_ofs = tuple(list(ofs) + ["2025-03-30", "2025-04-30", "rev1", "2025-03-31", "2025-04-29"])
    assert bc._get_financial_as_of([pit_ofs, pit_cfs], "2025-05-05") == pit_cfs


def test_backtest_common_company_revenue_maps(db, monkeypatch):
    anchor, connect = db
    fin(anchor, CODE, 2024, 4, True, "CFS", revenue=100.0)
    fin(anchor, CODE, 2024, 4, True, "OFS", revenue=200.0)
    fin(anchor, CODE, 2023, 4, True, "OFS", revenue=80.0)
    fin(anchor, CODE, 2024, 1, False, "CFS", revenue=25.0)
    fin(anchor, CODE, 2024, 1, False, "OFS", revenue=50.0)
    fin(anchor, CODE, 2023, 1, False, "CFS", revenue=20.0)
    anchor.commit()
    import backtest_common as bc
    monkeypatch.setattr(bc, "connect_primary_db", lambda *a, **k: connect())
    assert bc._load_company_revenue_map([CODE])[CODE] == 100.0
    yoy = bc._load_company_quarterly_revenue_yoy([CODE])[CODE]
    # This helper returns a fraction (its consumer only uses Pearson correlation):
    # CFS 25 vs CFS 2023Q1 20 => 0.25; an OFS row (50) would yield 1.5.
    assert yoy["2024-03"] == pytest.approx(0.25)


# ═════════════════════════════ scripts/ops/qa_report.py ════════════════════
def test_qa_report_completeness_uses_one_preferred_row_per_period(db):
    anchor, _ = db
    fin(anchor, CODE, 2024, 0, True, "CFS", revenue=100.0, operating_profit=10.0,
        net_income=5.0, total_assets=1000.0, total_equity=500.0)
    fin(anchor, CODE, 2024, 0, True, "OFS", revenue=None, operating_profit=None,
        net_income=None, total_assets=None, total_equity=None)
    anchor.commit()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "ops"))
    import qa_report
    out = qa_report.check_completeness(anchor)
    detail = {r["year"]: r for r in out["C1_fin_completeness"]["detail"]}
    assert detail[2024]["total"] == 1 and detail[2024]["revenue"] == 100.0


# ═════════════════════════════ scripts/ops/data_integrity_check.py ═════════
def test_data_integrity_check_i2_uses_preferred_basis(db):
    anchor, _ = db
    fin(anchor, CODE, 2024, 0, True, "CFS", revenue=1e11, operating_profit=1.2e11,
        net_income=5e9, total_assets=2e11, total_equity=1e11, data_source="dart")
    fin(anchor, CODE, 2024, 0, True, "OFS", revenue=3e11, operating_profit=1e11,
        net_income=5e9, total_assets=3e11, total_equity=1e11, data_source="dart")
    fin(anchor, CODE2, 2024, 0, True, "OFS", revenue=1e11, operating_profit=1.2e11,
        net_income=5e9, total_assets=2e11, total_equity=1e11, data_source="dart")
    anchor.commit()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "ops"))
    import data_integrity_check as dic
    out = dic.run_all(anchor)
    assert out["I2_op_gt_rev"]["count"] == 2


# ═════════════════════════════ scripts/ops/legacy_dart_recollect.py ════════
def test_legacy_recollect_get_annual_revenue_respects_explicit_basis(db):
    anchor, _ = db
    fin(anchor, CODE, 2024, 4, True, "CFS", revenue=100.0)
    fin(anchor, CODE, 2024, 4, True, "OFS", revenue=200.0)
    anchor.commit()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "ops"))
    import legacy_dart_recollect as ldr
    assert ldr.get_annual_revenue(anchor, CODE, 2024, "CFS") == 100.0
    assert ldr.get_annual_revenue(anchor, CODE, 2024, "OFS") == 200.0


# ═════════════════════════════ scripts/ops/repair_integrity_findings_20260727.py
def test_repair_count_issues_targets_cfs_only(db):
    anchor, _ = db
    fin(anchor, CODE, 2024, 4, True, "CFS", revenue=1e9)
    fin(anchor, CODE, 2024, 1, False, "CFS", revenue=1e9)
    fin(anchor, CODE2, 2024, 4, True, "OFS", revenue=1e9)
    fin(anchor, CODE2, 2024, 1, False, "OFS", revenue=1e9)
    anchor.commit()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "ops"))
    import repair_integrity_findings_20260727 as rep
    counts = rep.count_issues(anchor)
    assert counts["quarter_revenue_near_annual"] == 1


# ═════════════════════════════ scripts/ops/check_financial_anomalies_daily.py
def test_daily_anomaly_script_reports_cfs_ofs_1000x(db, monkeypatch):
    anchor, _ = db
    fin(anchor, CODE, 2024, 0, True, "CFS", total_assets=1e12)
    fin(anchor, CODE, 2024, 0, True, "OFS", total_assets=1e9)
    anchor.commit()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "ops"))
    import check_financial_anomalies_daily as cad

    class _Empty:
        def fetchall(self): return []
        def fetchone(self): return None

    class _Wrapper:
        def execute(self, sql, params=()):
            if "percentile_cont" in sql:   # Postgres-only aggregate; skip in SQLite test
                return _Empty()
            return anchor.execute(sql, params)
        def commit(self): return anchor.commit()
        def executemany(self, sql, seq): return anchor.executemany(sql, seq)
        def close(self): pass

    monkeypatch.setattr(cad, "connect_primary_db", lambda *a, **k: _Wrapper())
    monkeypatch.setattr(cad.fp, "fiscal_month_map", lambda conn: {})
    monkeypatch.setattr(cad.fp, "is_reit", lambda code, conn: False)
    monkeypatch.setattr(cad.fp, "period_end", lambda code, y, q, conn: "2000-01")
    out_dir = Path("/Volumes/Realtek_NVME/stock_dashboard/codex_tmp/a6_ofs_test_outputs")
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cad, "OUT", out_dir)
    try:
        cad.main()
    finally:
        for p in out_dir.glob("*.json"):
            p.unlink()
    rows = anchor.execute("SELECT check_name, stock_code FROM data_anomaly_daily").fetchall()
    assert any(r[0] == "cfs_ofs_1000x" and r[1] == CODE for r in rows)
