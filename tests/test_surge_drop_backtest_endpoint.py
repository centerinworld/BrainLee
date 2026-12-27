from datetime import date, timedelta

from routes import surge_drop


class _Conn:
    def close(self):
        pass


def test_backtest_default_window_is_bounded_to_avoid_gateway_timeout(monkeypatch):
    captured = {}
    monkeypatch.setattr(surge_drop, "connect_primary_db", lambda **kwargs: _Conn())
    monkeypatch.setattr(surge_drop, "_latest_date", lambda conn: "2026-11-20")

    def fake_backtest(conn, **kwargs):
        captured.update(kwargs)
        return {"trades": 0}

    monkeypatch.setattr(surge_drop, "_backtest", fake_backtest)
    result = surge_drop._compute_get_backtest(
        start=None, end=None, lookback_sessions=120, min_runup_pct=40,
        min_crash_pct=10, hold_days=10, round_trip_cost_bps=0, risk_managed=False,
    )

    assert result == {"trades": 0}
    assert captured["end"] == "2026-11-20"
    assert captured["start"] == (
        date(2026, 11, 20) - timedelta(days=surge_drop._DEFAULT_BACKTEST_DAYS)
    ).isoformat()


def test_backtest_explicit_window_is_not_rewritten(monkeypatch):
    captured = {}
    monkeypatch.setattr(surge_drop, "connect_primary_db", lambda **kwargs: _Conn())
    monkeypatch.setattr(surge_drop, "_latest_date", lambda conn: "2026-11-20")
    monkeypatch.setattr(surge_drop, "_backtest", lambda conn, **kwargs: captured.update(kwargs) or {"trades": 0})

    surge_drop._compute_get_backtest(start="2026-01-01", end="2026-03-31")

    assert captured["start"] == "2026-01-01"
    assert captured["end"] == "2026-03-31"
