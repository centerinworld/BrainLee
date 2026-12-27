import sqlite3
import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "routes_etf_tab1_test", ROOT / "ETF_check" / "routes_etf.py"
)
routes_etf = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(routes_etf)


def test_tab1_works_without_primary_price_history_table(monkeypatch, tmp_path):
    db_path = tmp_path / "etf_check.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE etf_inclusion_daily (
            trade_date TEXT, stock_code TEXT, stock_name TEXT,
            etf_amount REAL, current_price REAL, market_cap REAL,
            mktcap_ratio REAL, scope_label TEXT, is_backfilled INTEGER
        );
        CREATE TABLE etf_stock_meta (
            stock_code TEXT PRIMARY KEY, stock_name TEXT,
            market TEXT, secugrp_nm TEXT
        );
        INSERT INTO etf_inclusion_daily VALUES
            ('2026-11-28', '005930', '삼성전자', 123.4, 70000, 1000, 12.3, 'K-ETF', 0);
        INSERT INTO etf_stock_meta VALUES ('005930', '삼성전자', 'KOSPI', '주권');
        """
    )
    conn.commit()
    conn.close()

    def connect():
        result = sqlite3.connect(db_path)
        result.row_factory = sqlite3.Row
        return result

    monkeypatch.setattr(routes_etf, "get_db_connection", connect)
    monkeypatch.setattr(routes_etf, "get_available_dates", lambda _conn: ["2026-11-28"])

    result = routes_etf.get_tab1()

    assert result["date"] == "2026-11-28"
    assert result["kospi"][0]["stock_code"] == "005930"
    assert result["kospi"][0]["price_change_pct"] is None
    assert result["kosdaq"] == []
