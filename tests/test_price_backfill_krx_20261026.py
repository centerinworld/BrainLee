import importlib.util
import sqlite3
from pathlib import Path

PATH = Path(__file__).parents[1] / "scripts/review/apply_price_backfill_krx_20261026.py"
spec = importlib.util.spec_from_file_location("price_backfill_krx_20261026", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def row(**overrides):
    base = {"open": 100, "high": 110, "low": 90, "close": 105, "volume": 10}
    base.update(overrides)
    return base


def test_suspension_zero_ohlc_is_excluded():
    suspended = row(open=0, high=0, low=0, close=105)
    assert mod._is_suspended_zero_ohlc(suspended)
    assert not mod._should_write(None, suspended)


def test_suspension_marker_conventions_are_equivalent_for_overlap():
    assert mod._overlap_matches([{
        'official': [0, 0, 0, 460, 0],
        'existing': [460, 460, 460, 460, 0],
        'match': False,
    }])


def test_suspension_marker_with_different_close_is_not_equivalent():
    assert not mod._overlap_matches([{
        'official': [0, 0, 0, 460, 0],
        'existing': [460, 460, 460, 459, 0],
        'match': False,
    }])


def test_rerun_readback_equal_is_idempotent():
    r = {"open": 100, "high": 110, "low": 90, "close": 105, "volume": 10}
    assert mod._readback_ok((100, 110, 90, 105, 10), r)
    assert mod._readback_ok((100, 110, 90, 105, 10), r)
    assert not mod._should_write((100, 110, 90, 105, 10), r)
    assert not mod._should_write_audit(0)


def test_readback_mismatch_is_detected_for_rollback_path():
    r = {"open": 100, "high": 110, "low": 90, "close": 105, "volume": 10}
    assert not mod._readback_ok((100, 110, 90, 104, 10), r)


def test_overlap_match_allows_gate_preview():
    assert mod._overlap_matches([{"match": True}, {"match": True}])


def test_overlap_mismatch_rejects_stock():
    assert not mod._overlap_matches([{"match": True}, {"match": False}])


def test_base_price_reset_event_is_explicit_and_point_in_time():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE security_status_interval(stock_code TEXT,start_date TEXT,end_date TEXT,status TEXT)")
    conn.execute("INSERT INTO security_status_interval VALUES(?,?,?,?)",
                 ("032080", "2026-10-13", "2026-10-13", "BASE_PRICE_RESET"))
    assert mod._base_price_reset_on(conn, "032080", "2026-10-13")
    assert not mod._base_price_reset_on(conn, "032080", "2026-10-14")
    assert not mod._base_price_reset_on(conn, "005930", "2026-10-13")


def test_registered_liquidation_codes_are_eligible_for_official_fill():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE security_status_interval(stock_code TEXT,status TEXT)")
    conn.execute("INSERT INTO security_status_interval VALUES(?,?)",
                 ("279060", "LIQUIDATION_TRADING"))
    assert mod._liquidation_codes(conn) == {"279060"}


def test_volume_mismatch_plan_is_volume_only():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE security_status_interval(stock_code TEXT,status TEXT)")
    conn.execute("CREATE TABLE security_master_history(stock_code TEXT,security_type TEXT,stock_name TEXT,market TEXT)")
    conn.execute("CREATE TABLE stock_price_daily(stock_code TEXT,bas_dt TEXT,volume REAL,market TEXT)")
    conn.execute("CREATE TABLE price_history(stock_code TEXT,date TEXT,volume REAL)")
    conn.execute("CREATE TABLE stock_universe(stock_code TEXT,market TEXT,stock_type TEXT,stock_name TEXT,listed_date TEXT)")
    conn.execute("INSERT INTO security_master_history VALUES(?,?,?,?)", ("005930", "주권", "삼성전자", "KOSPI"))
    conn.execute("INSERT INTO stock_price_daily VALUES(?,?,?,?)", ("005930", "20261029", 120, "KOSPI"))
    conn.execute("INSERT INTO price_history VALUES(?,?,?)", ("005930", "2026-10-29", 100))
    rows = mod.plan_official_volume_mismatches(conn, days=["2026-10-29"])
    assert rows == [{
        "stock_code": "005930", "date": "2026-10-29",
        "old_volume": 100.0, "official_volume": 120.0,
        "fields": ["volume"], "source": "stock_price_daily",
    }]


def test_current_fill_volume_approval_ref_is_explicit():
    assert mod.CURRENT_FILL_VOLUME_APPROVAL_REF == (
        "user_approved_20261029_price_fill52_volume57"
    )


def test_exact_key_scope_does_not_use_default_ten_day_window():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE security_status_interval(
        stock_code TEXT, status TEXT, start_date TEXT, end_date TEXT)""")
    conn.execute("""CREATE TABLE security_master_history(
        stock_code TEXT, security_type TEXT, stock_name TEXT,
        effective_to TEXT, is_tradable INTEGER, market TEXT)""")
    conn.execute("""CREATE TABLE stock_price_daily(
        stock_code TEXT, bas_dt TEXT, open_price REAL, high_price REAL,
        low_price REAL, close_price REAL, volume REAL, trade_amt REAL,
        market TEXT)""")
    conn.execute("""CREATE TABLE price_history(
        stock_code TEXT, date TEXT, open REAL, high REAL, low REAL,
        close REAL, volume REAL)""")
    conn.execute("CREATE TABLE stock_universe(stock_code TEXT, market TEXT, stock_type TEXT, stock_name TEXT, listed_date TEXT)")
    conn.execute("INSERT INTO security_master_history VALUES(?,?,?,?,?,?)",
                 ("005930", "주권", "삼성전자", None, 1, "KOSPI"))
    conn.execute("INSERT INTO stock_price_daily VALUES(?,?,?,?,?,?,?,?,?)",
                 ("005930", "20260730", 100, 110, 90, 105, 10, 1000, "KOSPI"))
    rows = mod._official_fill_plan(
        conn, stock_date_keys=[("005930", "2026-07-30")], lookback_days=10
    )
    assert len(rows) == 1


def test_initial_official_series_can_start_without_overlap():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE price_history(stock_code TEXT, date TEXT)")
    conn.execute("CREATE TABLE stock_price_daily(stock_code TEXT, bas_dt TEXT, volume REAL, close_price REAL)")
    conn.execute("INSERT INTO stock_price_daily VALUES(?,?,?,?)", ("0197V0", "20260910", 100, 100))
    assert mod._initial_official_series_on(conn, "0197V0", "20260910")


def test_series_gate_passes_gap_as_one_coherent_batch(monkeypatch):
    conn = sqlite3.connect(":memory:")
    seen = []

    def fake_gate(_conn, code, batch, source, **kwargs):
        seen.append((code, batch, source))
        return True

    import price_integrity
    monkeypatch.setattr(price_integrity, "gate_price_batch", fake_gate)
    rows = [
        {"stock_code": "469480", "bas_dt": "20261015", "date": "2026-10-15",
         "open": 100, "high": 110, "low": 90, "close": 105, "volume": 10,
         "overlap": [{"date": "2026-10-14", "official": [99, 109, 89, 104, 9]}]},
        {"stock_code": "469480", "bas_dt": "20261016", "date": "2026-10-16",
         "open": 101, "high": 111, "low": 91, "close": 106, "volume": 11,
         "overlap": [{"date": "2026-10-14", "official": [99, 109, 89, 104, 9]}]},
    ]
    assert mod._series_gate(conn, rows) == (True, None)
    assert seen[0][0] == "469480"
    assert [item[0] for item in seen[0][1]] == ["2026-10-14", "2026-10-15", "2026-10-16"]
