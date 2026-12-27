"""고객예탁금 추이: 네이버 JSON API 파싱, 빈 결과 비캐시, ECOS 폴백."""
import types

import pytest

from routes import market_indicators as mi


def _content():
    return [
        {"bizdate": "20261118", "customerDeposit": "841849", "creditLoan": "258,612"},
        {"bizdate": "20261117", "customerDeposit": "866229", "creditLoan": "259306"},
        {"bizdate": "bad", "customerDeposit": "1", "creditLoan": "1"},
        {"bizdate": "20261116", "customerDeposit": "x", "creditLoan": "1"},
    ]


def test_parse_naver_trend_deposit():
    rows = mi._parse_naver_trend_deposit(_content())
    assert rows == [
        {"date": "2026-11-18", "customer_deposit_100m": 841849.0, "credit_balance_100m": 258612.0},
        {"date": "2026-11-17", "customer_deposit_100m": 866229.0, "credit_balance_100m": 259306.0},
    ]


def _resp(status, body):
    return types.SimpleNamespace(status_code=status, json=lambda: body)


def test_empty_or_failed_result_is_not_cached(monkeypatch):
    mi._deposit_cache_naver.update(ts=0.0, data=None)
    monkeypatch.setattr(mi.requests, "get", lambda *a, **k: _resp(500, {}))
    p = mi._fetch_market_cash_3y_naver()
    assert p["rows"] == [] and mi._deposit_cache_naver["data"] is None


def test_success_is_cached_and_stops_at_cutoff(monkeypatch):
    mi._deposit_cache_naver.update(ts=0.0, data=None)
    calls = []

    def fake_get(url, params=None, **k):
        calls.append(params["startIdx"])
        return _resp(200, {"content": _content()[:2]})   # dates >= cutoff -> would keep paging until range end
    monkeypatch.setattr(mi.requests, "get", fake_get)
    p = mi._fetch_market_cash_3y_naver()
    assert [r["date"] for r in p["rows"]] == ["2026-11-17", "2026-11-18"]
    assert mi._deposit_cache_naver["data"] is p
    assert len(calls) <= 12


def test_market_cash_falls_back_to_ecos_when_daily_empty(monkeypatch):
    monkeypatch.setattr(mi, "_fetch_market_cash_3y_naver", lambda: {"rows": [], "source": "naver"})
    monkeypatch.setattr(mi, "_fetch_market_cash_3y", lambda: {
        "source": "ecos", "rows": [{"date": "2026-09-01", "customer_deposit_100m": 1.0},
                                    {"date": "2026-10-01", "customer_deposit_100m": 2.0}]})
    out = mi.get_market_cash(days=60)
    assert out["source"] == "ecos" and len(out["rows"]) == 2


def _sum_db():
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.executescript("""
    CREATE TABLE stock_universe(stock_code TEXT, market TEXT, updated_at TEXT);
    CREATE TABLE price_history(id INTEGER PRIMARY KEY, stock_code TEXT, date TEXT,
       inst_net_buy_amt REAL, frn_net_buy_amt REAL, ind_net_buy_amt REAL, inst_net_buy REAL, frn_net_buy REAL);
    INSERT INTO stock_universe VALUES ('A','KOSPI','2026-11-01'),('B','KOSPI','2026-11-01'),('C','KOSDAQ','2026-11-01');
    INSERT INTO price_history(stock_code,date,inst_net_buy_amt,frn_net_buy_amt,ind_net_buy_amt,inst_net_buy,frn_net_buy) VALUES
      ('A','2026-11-20',10000,-5000,-5000,10,-5),
      ('B','2026-11-20',2000,1000,-3000,2,1),
      ('C','2026-11-20',9999,9999,9999,9,9),
      ('A','2026-11-19',777,777,777,7,7);
    """)
    return c


def test_market_investor_totals_sum_by_market_and_day():
    c = _sum_db()
    r = mi._market_investor_totals(c, ("KOSPI", "유가증권", "코스피"), "2026-11-20")
    assert r == {"inst": 120, "frn": -40, "ind": -80}      # (10000+2000)/100 etc., KOSDAQ excluded
    assert mi._market_investor_totals(c, ("KOSPI",), "2026-11-18") is None   # no supply data that day
