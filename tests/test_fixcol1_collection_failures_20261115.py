"""FIX-COL1c regression tests; no live service or production DB is contacted."""

import sqlite3
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from pathlib import Path

import pytest

from scheduler import _validate_ibd_rs_response


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def test_ibd_rs_rejects_http_failure():
    with pytest.raises(RuntimeError, match="HTTP 503"):
        _validate_ibd_rs_response(FakeResponse({"status": "error"}, 503))


def test_ibd_rs_rejects_empty_success_payload():
    with pytest.raises(RuntimeError, match="empty result"):
        _validate_ibd_rs_response(FakeResponse({"status": "ok", "universe_size": 0}))


def test_ibd_rs_accepts_computed_or_existing_rows():
    computed = _validate_ibd_rs_response(FakeResponse({"status": "ok", "universe_size": 123, "inserted": 123}))
    skipped = _validate_ibd_rs_response(FakeResponse({"status": "ok", "universe_size": 123, "skipped_reason": "already_computed"}))
    assert computed["inserted"] == 123
    assert skipped["skipped_reason"] == "already_computed"


def test_da_scripts_make_runtime_root_importable():
    chain = Path("scripts/ops/da_nightly_report_chain.sh").read_text()
    script = Path("scripts/review/da_nightly_auto_apply_20261107.py").read_text()
    assert '"$PY" "$RUNTIME/notifier.py" --stdin --key' in chain
    assert "sys.path.insert(0, str(ROOT))" in script
    assert "send_with_receipt" in script
    assert "status='failed' if exit_code else 'success'" in script


def test_ledger_helper_preserves_common_outcome_fields(tmp_path, monkeypatch):
    import collection_health

    monkeypatch.setattr(collection_health, "LEDGER_DB", tmp_path / "collection_health.db")
    run_id = collection_health.record_collection_outcome(
        "FIX-COL1-test", attempted=4, inserted=3,
        skipped_reason="already_computed", exit_code=0,
    )
    conn = collection_health._connect_ledger()
    try:
        row = conn.execute(
            "SELECT status, details_json FROM collection_job_runs WHERE run_id=?", (run_id,)
        ).fetchone()
    finally:
        conn.close()
    assert row[0] == "success"
    assert '"attempted": 4' in row[1]
    assert '"inserted": 3' in row[1]
    assert '"skipped_reason": "already_computed"' in row[1]
    assert '"exit_code": 0' in row[1]


class _PercentSQLiteCursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, sql, params=()):
        return self._cursor.execute(sql.replace("%s", "?"), params)

    def fetchall(self):
        return self._cursor.fetchall()

    def fetchone(self):
        return self._cursor.fetchone()


class _SQLiteConn:
    def __init__(self, conn):
        self._conn = conn

    def cursor(self):
        return _PercentSQLiteCursor(self._conn.cursor())


def test_ibd_price_matrix_uses_calc_date_relative_text_cutoff():
    from collectors.ibd_rs_collector import _fetch_price_matrix

    raw = sqlite3.connect(":memory:")
    raw.execute("CREATE TABLE price_history(stock_code TEXT, date TEXT, close REAL)")
    calc_date = "2026-11-14"
    cutoff = date.fromisoformat(calc_date) - timedelta(days=400)
    rows = [("000001", (cutoff - timedelta(days=1)).isoformat(), 1.0)]
    rows += [("000001", (cutoff + timedelta(days=i)).isoformat(), 100.0 + i) for i in range(253)]
    rows += [("000001", "2026-11-15", 999.0)]
    raw.executemany("INSERT INTO price_history VALUES (?, ?, ?)", rows)

    prices = _fetch_price_matrix(_SQLiteConn(raw), ["000001"], calc_date=calc_date)
    assert len(prices["000001"]) == 253
    assert prices["000001"][0] == 100.0
    assert prices["000001"][-1] == 352.0


def test_ibd_calc_date_auto_uses_latest_dense_kr_trading_day(monkeypatch):
    from collectors import ibd_rs_collector as collector

    raw = sqlite3.connect(":memory:")
    raw.execute("CREATE TABLE price_history(stock_code TEXT, date TEXT, close REAL)")
    raw.executemany(
        "INSERT INTO price_history VALUES (?, ?, ?)",
        [(f"{i:06d}", "2026-11-13", 100.0) for i in range(1000)]
        + [("USDKRW=X", "2026-11-15", 1336.2) for _ in range(1000)],
    )
    monkeypatch.setattr(collector, "is_kr_trading_day", lambda d: d.weekday() < 5)
    cur = _PercentSQLiteCursor(raw.cursor())

    calc_date, error = collector._select_calc_date(cur)

    assert (calc_date, error) == ("2026-11-13", None)


