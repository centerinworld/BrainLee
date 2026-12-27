import asyncio
import json
import sys
import types

from collectors.kiwoom_collector import KiwoomCollector


class FakeConnectionClosedOK(Exception):
    pass


class FakeWebSocket:
    def __init__(self, messages):
        self.messages = iter(messages)
        self.sent = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def send(self, payload):
        self.sent.append(json.loads(payload))

    async def recv(self):
        message = next(self.messages)
        if isinstance(message, BaseException):
            raise message
        return json.dumps(message)


def _collector(monkeypatch):
    collector = KiwoomCollector.__new__(KiwoomCollector)
    collector._token = "token"
    collector.ws_url = "wss://fake"
    monkeypatch.setattr(collector, "ensure_token", lambda: True)
    monkeypatch.setattr(collector, "_condition_snapshot_market_hours", lambda: True)
    monkeypatch.setattr(collector, "_upsert_condition_definition", lambda *_args: None)
    return collector


def test_closed_ok_reconnects_once_with_fake_websocket(monkeypatch):
    first = FakeWebSocket([FakeConnectionClosedOK()])
    second = FakeWebSocket([
        {"trnm": "LOGIN", "return_code": 0},
        {"trnm": "CNSRLST", "return_code": 0, "data": []},
    ])
    sockets = iter([first, second])

    fake_websockets = types.SimpleNamespace(
        ConnectionClosedOK=FakeConnectionClosedOK,
        connect=lambda *_args, **_kwargs: next(sockets),
    )
    monkeypatch.setitem(sys.modules, "websockets", fake_websockets)

    result = asyncio.run(_collector(monkeypatch)._ws_condition_snapshot(10))

    assert result == {"ok": True, "condition_count": 0, "entered": 0, "exited": 0, "current": 0}
    assert len(first.sent) == 1
    assert len(second.sent) == 2


def test_closed_ok_off_hours_is_fail_closed_without_db(monkeypatch):
    collector = KiwoomCollector.__new__(KiwoomCollector)
    monkeypatch.setattr(collector, "_condition_snapshot_market_hours", lambda: False)
    monkeypatch.setattr(collector, "_ensure_condition_membership_table", lambda: (_ for _ in ()).throw(AssertionError("DB")))

    assert collector.collect_condition_snapshot() == {"ok": False, "reason": "closed_ok"}


def test_scheduler_treats_closed_ok_as_info_outcome(monkeypatch, caplog):
    import scheduler

    fake_module = types.ModuleType("collectors.kiwoom_collector")

    class FakeCollector:
        def collect_condition_snapshot(self, max_conditions):
            return {"ok": False, "reason": "closed_ok"}

    fake_module.KiwoomCollector = FakeCollector
    monkeypatch.setitem(sys.modules, "collectors.kiwoom_collector", fake_module)
    subject = scheduler.CollectionScheduler.__new__(scheduler.CollectionScheduler)

    with caplog.at_level("INFO"):
        outcome = subject._job_kiwoom_condition_snapshot()

    assert outcome.status == "closed_ok"
    assert "[키움조건검색] closed_ok" in caplog.text


def test_run_job_safe_persists_closed_ok_status(monkeypatch):
    import scheduler

    finished = {}
    monkeypatch.setattr(scheduler, "start_collection_run", lambda name, attempt=1: 41)
    monkeypatch.setattr(
        scheduler,
        "finish_collection_run",
        lambda run_id, status, **kwargs: finished.update(run_id=run_id, status=status, kwargs=kwargs),
    )
    monkeypatch.setattr(scheduler, "evaluate_job_outputs", lambda name: [])
    monkeypatch.setattr(scheduler, "refresh_job_health_snapshot", lambda name, outputs: None)

    assert scheduler._run_job_safe("키움조건검색", lambda: scheduler._JobOutcome("closed_ok", {"reason": "closed_ok"})) is True
    assert finished["run_id"] == 41
    assert finished["status"] == "closed_ok"
    assert finished["kwargs"]["details"]["reason"] == "closed_ok"
