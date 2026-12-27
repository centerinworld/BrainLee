import sqlite3
import sys
from datetime import date
import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "etf_status_routes_legacy", ROOT / "ETF_check" / "routes_etf.py"
)
assert _spec and _spec.loader
_routes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_routes)
_completed_kr_trading_days_after = _routes._completed_kr_trading_days_after
_direct_collection_status = _routes._direct_collection_status


PUBLICATION_COLUMNS = (
    "base_date, trade_date, status, universe_count, successful_etf_count, "
    "excepted_etf_count, scale_count, stock_count, positive_stock_count, "
    "price_count, market_cap_count, sample_count, source, details_json, published_at"
)


def _connection_with_stored_input(trade_date: str, status: str = "published"):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE etf_direct_stock_publication (
            base_date TEXT PRIMARY KEY, trade_date TEXT NOT NULL, status TEXT NOT NULL,
            universe_count INTEGER NOT NULL, successful_etf_count INTEGER NOT NULL,
            excepted_etf_count INTEGER NOT NULL, scale_count INTEGER NOT NULL,
            stock_count INTEGER NOT NULL, positive_stock_count INTEGER NOT NULL,
            price_count INTEGER NOT NULL, market_cap_count INTEGER NOT NULL,
            sample_count INTEGER NOT NULL, source TEXT NOT NULL,
            details_json TEXT NOT NULL, published_at TEXT NOT NULL
        );
        CREATE TABLE etf_pdf_full_run (
            run_id INTEGER, base_date TEXT, status TEXT, universe_count INTEGER, success_count INTEGER,
            empty_count INTEGER, error_count INTEGER, is_complete INTEGER, finished_at TEXT
        );
        CREATE TABLE etf_scale_daily (
            base_date TEXT, scale_factor REAL, nav REAL
        );
        """
    )
    conn.execute(
        f"""INSERT INTO etf_direct_stock_publication ({PUBLICATION_COLUMNS})
            VALUES (?, ?, ?, 100, 100, 0, 100, 100, 100, 100, 100, 1,
                    'test', '{{}}', ?)""",
        (trade_date.replace("-", ""), trade_date, status, f"{trade_date} 22:05:00"),
    )
    conn.commit()
    return conn


def test_weekend_does_not_count_as_completed_kr_trading_day():
    assert _completed_kr_trading_days_after(date(2026, 11, 27), date(2026, 11, 29)) == 0
    conn = _connection_with_stored_input("2026-11-27")
    try:
        assert _direct_collection_status(conn, date(2026, 11, 29))["status"] == "healthy"
    finally:
        conn.close()


def test_holiday_gap_counts_only_sessions_after_the_holiday():
    # 2026-10-09 is Hangul Day; 12th and 13th are the first two sessions.
    assert _completed_kr_trading_days_after(date(2026, 10, 8), date(2026, 10, 14)) == 2
    assert _completed_kr_trading_days_after(date(2026, 10, 8), date(2026, 10, 13)) == 1  # today not done
    conn = _connection_with_stored_input("2026-10-08")
    try:
        assert _direct_collection_status(conn, date(2026, 10, 14))["status"] == "healthy"
        assert _direct_collection_status(conn, date(2026, 10, 15))["status"] == "stale"
    finally:
        conn.close()


def test_fresh_publication_is_healthy():
    conn = _connection_with_stored_input("2026-12-04")
    try:
        result = _direct_collection_status(conn, date(2026, 12, 4))
        assert result["status"] == "healthy"
        assert result["completed_trading_days"] == 0
    finally:
        conn.close()


def test_nine_calendar_day_old_publication_is_stale_after_six_sessions():
    conn = _connection_with_stored_input("2026-11-26")
    try:
        result = _direct_collection_status(conn, date(2026, 12, 5))
        assert result["status"] == "stale"
        assert result["publication_trade_date"] == "2026-11-26"
        assert result["completed_trading_days"] == 6
    finally:
        conn.close()
