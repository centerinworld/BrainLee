"""Regression tests for the shared calendar-weekend write guard (2026-11-16).

The 2026-11-16 failure created weekend-dated rows through two paths that COL1
never covered: the Yahoo macro collector's direct SQL and the collector ->
/api/ingest/market-price -> crud path.  These tests exercise every real INSERT /
UPDATE shape found by grep, the PostgreSQL cursor boundary, the CRUD/route
boundaries and the actual ``DataCollector._collect_macro_yahoo`` dict-row path.
"""
from __future__ import annotations

import sys
from datetime import date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

import weekend_write_guard as wg
from collectors import dram_spot_collector, global_financial_conditions_collector, market_quant_bridge_collector
from collectors import kosis_collector, yahoo_macro_collector
from collectors.macro_price_filter import drop_weekend_macro_rows
from collectors.yahoo_macro_collector import YAHOO_MACRO
from schemas import PriceData, PriceIngest


# ---------------------------------------------------------------------------
# Helper rows / statements
# ---------------------------------------------------------------------------
PRICE_INSERT = """
INSERT INTO price_history
    (stock_code, date, open, high, low, close, volume)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(stock_code, date) DO UPDATE SET close=excluded.close
"""

MACRO_YAHOO_INSERT = """
INSERT INTO global_macro_data (indicator_code, date, value, prev_value, change_pct)
VALUES (?, ?, ?, ?, ?)
ON CONFLICT(indicator_code, date) DO UPDATE SET value=excluded.value
"""

MACRO_WORLD_BANK_INSERT = """
INSERT INTO global_macro_data (indicator_code, date, value)
VALUES (?, ?, ?)
ON CONFLICT(indicator_code, date) DO UPDATE SET value=excluded.value
"""

MACRO_MOF_LITERAL = """
INSERT INTO global_macro_data (indicator_code, date, value, prev_value, change_pct)
VALUES ('JP_FOREIGN_FLOW_USD', ?, ?, ?, ?)
ON CONFLICT(indicator_code, date) DO UPDATE SET value=excluded.value
"""

MACRO_INDIA_LITERAL = """
INSERT INTO global_macro_data (indicator_code, date, value, prev_value, change_pct)
VALUES ('IN_FPI_FLOW_USD', ?, ?, ?, ?)
ON CONFLICT(indicator_code, date) DO UPDATE SET value=excluded.value
"""

KRX_INVESTOR_INSERT = """
INSERT INTO price_history
(stock_code, date, open, high, low, close, volume,
 inst_net_buy_amt, frn_net_buy_amt, ind_net_buy_amt,
 inst_net_buy, frn_net_buy, ind_net_buy)
VALUES (%s, %s, 0, 0, 0, 0, 0, %s, %s, %s, %s, %s, %s)
"""


def _price_params(day: str):
    return ("USDKRW=X", day, 1.0, 1.0, 1.0, 1.0, 0.0)


def _macro_params(day: str):
    return ("KR_USD_KRW", day, 1.0, 1.0, 1.0)


# ---------------------------------------------------------------------------
# Guard primitives and every real INSERT shape
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "sql, params, expected",
    [
        (PRICE_INSERT, _price_params("2026-11-13"), True),
        (PRICE_INSERT, _price_params("2026-11-14"), False),
        (PRICE_INSERT, _price_params("2026-11-15"), False),
        (MACRO_YAHOO_INSERT, _macro_params("2026-11-13"), True),
        (MACRO_YAHOO_INSERT, _macro_params("2026-11-15"), False),
        (MACRO_WORLD_BANK_INSERT, ("KR_USD_KRW", "2026-11-15", 1.0), False),
        (MACRO_WORLD_BANK_INSERT, ("CN_GDP_GROWTH_WEO", "2028-12-31", 1.0), True),
        (MACRO_MOF_LITERAL, ("2026-11-15", 1.0, 1.0, 1.0), True),
        (MACRO_INDIA_LITERAL, ("2026-11-15", 1.0, 1.0, 1.0), True),
        (
            KRX_INVESTOR_INSERT,
            ("005930", "2026-11-15", 1, 1, 1, 1, 1, 1),
            False,
        ),
        (
            KRX_INVESTOR_INSERT,
            ("005930", "2026-11-13", 1, 1, 1, 1, 1, 1),
            True,
        ),
    ],
)
def test_every_real_insert_shape_is_classified(sql, params, expected):
    assert wg.guard_sql_write(sql, params) is expected