def test_ibd_calc_date_explicit_rejects_nontrading_and_sparse_dates(monkeypatch):
    from collectors import ibd_rs_collector as collector

    raw = sqlite3.connect(":memory:")
    raw.execute("CREATE TABLE price_history(stock_code TEXT, date TEXT, close REAL)")
    raw.executemany(
        "INSERT INTO price_history VALUES (?, ?, ?)",
        [(f"{i:06d}", "2026-11-13", 100.0) for i in range(999)]
        + [("USDKRW=X", "2026-11-15", 1336.2)],
    )
    monkeypatch.setattr(collector, "is_kr_trading_day", lambda d: d.weekday() < 5)

    calc_date, error = collector._select_calc_date(_PercentSQLiteCursor(raw.cursor()), "2026-11-15")
    assert calc_date is None
    assert "not a KR trading day" in error["error"]
    assert error["universe_size"] == 0

    calc_date, error = collector._select_calc_date(_PercentSQLiteCursor(raw.cursor()), "2026-11-13")
    assert calc_date is None
    assert "only 999 qualifying price rows" in error["error"]
    assert error["universe_size"] == 0


def test_realtime_macro_drops_weekend_rows():
    from collectors.macro_price_filter import WEEKEND_TRADING_SYMBOLS, drop_weekend_macro_rows

    rows = [
        SimpleNamespace(date=datetime(2026, 11, 13)),
        SimpleNamespace(date=datetime(2026, 11, 14)),
        SimpleNamespace(date=date(2026, 11, 15)),
    ]

    kept = drop_weekend_macro_rows(rows, "USDKRW=X")

    assert [row.date for row in kept] == [datetime(2026, 11, 13)]
    assert WEEKEND_TRADING_SYMBOLS == frozenset()


def test_weekend_trading_allowlist_preserves_weekend_rows():
    import collectors.macro_price_filter as macro_filter

    rows = [SimpleNamespace(date=date(2026, 11, 15))]
    monkeypatch = pytest.MonkeyPatch()
    try:
        monkeypatch.setattr(macro_filter, "WEEKEND_TRADING_SYMBOLS", frozenset({"BTC-USD"}))
        assert macro_filter.drop_weekend_macro_rows(rows, "BTC-USD") == rows
        assert macro_filter.drop_weekend_macro_rows(rows, "USDKRW=X") == []
    finally:
        monkeypatch.undo()


def test_spike_retry_response_is_filtered_before_use():
    from collectors.macro_price_filter import drop_weekend_macro_rows

    retry_response = [
        SimpleNamespace(date=datetime(2026, 11, 13), close=100.0),
        SimpleNamespace(date=datetime(2026, 11, 14), close=101.0),
        SimpleNamespace(date=datetime(2026, 11, 15), close=102.0),
    ]
    filtered_retry = drop_weekend_macro_rows(retry_response, "USDKRW=X")
    assert [row.date for row in filtered_retry] == [datetime(2026, 11, 13)]


def test_ibd_route_error_and_scheduler_failure_are_ledger_failed(tmp_path, monkeypatch):
    import collection_health
    import scheduler
    from routes import ibd_screener

    monkeypatch.setattr(collection_health, "LEDGER_DB", tmp_path / "ledger.db")
    # The route's no-price result is an HTTP-200 error envelope.
    monkeypatch.setattr("collectors.ibd_rs_collector.compute_ibd_rs", lambda *_a, **_k: {"error": "no prices", "universe_size": 0})
    route_payload = ibd_screener.trigger_compute(target_date=None, force=False)
    assert route_payload == {"status": "ok", "error": "no prices", "universe_size": 0}

    class NoPriceResponse(FakeResponse):
        pass

    scheduler._run_ibd_rs_once(lambda *_a, **_k: NoPriceResponse({"status": "ok", "error": "no prices", "universe_size": 0}))
    scheduler._run_ibd_rs_once(lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("outer failure")))
    conn = collection_health._connect_ledger()
    try:
        rows = conn.execute(
            "SELECT status, details_json FROM collection_job_runs "
            "WHERE job_name=? ORDER BY run_id", ("IBDRS일별계산",)
        ).fetchall()
    finally:
        conn.close()
    assert len(rows) == 2
    assert [row[0] for row in rows] == ["failed", "failed"]
    assert "empty result" in rows[0][1]
    assert "outer failure" in rows[1][1]
