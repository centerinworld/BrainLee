from __future__ import annotations

import sqlite3

from collectors.dart_insider_collector import _select_major_holder_codes
from collectors.kiwoom_margin_collector import _select_margin_codes


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE stock_universe(
            stock_code TEXT, market TEXT, stock_type TEXT,
            kind_stkcert_nm TEXT, market_cap REAL
        );
        CREATE TABLE margin_balance_daily(stock_code TEXT, dt TEXT);
        CREATE TABLE kiwoom_margin_daily(stock_code TEXT, base_date TEXT);
        CREATE TABLE kiwoom_credit_balance(stock_code TEXT, dt TEXT);
        CREATE TABLE watchlist(stock_code TEXT);
        CREATE TABLE portfolio(stock_code TEXT);
        CREATE TABLE buy_candidates(stock_code TEXT);
        CREATE TABLE stock_page_views(stock_code TEXT, last_viewed_at TEXT);
        CREATE TABLE dart_major_holders(stock_code TEXT, rcept_dt TEXT);
        """
    )
    return conn


def test_credit_rotation_includes_null_typed_common_stocks_and_prioritizes_watchlist():
    conn = _db()
    conn.executemany(
        "INSERT INTO stock_universe VALUES (?,?,?,?,?)",
        [
            ("000150", "KOSPI", None, None, 900),
            ("000050", "KOSPI", "보통주", "보통주", 100),
            ("000055", "KOSPI", "우선주", "구형우선주", 500),
        ],
    )
    conn.execute("INSERT INTO watchlist VALUES ('000150')")

    selected = _select_margin_codes(conn, 2)

    assert selected == ["000150", "000050"]
    assert "000055" not in selected


def test_credit_rotation_prioritizes_stale_172670_for_refresh():
    conn = _db()
    conn.execute("INSERT INTO stock_universe VALUES (?,?,?,?,?)", ("172670", "KOSDAQ", "보통주", "보통주", 500))
    conn.execute("INSERT INTO kiwoom_credit_balance VALUES (?,?)", ("172670", "20260619"))
    assert _select_margin_codes(conn, 10)[0] == "172670"


def test_major_holder_rotation_puts_stale_and_priority_codes_before_fresh_prefix():
    conn = _db()
    conn.executemany(
        "INSERT INTO stock_universe VALUES (?,?,?,?,?)",
        [
            ("000010", "KOSPI", "보통주", "보통주", 1000),
            ("000050", "KOSPI", "보통주", "보통주", 100),
            ("000150", "KOSPI", "보통주", "보통주", 50),
        ],
    )
    conn.executemany(
        "INSERT INTO dart_major_holders VALUES (?,?)",
        [("000010", "20261127"), ("000050", "20260831")],
    )
    conn.execute("INSERT INTO watchlist VALUES ('000150')")

    selected = _select_major_holder_codes(
        conn, {"000010": "c10", "000050": "c50", "000150": "c150"}, 3
    )

    assert selected == ["000150", "000050", "000010"]



def test_credit_rotation_orders_by_collection_time_not_zero_balance_dt():
    conn = _db()
    conn.execute("DROP TABLE kiwoom_credit_balance")
    conn.execute("CREATE TABLE kiwoom_credit_balance(stock_code TEXT, dt TEXT, updated_at TEXT)")
    conn.executemany(
        "INSERT INTO stock_universe VALUES (?,?,?,?,?)",
        [("000430", "KOSPI", "보통주", "보통주", 100), ("000270", "KOSPI", "보통주", "보통주", 900)],
    )
    # 000430: zero balance since 10-07 but collected yesterday.
    # 000270: active, latest dt 11-20 but last collected 11-21.
    conn.executemany(
        "INSERT INTO kiwoom_credit_balance VALUES (?,?,?)",
        [("000430", "20261007", "2026-12-01 18:45:13+09"), ("000270", "20261120", "2026-11-21 18:45:00")],
    )
    assert _select_margin_codes(conn, 10)[0] == "000270"


def test_credit_rotation_includes_watched_preferred_share():
    conn = _db()
    conn.executemany(
        "INSERT INTO stock_universe VALUES (?,?,?,?,?)",
        [("004360", "KOSPI", "보통주", "보통주", 100), ("004365", "KOSPI", "우선주", "구형우선주", 10)],
    )
    conn.execute("INSERT INTO watchlist VALUES ('004365')")
    selected = _select_margin_codes(conn, 10)
    assert selected[0] == "004365"


def test_credit_rotation_falls_back_to_dt_when_collection_time_is_null():
    conn = _db()
    conn.execute("DROP TABLE kiwoom_credit_balance")
    conn.execute("CREATE TABLE kiwoom_credit_balance(stock_code TEXT, dt TEXT, updated_at TEXT)")
    conn.executemany(
        "INSERT INTO stock_universe VALUES (?,?,?,?,?)",
        [("000430", "KOSPI", "보통주", "보통주", 100), ("000270", "KOSPI", "보통주", "보통주", 900)],
    )
    conn.executemany(
        "INSERT INTO kiwoom_credit_balance VALUES (?,?,?)",
        [("000430", "20261007", None), ("000270", "20261120", "2026-11-21 18:45:00")],
    )
    assert _select_margin_codes(conn, 10)[0] == "000430"