def test_insert_without_explicit_columns_is_unclassifiable_and_allowed():
    # Physical price_history column order differs from models.py (created_at is
    # before the investor columns), so guessing would corrupt the classification.
    sql = "INSERT INTO price_history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    params = (1, "000000", "2026-11-15", 1, 1, 1, 1, 0, 0, 0)
    assert wg.guard_sql_write(sql, params) is True


def test_leading_comment_does_not_shift_the_guarded_statement():
    sql = "-- writer note\n" + PRICE_INSERT
    assert wg.guard_sql_write(sql, _price_params("2026-11-15")) is False
    assert wg.guard_sql_write(sql, _price_params("2026-11-13")) is True


@pytest.mark.parametrize(
    "sql, params, expected",
    [
        (
            "UPDATE price_history SET open=?, high=?, low=?, close=?, volume=? "
            "WHERE stock_code=? AND date=?",
            (1, 1, 1, 1, 1, "USDKRW=X", "2026-11-15"),
            False,
        ),
        (
            "UPDATE price_history SET open=?, high=?, low=?, close=?, volume=? "
            "WHERE stock_code=? AND date=?",
            (1, 1, 1, 1, 1, "USDKRW=X", "2026-11-13"),
            True,
        ),
        (
            "UPDATE price_history SET inst_net_buy_amt=? WHERE stock_code=? AND substr(date,1,10)=?",
            (1, "005930", "2026-11-14"),
            False,
        ),
        (
            "UPDATE price_history SET open=? WHERE stock_code=? AND date LIKE ?",
            (1, "005930", "2026-11-15%"),
            False,
        ),
        (
            "UPDATE global_macro_data SET value=? WHERE indicator_code=? AND date=?",
            (1, "KR_USD_KRW", "2026-11-15"),
            False,
        ),
        (
            "UPDATE global_macro_data SET value=? WHERE indicator_code=? AND date=?",
            (1, "EU_ECB_RATE", "2026-11-01"),
            True,
        ),
        # By-id updates cannot create a row; they must never be false-blocked.
        ("UPDATE price_history SET close=? WHERE id=?", (1, 123), True),
        # Moving a weekend row onto a weekday is a legitimate repair, not a
        # weekend-row write; the resulting date decides.
        (
            "UPDATE price_history SET date=? WHERE stock_code=? AND date=?",
            ("2026-11-16", "USDKRW=X", "2026-11-15"),
            True,
        ),
        (
            "UPDATE price_history SET date=? WHERE id=?",
            ("2026-11-15", 123),
            False,
        ),
        # Join-based repair statements have no literal date predicate.
        (
            "UPDATE price_history ph SET close=m.close FROM marcap_staging m "
            "WHERE ph.stock_code=m.stock_code AND ph.date=m.date",
            (),
            True,
        ),
    ],
)
def test_real_update_shapes(sql, params, expected):
    assert wg.guard_sql_write(sql, params) is expected


def test_named_parameter_update_and_insert():
    assert (
        wg.guard_sql_write(
            "UPDATE price_history SET close=:c WHERE stock_code=:s AND date=:d",
            {"c": 1, "s": "USDKRW=X", "d": "2026-11-15"},
        )
        is False
    )
    assert (
        wg.guard_sql_write(
            "INSERT INTO price_history(stock_code,date,open,high,low,close,volume,inst_net_buy,frn_net_buy) "
            "VALUES(:s,:d,:o,:h,:l,:c,:v,0,0)",
            {"s": "USDKRW=X", "d": "2026-11-15", "o": 1, "h": 1, "l": 1, "c": 1, "v": 0},
        )
        is False
    )


def test_other_tables_are_untouched():
    assert wg.guard_sql_write(
        "INSERT OR REPLACE INTO us_price_history(ticker, date, close, adj_close) VALUES (?,?,?,?)",
        ("^IXIC", "2026-11-15", 1.0, 1.0),
    )
    assert wg.guard_sql_write(
        "UPDATE sector_index_daily SET close=? WHERE date=?",
        (1.0, "2026-11-15"),
    )


# ---------------------------------------------------------------------------
# PostgreSQL cursor boundary
# ---------------------------------------------------------------------------
class _FakeConn:
    def rollback(self):
        pass


class _FakeRawCursor:
    def __init__(self):
        self.executed = []
        self.many = []
        self.rowcount = 0
        self.description = None
        self.connection = _FakeConn()

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def executemany(self, sql, params):
        self.many.append((sql, list(params)))


