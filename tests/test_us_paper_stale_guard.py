"""rc=2 동기화 이후 리밸런싱 안전장치: 가격이 오래된(차단) 종목은 주문 거부, 보유 평가에는 stale 표시."""
import sqlite3

import pytest
from fastapi import HTTPException

import db_utils

# routes.us_virtual_trading opens the stock DB at import time; point it at a throwaway in-memory DB.
_orig = db_utils.connect_stock_db


def _mem(*a, **k):
    m = sqlite3.connect(":memory:")
    m.row_factory = sqlite3.Row
    m.execute("CREATE TABLE us_price_history(ticker TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)")
    return m


db_utils.connect_stock_db = _mem
try:
    from routes import us_virtual_trading as uvt
finally:
    db_utils.connect_stock_db = _orig


def _conn(rows):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE us_price_history(ticker TEXT, date TEXT, close REAL)")
    c.executemany("INSERT INTO us_price_history VALUES(?,?,?)", rows)
    return c


@pytest.mark.parametrize("side", ["buy", "sell"])
def test_stale_ticker_order_rejected(monkeypatch, side):
    c = _conn([("STALE", "2026-11-14", 10.0)])
    monkeypatch.setattr(uvt, "_latest_broad_us_date", lambda conn: "2026-11-20")
    monkeypatch.setattr(uvt, "_signal_snapshot", lambda conn, t: {"market_cap": 5e9, "above_200ma": 1})
    reasons = uvt._risk_check(c, "STALE", side, "2026-11-14", 10.0)
    assert any("가격 데이터 지연" in r for r in reasons)


def test_fresh_ticker_not_flagged(monkeypatch):
    c = _conn([("OK", "2026-11-20", 10.0)])
    monkeypatch.setattr(uvt, "_latest_broad_us_date", lambda conn: "2026-11-20")
    monkeypatch.setattr(uvt, "_signal_snapshot", lambda conn, t: {"market_cap": 5e9, "above_200ma": 1})
    assert uvt._risk_check(c, "OK", "sell", "2026-11-20", 10.0) == []


def test_missing_broad_or_price_date_fails_closed(monkeypatch):
    c = _conn([("X", "2026-11-20", 10.0)])
    monkeypatch.setattr(uvt, "_signal_snapshot", lambda conn, t: {"market_cap": 5e9, "above_200ma": 1})
    monkeypatch.setattr(uvt, "_latest_broad_us_date", lambda conn: None)
    assert uvt._risk_check(c, "X", "sell", "2026-11-20", 10.0)
    monkeypatch.setattr(uvt, "_latest_broad_us_date", lambda conn: "2026-11-20")
    assert uvt._risk_check(c, "X", "sell", None, 10.0)
