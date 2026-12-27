import json
from pathlib import Path

import scheduler


def test_daily_global_macro_job_requests_monthly_sources_from_recorded_fixture(monkeypatch):
    fixture = json.loads(
        (Path(__file__).parent / "fixtures" / "global_macro_monthly_schedule.json")
        .read_text(encoding="utf-8")
    )
    captured = {}

    class Result:
        returncode = 0
        stdout = "monthly fixture run"
        stderr = ""

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return Result()

    monkeypatch.setattr(scheduler.subprocess, "run", fake_run)
    scheduler.CollectionScheduler.__new__(scheduler.CollectionScheduler)._job_global_macro_daily()

    assert captured["command"][-1:] == fixture["required_args"]
    assert captured["kwargs"]["timeout"] == 420


def test_global_macro_scheduler_loop_reaches_job_entrypoint(monkeypatch):
    calls = []

    class OneShotEvent:
        def __init__(self):
            self.stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, seconds):
            self.stopped = True
            return False

    monkeypatch.setattr(
        scheduler,
        "_run_job_safe",
        lambda name, fn: calls.append(name) or fn(),
    )
    obj = scheduler.CollectionScheduler.__new__(scheduler.CollectionScheduler)
    obj._stop_event = OneShotEvent()
    waits = []

    def wait_secs(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            obj._stop_event.stopped = True

    obj._wait_secs = wait_secs
    obj._wait_until = lambda *args, **kwargs: None
    monkeypatch.setattr(obj, "_job_global_macro_daily", lambda: calls.append("job"))

    obj._loop_global_macro_daily()

    assert calls == ["글로벌매크로수집", "job"]