def _cursor(monkeypatch):
    import db_compat

    monkeypatch.setattr(db_compat.PostgresCompatCursor, "_insert_target_has_id", lambda self, stmt: False)
    raw = _FakeRawCursor()
    return raw, db_compat.PostgresCompatCursor(raw, {})


def test_cursor_execute_blocks_weekend_insert(monkeypatch):
    raw, cursor = _cursor(monkeypatch)
    cursor.execute(PRICE_INSERT, _price_params("2026-11-15"))
    assert not any("INSERT INTO price_history" in sql for sql, _ in raw.executed)

    cursor.execute(PRICE_INSERT, _price_params("2026-11-13"))
    assert any("INSERT INTO price_history" in sql for sql, _ in raw.executed)


def test_cursor_execute_blocks_weekend_named_insert(monkeypatch):
    raw, cursor = _cursor(monkeypatch)
    cursor.execute(
        "INSERT INTO global_macro_data (indicator_code, date, value) VALUES (:i, :d, :v)",
        {"i": "US_DXY", "d": "2026-11-15", "v": 1.0},
    )
    assert not any("INSERT INTO global_macro_data" in sql for sql, _ in raw.executed)


def test_cursor_executemany_partial_and_all_dropped(monkeypatch):
    raw, cursor = _cursor(monkeypatch)
    cursor.executemany(
        PRICE_INSERT,
        [_price_params("2026-11-13"), _price_params("2026-11-14"), _price_params("2026-11-15")],
    )
    assert len(raw.many) == 1
    assert [row[1] for row in raw.many[0][1]] == ["2026-11-13"]

    raw2, cursor2 = _cursor(monkeypatch)
    cursor2.executemany(PRICE_INSERT, [_price_params("2026-11-14"), _price_params("2026-11-15")])
    assert raw2.many == []
    assert not any("INSERT INTO price_history" in sql for sql, _ in raw2.executed)


def test_cursor_execute_blocks_weekend_update(monkeypatch):
    raw, cursor = _cursor(monkeypatch)
    cursor.execute(
        "UPDATE price_history SET open=?, high=?, low=?, close=?, volume=? "
        "WHERE stock_code=? AND date=?",
        (1, 1, 1, 1, 1, "USDKRW=X", "2026-11-15"),
    )
    assert not any(sql.lstrip().upper().startswith("UPDATE") for sql, _ in raw.executed)


# ---------------------------------------------------------------------------
# CRUD / route / repair boundaries
# ---------------------------------------------------------------------------
class _Result:
    def __init__(self, value=None):
        self.value = value

    def scalar(self):
        return self.value

    def fetchone(self):
        return None


class _FakeSession:
    def __init__(self):
        self.calls = 0

    def execute(self, *args, **kwargs):
        self.calls += 1
        return _Result()

    def commit(self):
        pass


def _row(day: str, close: float = 1.0):
    return PriceData(
        date=datetime.fromisoformat(day), open=close, high=close, low=close,
        close=close, volume=1000.0, inst_net_buy=0.0, frn_net_buy=0.0,
    )


def test_crud_all_weekend_returns_before_gate(monkeypatch):
    import crud
    import price_integrity

    monkeypatch.setattr(price_integrity, "gate_price_batch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("gate called")))
    db = _FakeSession()
    crud.bulk_insert_price_history(
        db, PriceIngest(stock_code="USDKRW=X", prices=[_row("2026-11-14"), _row("2026-11-15")])
    )
    assert db.calls == 0


def test_crud_mixed_batch_filters_weekend_before_gate(monkeypatch):
    import crud
    import price_integrity

    captured = {}

    def fake_gate(conn, code, rows, source, **kwargs):
        captured["rows"] = list(rows)
        return True

    monkeypatch.setattr(price_integrity, "ensure_schema", lambda conn: None)
    monkeypatch.setattr(price_integrity, "gate_price_batch", fake_gate)
    monkeypatch.setattr(crud, "connect_stock_db", lambda **kwargs: SimpleNamespace(close=lambda: None, commit=lambda: None))
    db = _FakeSession()
    crud.bulk_insert_price_history(
        db,
        PriceIngest(
            stock_code="USDKRW=X",
            prices=[_row("2026-11-13", 100.0), _row("2026-11-14", 200.0), _row("2026-11-15", 300.0)],
        ),
    )
    assert [row[0] for row in captured["rows"]] == ["2026-11-13"]


def test_ingest_route_all_weekend_skips_and_does_not_call_crud(monkeypatch):
    from routes import ingest

    monkeypatch.setattr(ingest, "is_kr_trading_day", lambda d: True)
    monkeypatch.setattr(
        ingest.crud, "bulk_insert_price_history",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("crud called")),
    )
    result = ingest.ingest_market_price(
        PriceIngest(stock_code="USDKRW=X", prices=[_row("2026-11-15")]), db=_FakeSession()
    )
    assert result == {"status": "skip", "reason": "calendar_weekend"}


