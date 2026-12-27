"""Offline regression tests for the weekly Kiwoom scheduler review."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import Mock

import collectors.kiwoom_collector as kc
import scheduler


class _Response:
    def __init__(self, status_code: int, payload: dict | None = None, headers: dict | None = None, content: bytes = b"1", text: str = ""):
        self.status_code = status_code
        self.headers = headers or {}
        self.content = content
        self.text = text
        self._payload = payload or {}

    def json(self):
        return self._payload


def _collector(monkeypatch):
    collector = kc.KiwoomCollector.__new__(kc.KiwoomCollector)
    collector.base_url = "https://example.invalid"
    collector._token = "token"
    collector._token_expiry_epoch = 10**12
    monkeypatch.setattr(collector, "ensure_token", lambda: True)
    monkeypatch.setattr(collector, "_ensure_large_trade_rank_table", lambda: None)
    return collector


def test_large_trade_retries_429_using_shared_kiwoom_bucket(monkeypatch):
    collector = _collector(monkeypatch)
    calls = []
    responses = [
        _Response(429, headers={"Retry-After": "1"}),
        _Response(200, {"rows": [{"stk_cd": "005930"}]}),
    ]
    monkeypatch.setattr(kc.api_limiter, "wait", lambda *a, **k: calls.append((a, k)) or True)
    monkeypatch.setattr(kc.time, "sleep", lambda seconds: calls.append(("sleep", seconds)))
    monkeypatch.setattr(kc.requests, "post", lambda *a, **k: responses.pop(0))

    class Conn:
        def execute(self, *args):
            return None

        def commit(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr(kc, "connect_stock_db", lambda **kwargs: Conn())
    result = collector.fetch_large_trade_rank(rank_type="sell")

    assert result["ok"] is True
    assert len([item for item in calls if item[0] != "sleep"]) == 2
    assert all(item[1]["caller"].startswith("kiwoom_collector.fetch_large_trade_rank") for item in calls if item[0] != "sleep")
    assert ("sleep", 1.0) in calls


def test_large_trade_retries_empty_sell_body_and_reports_it_if_persistent(monkeypatch):
    collector = _collector(monkeypatch)
    sleeps = []
    responses = [_Response(200, content=b"", text="") for _ in range(3)]
    monkeypatch.setattr(kc.api_limiter, "wait", lambda *a, **k: True)
    monkeypatch.setattr(kc.time, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(kc.requests, "post", lambda *a, **k: responses.pop(0))

    result = collector.fetch_large_trade_rank(rank_type="sell")

    assert result["ok"] is False
    assert result["reason"].startswith("empty_response_body status=200")
    assert sleeps == [1.0, 2.0]


def test_condition_closed_market_is_a_closed_outcome(monkeypatch):
    class Collector:
        def collect_condition_snapshot(self, **kwargs):
            return {"ok": False, "reason": "closed_ok"}

    monkeypatch.setattr("collectors.kiwoom_collector.KiwoomCollector", Collector)
    result = scheduler.CollectionScheduler._job_kiwoom_condition_snapshot(
        object()
    )
    assert isinstance(result, scheduler._JobOutcome)
    assert result.status == "closed_ok"


def test_condition_loop_does_not_run_outside_trading_session(monkeypatch):
    sched = scheduler.CollectionScheduler.__new__(scheduler.CollectionScheduler)
    sched._stop_event = Mock()
    sched._stop_event.is_set.side_effect = [False, True]
    monkeypatch.setattr(scheduler, "datetime", Mock(now=Mock(return_value=datetime(2026, 11, 29, 10, 0))))
    # The loop must sleep rather than claim a failed run when it is closed.
    sleeps = []
    sched._wait_secs = lambda seconds: sleeps.append(seconds)
    run = Mock()
    monkeypatch.setattr(scheduler, "_run_job_safe", run)
    scheduler.CollectionScheduler._loop_kiwoom_condition_snapshot(sched)
    run.assert_not_called()
    assert sleeps[-1] == 120

