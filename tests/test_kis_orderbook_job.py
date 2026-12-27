from datetime import datetime

from collectors.kis_orderbook_daily import UniverseItem
import collectors.kis_orderbook_job as job
from collectors.kis_orderbook_job import is_market_window, run_once


def test_market_window_requires_trading_day_and_session():
    trading_day = lambda day: day.weekday() < 5
    assert is_market_window(datetime(2026, 11, 18, 9, 0), trading_day)
    assert not is_market_window(datetime(2026, 11, 18, 15, 30), trading_day)
    assert not is_market_window(datetime(2026, 11, 21, 10, 0), trading_day)


def test_outside_window_does_not_touch_connection_or_request():
    class Bomb:
        def __getattr__(self, name):
            raise AssertionError(name)

    result = run_once(now=datetime(2026, 11, 18, 8, 59), conn=Bomb(), request=Bomb(), trading_day=lambda _: True)
    assert result == {"skipped": True, "reason": "outside_market_window"}


def test_bounded_run_uses_collector_and_request_adapter(tmp_path):
    item = UniverseItem("005930", universe_run_id="u", universe_asof="2026-11-18")
    calls = []

    def request(code):
        calls.append(code)
        return {"orderbook": {"bid1": 1, "ask1": 2, "bid_qty1": 3, "ask_qty1": 4, "total_bid_qty": 5, "total_ask_qty": 6,
                              "observed_at": "2026-11-18T10:00:00+09:00"}}

    result = run_once(now=datetime(2026, 11, 18, 10, 0), items=[item], request=request,
                      raw_root=tmp_path, conn=object(), trading_day=lambda _: True,
                      request_interval=0, dry_run=True)
    assert calls == ["005930"]
    assert result["complete"] == 1
    assert list(tmp_path.rglob("*.json.gz"))


def test_symbol_failure_isolated_and_counted(monkeypatch):
    items = [UniverseItem("A"), UniverseItem("B"), UniverseItem("C")]
    calls = []

    def collect_many(one, target_date, request, **kwargs):
        code = one[0].stock_code
        calls.append(code)
        if code == "B":
            raise RuntimeError("boom")
        return {"complete": 1, "incomplete": 0, "retryable_failure": 0,
                "permanent_failure": 0, "results": [{"stock_code": code}]}

    monkeypatch.setattr(job, "collect_many", collect_many)
    result = run_once(now=datetime(2026, 11, 18, 10), items=items, request=lambda _: {},
                      conn=object(), request_interval=0, trading_day=lambda _: True)

    assert calls == ["A", "B", "C"]
    assert result["complete"] == 2
    assert result["failures"] == 1


def test_paces_each_request_between_symbols(monkeypatch):
    items = [UniverseItem("A"), UniverseItem("B"), UniverseItem("C")]
    calls = []
    sleeps = []

    def collect_many(one, target_date, request, **kwargs):
        calls.append(one[0].stock_code)
        return {"complete": 1, "incomplete": 0, "retryable_failure": 0,
                "permanent_failure": 0, "results": []}

    monkeypatch.setattr(job, "collect_many", collect_many)
    run_once(now=datetime(2026, 11, 18, 10), items=items, request=lambda _: {}, conn=object(),
             request_interval=1.25, sleep=sleeps.append, trading_day=lambda _: True)

    assert calls == ["A", "B", "C"]
    assert sleeps == [1.25, 1.25]


def test_stop_event_interrupts_mid_batch(monkeypatch):
    items = [UniverseItem("A"), UniverseItem("B"), UniverseItem("C")]
    calls = []

    class StopEvent:
        def __init__(self):
            self.waits = []

        def is_set(self):
            return False

        def wait(self, interval):
            self.waits.append(interval)
            return True

    stop_event = StopEvent()

    def collect_many(one, target_date, request, **kwargs):
        calls.append(one[0].stock_code)
        return {"complete": 1, "incomplete": 0, "retryable_failure": 0,
                "permanent_failure": 0, "results": []}

    monkeypatch.setattr(job, "collect_many", collect_many)
    run_once(now=datetime(2026, 11, 18, 10), items=items, request=lambda _: {}, conn=object(),
             request_interval=2, stop_event=stop_event, trading_day=lambda _: True)

    assert calls == ["A"]
    assert stop_event.waits == [2]


def test_stop_event_checked_before_each_symbol(monkeypatch):
    items = [UniverseItem("A"), UniverseItem("B")]
    calls = []

    class StopEvent:
        def __init__(self):
            self.checks = 0

        def is_set(self):
            self.checks += 1
            return self.checks > 1

        def wait(self, interval):
            return False

    def collect_many(one, target_date, request, **kwargs):
        calls.append(one[0].stock_code)
        return {"complete": 1, "incomplete": 0, "retryable_failure": 0,
                "permanent_failure": 0, "results": []}

    monkeypatch.setattr(job, "collect_many", collect_many)
    run_once(now=datetime(2026, 11, 18, 10), items=items, request=lambda _: {}, conn=object(),
             request_interval=2, stop_event=StopEvent(), trading_day=lambda _: True)

    assert calls == ["A"]


def test_scheduler_is_idle_unless_explicitly_enabled(monkeypatch):
    calls = []

    def bomb():
        calls.append("run_once")
        raise AssertionError("disabled scheduler must not collect")

    class StopEvent:
        def __init__(self):
            self.waits = []

        def is_set(self):
            return False

        def wait(self, interval):
            self.waits.append(interval)
            return True

    monkeypatch.delenv("KIS_ORDERBOOK_JOB_ENABLED", raising=False)
    monkeypatch.setattr(job, "run_once", bomb)
    stop_event = StopEvent()
    job.run_scheduler_loop(stop_event, interval_seconds=17)
    assert calls == []
    assert stop_event.waits == [17]