def test_ingest_route_allowlisted_weekend_symbol_is_not_dropped(monkeypatch):
    from routes import ingest

    monkeypatch.setattr(wg, "WEEKEND_TRADING_SYMBOLS", frozenset({"BTC-USD"}))
    monkeypatch.setattr(ingest, "is_kr_trading_day", lambda d: False)
    monkeypatch.setattr(ingest, "filter_plausible_price_rows", lambda code, rows: (rows, 0))
    captured = {}

    def fake_crud(db, price_ingest):
        captured["prices"] = price_ingest.prices

    monkeypatch.setattr(ingest.crud, "bulk_insert_price_history", fake_crud)
    result = ingest.ingest_market_price(
        PriceIngest(stock_code="BTC-USD", prices=[_row("2026-11-15")]), db=_FakeSession()
    )
    assert result == {"status": "success", "count": 1}
    assert [str(p.date)[:10] for p in captured["prices"]] == ["2026-11-15"]


def test_macro_window_repair_returns_calendar_weekend_without_writing():
    import macro_window_repair

    class NoWriteDB:
        def execute(self, *a, **k):
            raise AssertionError("db write attempted")

    result = macro_window_repair.replace_macro_window(
        NoWriteDB(), "USDKRW=X", [_row("2026-11-14"), _row("2026-11-15")]
    )
    assert result["ok"] is False
    assert result["reason"] == "calendar_weekend"
    assert result["weekend_skipped"] == 2


# ---------------------------------------------------------------------------
# Collector paths -- including the round-2 dict-row regression
# ---------------------------------------------------------------------------
def _frame(rows):
    index = pd.DatetimeIndex([pd.Timestamp(day) for day, _ in rows])
    return pd.DataFrame(
        {
            "Open": [close for _, close in rows],
            "High": [close for _, close in rows],
            "Low": [close for _, close in rows],
            "Close": [close for _, close in rows],
            "Volume": [0.0 for _ in rows],
        },
        index=index,
    )


class _Resp:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _collector():
    import data_collector

    collector = object.__new__(data_collector.DataCollector)
    collector.base_url = "http://test"
    return collector


def test_collect_macro_yahoo_dict_rows_filters_weekend(monkeypatch):
    import data_collector
    import macro_data_quality

    collector = _collector()
    posted = {}

    monkeypatch.setattr(macro_data_quality, "filter_plausible_price_rows", lambda symbol, rows: (rows, 0))
    monkeypatch.setattr(data_collector.httpx, "get", lambda *a, **k: _Resp([]))
    monkeypatch.setattr(
        data_collector.yf, "download",
        lambda symbol, period="5d", interval="1d", progress=False, auto_adjust=True: _frame(
            [("2026-11-13", 100.0), ("2026-11-14", 101.0), ("2026-11-15", 102.0)]
        ),
    )

    def fake_post(url, json=None, timeout=None):
        posted["json"] = json
        return _Resp({})

    monkeypatch.setattr(data_collector.httpx, "post", fake_post)
    monkeypatch.setattr(collector, "_macro_prev_close", lambda symbol: None)
    monkeypatch.setattr(collector, "_macro_spike_threshold", lambda symbol: 15.0)

    collector._collect_macro_yahoo("USDKRW=X", "USD/KRW", "2026-11-16")

    # Round-2 regression: this raised "'dict' object has no attribute 'date'".
    assert [p["date"] for p in posted["json"]["prices"]] == ["2026-11-13"]


