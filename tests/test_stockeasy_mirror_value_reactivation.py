"""SE-3 regression: mirror accounts may follow a source entry after a transient exit."""

import pytest
pytest.importorskip("backtest_strategies.rank_accumulation", reason="missing tracked backtest strategy module")

from routes.trend import _reject_sold_same_entry_reactivation


def test_non_mirror_still_rejects_sold_same_entry():
    assert _reject_sold_same_entry_reactivation((123, 0, "2026-10-19"), is_mirror=False)


def test_mirror_may_reactivate_sold_same_entry():
    assert not _reject_sold_same_entry_reactivation((123, 0, "2026-10-19"), is_mirror=True)


def test_active_or_unsold_rows_are_not_rejected():
    assert not _reject_sold_same_entry_reactivation((123, 1, None), is_mirror=False)
    assert not _reject_sold_same_entry_reactivation((123, 0, None), is_mirror=False)


def test_trend_buy_checks_active_same_stock_before_sold_dup_reactivation(monkeypatch):
    """The route must reject a sold duplicate when another active row exists."""
    from fastapi import HTTPException
    from routes import trend

    class _Cursor:
        def __init__(self, row):
            self.row = row

        def fetchone(self):
            return self.row

    class _Conn:
        def __init__(self):
            self.queries = []

        def execute(self, sql, params=()):
            self.queries.append((sql, params))
            if "is_active=1" in sql:
                return _Cursor((10,))
            return _Cursor((20, 0, "2026-10-19"))

        def close(self):
            pass

    conn = _Conn()
    monkeypatch.setattr(trend, "_db", lambda: conn)
    monkeypatch.setattr(trend, "_ensure_peak_holding_reason_columns", lambda _conn: None)
    monkeypatch.setattr(trend, "_ensure_source_price_columns", lambda _conn: None)
    monkeypatch.setattr(trend, "stale_price_status", lambda *_args: {"stale": False})

    with pytest.raises(HTTPException) as exc:
        trend.trend_buy({
            "stock_name": "한화", "stock_code": "000000", "buy_price": 1000,
            "quantity": 1, "entry_date": "2026-10-19", "strategy": "value_mirror",
            "mirror": True,
        })
    assert exc.value.status_code == 409
    assert "already_active_same_stock" in exc.value.detail["reasons"]
    assert any("is_active=1" in sql for sql, _ in conn.queries)
