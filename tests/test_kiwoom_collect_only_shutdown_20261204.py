import importlib


def test_collect_only_loop_rechecks_stop_after_wait(monkeypatch):
    job = importlib.import_module("collectors.kiwoom_collect_only_job")

    class Event:
        def __init__(self):
            self.stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, _timeout):
            self.stopped = True
            return False

    called = []
    monkeypatch.setattr(job, "in_collect_window", lambda _now: called.append(True) or True)
    monkeypatch.setattr(job, "run_scheduled_once", lambda: called.append(True))
    job.run_scheduler_loop(Event())
    assert called == []