def test_collect_macro_yahoo_retry_response_filters_weekend(monkeypatch):
    import data_collector
    import macro_data_quality

    collector = _collector()
    posted = {}
    calls = []

    monkeypatch.setattr(macro_data_quality, "filter_plausible_price_rows", lambda symbol, rows: (rows, 0))
    def fake_download(symbol, period="5d", interval="1d", progress=False, auto_adjust=True):
        calls.append(period)
        if period == "10d":
            return _frame([("2026-11-13", 91.0), ("2026-11-14", 400.0)])
        return _frame([("2026-11-13", 100.0), ("2026-11-14", 300.0), ("2026-11-15", 301.0)])

    monkeypatch.setattr(data_collector.httpx, "get", lambda *a, **k: _Resp([]))
    monkeypatch.setattr(data_collector.yf, "download", fake_download)
    monkeypatch.setattr(collector, "_macro_prev_close", lambda symbol: 90.0)
    monkeypatch.setattr(collector, "_macro_spike_threshold", lambda symbol: 5.0)
    monkeypatch.setattr(
        data_collector.httpx, "post",
        lambda url, json=None, timeout=None: posted.update(json=json) or _Resp({}),
    )

    collector._collect_macro_yahoo("USDKRW=X", "USD/KRW", "2026-11-16")

    assert calls == ["60d", "10d"]
    assert [p["date"] for p in posted["json"]["prices"]] == ["2026-11-13"]


def test_yahoo_macro_collector_direct_sql_drops_weekend_keeps_periodic(monkeypatch):
    import collectors.yahoo_macro_collector as yahoo

    executed = []

    class FakeConnection:
        def execute(self, sql, params):
            executed.append((sql, params))
            return SimpleNamespace(rowcount=1)

        def commit(self):
            pass

        def close(self):
            pass

    class FakeTicker:
        def __init__(self, ticker):
            self.ticker = ticker

        def history(self, start=None, interval=None):
            day = "2026-11-15" if self.ticker == "DAILY=X" else "2028-12-31"
            return pd.DataFrame({
                "Date": [pd.Timestamp("2026-11-13"), pd.Timestamp(day)],
                "Close": [1.0, 2.0],
            })

    monkeypatch.setattr(yahoo, "connect_primary_db", lambda *a, **k: FakeConnection())
    monkeypatch.setattr(yahoo, "_log", lambda *a, **k: None)
    monkeypatch.setattr(yahoo, "YAHOO_MACRO", [
        ("DAILY=X", "KR_USD_KRW"),
        ("PERIODIC=X", "CN_GDP_GROWTH_WEO"),
    ])
    monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(Ticker=FakeTicker))

    # Daily: 2026-11-13 kept, 2026-11-15 dropped.  Periodic: both period-end
    # dates kept, including the Sunday 2028-12-31 row.
    assert yahoo.collect_yahoo_macro(lookback_days=1) == 3
    inserted = [params for _, params in executed]
    assert all(not (code == "KR_USD_KRW" and day == "2026-11-15")
               for code, day, *_ in inserted)
    assert any(code == "KR_USD_KRW" and day == "2026-11-13" for code, day, *_ in inserted)
    assert any(code == "CN_GDP_GROWTH_WEO" and day == "2028-12-31"
               for code, day, *_ in inserted)


def test_historical_price_repair_stage_filters_weekend_rows():
    from scripts import repair_selected_price_basis as repair

    captured = {}

    class FakeConnection:
        def executemany(self, sql, params):
            captured["params"] = list(params)

    repair._stage(FakeConnection(), "batch", [
        ("005930", "2026-11-13", 1, 1, 1, 1, 1, "u", "t"),
        ("005930", "2026-11-15", 1, 1, 1, 1, 1, "u", "t"),
    ])
    assert [row[2] for row in captured["params"]] == ["2026-11-13"]


def test_macro_price_filter_delegates_for_objects_and_dicts(monkeypatch):
    objects = [SimpleNamespace(date=date(2026, 11, 13)), SimpleNamespace(date=date(2026, 11, 15))]
    dicts = [{"date": "2026-11-13"}, {"date": "2026-11-15"}]
    assert len(drop_weekend_macro_rows(objects, "USDKRW=X")) == 1
    assert len(drop_weekend_macro_rows(dicts, "USDKRW=X")) == 1

    monkeypatch.setattr("collectors.macro_price_filter.WEEKEND_TRADING_SYMBOLS", frozenset({"BTC-USD"}))
    assert drop_weekend_macro_rows(dicts, "BTC-USD") == dicts
    assert drop_weekend_macro_rows(dicts, "USDKRW=X") != dicts


