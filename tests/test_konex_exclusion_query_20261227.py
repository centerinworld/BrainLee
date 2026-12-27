"""KONEX 이력 종목 제외는 종목마다 시세 전체를 뒤지지 않는다(2026-12-27).

stock_price_daily(945만 행)를 종목별로 되짚는 NOT EXISTS가 180초를 넘겨 KRX 종가 정정과
가격품질지표가 통째로 실패했다. 대상 종목은 예전 조건과 같아야 한다."""
import sqlite3

import pytest

from scripts.review import apply_price_backfill_krx_20261026 as backfill
from scripts.review import record_price_quality_metric_daily_20261026 as metric

MODULES = pytest.mark.parametrize("module", [backfill, metric], ids=["backfill", "metric"])


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE security_master_history(stock_code TEXT, security_type TEXT, market TEXT)")
    conn.execute("CREATE TABLE stock_universe(stock_code TEXT, market TEXT, stock_type TEXT)")
    conn.execute("CREATE TABLE stock_price_daily(stock_code TEXT, market TEXT)")
    conn.execute("CREATE INDEX ix ON stock_price_daily(stock_code)")
    conn.executemany("INSERT INTO security_master_history VALUES(?,?,?)", [
        ("MASTER", "주권", "KOSPI"), ("PREFER", "preferred", None), ("ETFETF", "ETF", "KOSPI"),
        ("KONEXM", "주권", "KONEX"), ("MOVEDM", "주권", "KOSDAQ"),
    ])
    conn.executemany("INSERT INTO stock_universe VALUES(?,?,?)", [
        ("UNIVER", "KOSDAQ", None), ("SPACSP", "KOSDAQ", "스팩"), ("KONEXU", "KONEX", "보통주"),
        ("MOVEDU", "KOSDAQ", "보통주"),
    ])
    conn.executemany("INSERT INTO stock_price_daily VALUES(?,?)", [
        ("MASTER", "KOSPI"), ("UNIVER", None), ("MOVEDM", "KONEX"), ("MOVEDM", "KOSDAQ"),
        ("MOVEDU", "KONEX"), (None, "KONEX"),
    ])
    return conn


@MODULES
def test_codes_that_ever_traded_on_konex_are_excluded(module):
    assert module._d5_codes(_conn()) == {"MASTER", "PREFER", "UNIVER"}


@MODULES
def test_price_table_is_not_searched_once_per_stock(module):
    conn, statements = _conn(), []
    conn.set_trace_callback(statements.append)
    module._d5_codes(conn)
    conn.set_trace_callback(None)
    plans = [str(row[3]) for sql in statements for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
    assert plans
    assert not [step for step in plans if "CORRELATED" in step]
