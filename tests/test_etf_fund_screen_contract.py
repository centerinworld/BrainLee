import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "ETF_check"))
import routes_etf


def _seed_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE etf_inclusion_daily (
          trade_date TEXT, stock_code TEXT, stock_name TEXT, etf_amount REAL,
          current_price REAL, market_cap REAL, mktcap_ratio REAL,
          scope_label TEXT DEFAULT 'K-ETF',
          is_backfilled INTEGER DEFAULT 0
        );
        CREATE TABLE etf_stock_meta (
          stock_code TEXT, stock_name TEXT, market TEXT, secugrp_nm TEXT
        );
        CREATE TABLE price_history (stock_code TEXT, date TEXT, close REAL);
        INSERT INTO etf_stock_meta VALUES ('005930','삼성전자','KOSPI','주권');
        INSERT INTO etf_inclusion_daily VALUES
          ('2026-11-25','005930','삼성전자',12.5,70600,10659420.0,0,'K-ETF',0);
        INSERT INTO price_history VALUES ('005930','2026-11-24',70000);
        """
    )
    conn.commit()
    conn.close()


def test_tab4_uses_price_history_and_integer_market_cap(tmp_path, monkeypatch):
    db = tmp_path / "etf.sqlite"
    _seed_db(db)
    def connect():
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        return conn
    monkeypatch.setitem(routes_etf.get_tab4.__globals__, "get_db_connection", connect)
    monkeypatch.setitem(routes_etf.get_tab4.__globals__, "get_available_dates", lambda conn: ["2026-11-25"])

    result = routes_etf.get_tab4()
    row = result["top"][0]

    assert row["price_change_pct"] == 0.8571
    # Production stores market_cap in 억원: close(70,600) × shares(15.098bn)
    # ÷ 100,000,000 = 10,659,420억원, not won or 조원.
    shares_issued = 15_098_328_612
    assert row["market_cap"] == round(70600 * shares_issued / 100_000_000)
    assert isinstance(row["market_cap"], int)
def test_format_row_market_cap_contract():
    row = routes_etf.format_row({"market_cap": 10692843.574})
    assert row["market_cap"] == 10692844
    assert isinstance(row["market_cap"], int)


def test_known_stock_market_cap_is_integer_억원():
    # Production etf_check.db stores this known-stock value in 억원 (the
    # etf_inclusion_daily schema labels market_cap as 시가총액 (억원)); the
    # API rounds only the display value and does not convert the source unit.
    row = routes_etf.format_row({"stock_code": "005930", "market_cap": 11072851.683552})
    assert row["market_cap"] == 11072852
    assert isinstance(row["market_cap"], int)