# ---------------------------------------------------------------------------
# Allowlist / periodic-series policy
# ---------------------------------------------------------------------------
def test_weekend_trading_allowlist_is_empty_and_exact_match():
    assert wg.WEEKEND_TRADING_SYMBOLS == frozenset()
    assert wg.keep_price_row("BTC-USD", "2026-11-15") is False

    original = wg.WEEKEND_TRADING_SYMBOLS
    try:
        wg.WEEKEND_TRADING_SYMBOLS = frozenset({"BTC-USD"})
        assert wg.keep_price_row("BTC-USD", "2026-11-15") is True
        assert wg.keep_price_row("BTC-USD ", "2026-11-15") is True  # trimmed exact symbol
        assert wg.keep_price_row("ETH-USD", "2026-11-15") is False
        assert wg.keep_price_row(None, "2026-11-15") is False
    finally:
        wg.WEEKEND_TRADING_SYMBOLS = original


def test_periodic_macro_weekend_dates_are_preserved():
    assert wg.keep_macro_row("CN_GDP_GROWTH_WEO", "2028-12-31") is True
    assert wg.keep_macro_row("JP_FOREIGN_FLOW_USD", "2026-11-15") is True
    assert wg.keep_macro_row("EU_ECB_RATE", "2026-11-01") is True
    assert wg.keep_macro_row("KR_USD_KRW", "2026-11-15") is False
    assert wg.keep_macro_row("KR_USD_KRW", "2026-11-13") is True


def test_daily_market_indicator_set_matches_yahoo_collector():
    assert wg.DAILY_MARKET_MACRO_INDICATORS == frozenset(code for _, code in YAHOO_MACRO)


def test_unparseable_dates_are_not_dropped():
    for value in (None, "", "not-a-date"):
        assert wg.keep_price_row("USDKRW=X", value) is True
        assert wg.keep_macro_row("KR_USD_KRW", value) is True


class _FrequencyAwareFakeConn:
    def __init__(self):
        self.frequencies = {}
        self.blocked = []
        self.writes = []

    def execute(self, sql, params=()):
        if "INSERT INTO global_macro_data" in sql:
            if not wg.guard_sql_write(
                sql,
                params,
                macro_frequency_resolver=self.frequencies.get,
            ):
                self.blocked.append(params)
            else:
                self.writes.append(params)
        return self

    def executemany(self, sql, rows):
        if "INSERT INTO global_macro_categories" in sql:
            for row in rows:
                self.frequencies[row[0]] = row[8]
        return self

    def commit(self):
        pass

    def close(self):
        pass


def test_global_financial_entrypoint_rejects_ecb_weekend_write(monkeypatch):
    conn = _FrequencyAwareFakeConn()
    monkeypatch.setattr(global_financial_conditions_collector, "connect_primary_db", lambda **_: conn)
    monkeypatch.setattr(global_financial_conditions_collector, "_get_api_key", lambda: "mocked")
    monkeypatch.setattr(global_financial_conditions_collector, "_log", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        global_financial_conditions_collector,
        "_fetch_series",
        lambda _key, _series, _start: [("2026-11-15", 4.0)],
    )
    monkeypatch.setattr(global_financial_conditions_collector.time, "sleep", lambda *_: None)

    global_financial_conditions_collector.collect_global_financial_conditions(lookback_years=1)

    assert any(row[0] == "EU_ECB_RATE" and row[1] == "2026-11-15" for row in conn.blocked)
    assert not any(row[0] == "EU_ECB_RATE" for row in conn.writes)


def test_all_declared_daily_global_macro_codes_are_guarded():
    declarations = {
        code for _, code in yahoo_macro_collector.YAHOO_MACRO
    }
    declarations.update(
        row[0] for row in global_financial_conditions_collector.CATEGORIES if row[8] == "DAILY"
    )
    declarations.update(
        row[0] for row in kosis_collector.NEW_CATEGORIES if row[8] == "DAILY"
    )
    declarations.update(
        spec.code for spec in market_quant_bridge_collector.SPECS if spec.frequency == "DAILY"
    )
    # DRAM spot writes its category rows with a literal DAILY declaration.
    declarations.update(spec.code for spec in dram_spot_collector.SPECS)

    resolver = lambda code: "DAILY" if code in declarations else None
    for code in declarations:
        assert not wg.guard_sql_write(
            MACRO_WORLD_BANK_INSERT,
            (code, "2026-11-15", 1.0),
            macro_frequency_resolver=resolver,
        ), code


@pytest.mark.parametrize("frequency", ["WEEKLY", "MONTHLY", "QUARTERLY", "ANNUAL"])
def test_metadata_declared_non_daily_weekend_dates_are_preserved(frequency):
    assert wg.guard_sql_write(
        MACRO_WORLD_BANK_INSERT,
        ("synthetic_periodic", "2026-11-15", 1.0),
        macro_frequency_resolver=lambda _code: frequency,
    ) is True
