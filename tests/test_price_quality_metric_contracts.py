import sqlite3

from scripts.review.record_price_quality_metric_daily_20261026 import (
    OFFICIAL_COMPARISON_WINDOW_DAYS,
    _official_comparison,
    _d5_codes,
    _recent_official_days,
)


def _db_with_60_official_days():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE stock_price_daily(
        stock_code TEXT, bas_dt TEXT, open_price REAL, high_price REAL,
        low_price REAL, close_price REAL, volume REAL)""")
    conn.execute("""CREATE TABLE price_history(
        stock_code TEXT, date TEXT, open REAL, high REAL,
        low REAL, close REAL, volume REAL)""")
    for i in range(60):
        day = f"2026{(i // 28) + 1:02d}{(i % 28) + 1:02d}"
        conn.execute(
            "INSERT INTO stock_price_daily VALUES(?,?,?,?,?,?,?)",
            ("005930", day, 100, 101, 99, 100, 10),
        )
        if i != 30:
            conn.execute(
                "INSERT INTO price_history VALUES(?,?,?,?,?,?,?)",
                ("005930", f"{day[:4]}-{day[4:6]}-{day[6:8]}", 100, 101, 99, 100, 10),
            )
    return conn


def test_metric_window_is_60_official_days():
    conn = _db_with_60_official_days()
    try:
        assert OFFICIAL_COMPARISON_WINDOW_DAYS == 60
        assert len(_recent_official_days(conn)) == 60
    finally:
        conn.close()


def test_missing_row_30_days_back_is_counted():
    conn = _db_with_60_official_days()
    try:
        days = _recent_official_days(conn)
        missing, mismatches = _official_comparison(conn, {"005930"}, days)
        assert any(row["date"] == "2026-02-03" for row in missing)
        assert mismatches == []
    finally:
        conn.close()


def test_konex_is_outside_price_quality_universe():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE security_master_history(
        stock_code TEXT, security_type TEXT, market TEXT, stock_name TEXT)""")
    conn.execute("CREATE TABLE stock_price_daily(stock_code TEXT, market TEXT)")
    conn.execute("CREATE TABLE stock_universe(stock_code TEXT, market TEXT, stock_type TEXT, stock_name TEXT, listed_date TEXT)")
    conn.executemany(
        "INSERT INTO security_master_history VALUES(?,?,?,?)",
        [("005930", "주권", "KOSPI", "삼성전자"),
         ("224810", "주권", "KONEX", "엄지하우스")],
    )
    conn.execute("INSERT INTO stock_price_daily VALUES(?,?)", ("224810", "KONEX"))
    conn.execute("INSERT INTO stock_universe VALUES(?,?,?,?,?)", ("250030", "KOSDAQ", "보통주", "진코스텍", "2026-10-15"))
    try:
        assert _d5_codes(conn) == {"005930", "250030"}
    finally:
        conn.close()
