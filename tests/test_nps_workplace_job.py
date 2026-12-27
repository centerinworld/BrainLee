import logging
import io
import threading
from types import SimpleNamespace

import collectors.nps_workplace_job as job


class OutputFile(io.StringIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def fake_output(monkeypatch, text):
    monkeypatch.setattr(job.tempfile, "TemporaryFile", lambda **kwargs: OutputFile(text))


def test_disabled_loop_stays_idle(monkeypatch):
    monkeypatch.delenv("NPS_WORKPLACE_JOB_ENABLED", raising=False)
    event = threading.Event()
    calls = []
    monkeypatch.setattr(event, "wait", lambda timeout: calls.append(timeout) or event.set() or True)
    monkeypatch.setattr(job, "_run_once", lambda: (_ for _ in ()).throw(AssertionError("must idle")))
    job.run_scheduler_loop(event)
    assert calls == [300]


def test_run_once_logs_summary_and_raises_on_failure(monkeypatch, caplog):
    fake_output(monkeypatch, "현재 DB 최신 수집월: 202610\n수집 완료! 123건 추가됨.\nboom")
    child = SimpleNamespace(returncode=3, pid=123, poll=lambda: 3, wait=lambda: 3)
    popen_kwargs = {}

    def popen(*args, **kwargs):
        popen_kwargs.update(kwargs)
        return child

    monkeypatch.setattr(job.subprocess, "Popen", popen)
    with caplog.at_level(logging.INFO):
        try:
            job._run_once()
        except RuntimeError as exc:
            assert "returncode=3" in str(exc)
        else:
            raise AssertionError("expected failure")
    assert "latest_ym=202610" not in caplog.text
    assert "inserted_rows=123" not in caplog.text
    assert "완료:" not in caplog.text
    assert "boom" in caplog.text
    assert popen_kwargs["start_new_session"] is True
    assert popen_kwargs["stderr"] is job.subprocess.STDOUT


def test_run_once_stop_event_terminates_child_and_returns_stopped(monkeypatch, caplog):
    event = threading.Event()
    fake_output(monkeypatch, "stopped")

    class Child:
        returncode = None
        pid = 123

        def poll(self):
            return self.returncode

        def wait(self):
            self.returncode = -15

    child = Child()
    signals = []
    monkeypatch.setattr(job.subprocess, "Popen", lambda *args, **kwargs: child)
    monkeypatch.setattr(job.os, "getpgid", lambda pid: pid)
    def killpg(pgid, signal):
        signals.append((pgid, signal))
        child.returncode = -15

    monkeypatch.setattr(job.os, "killpg", killpg)
    event.set()

    with caplog.at_level(logging.INFO):
        result = job._run_once(event)

    assert result == "stopped"
    assert "중지됨" in caplog.text
    assert signals == [(123, 15)]


def test_run_once_stop_grace_polls_with_sleep(monkeypatch):
    event = threading.Event()
    sleeps = []
    fake_output(monkeypatch, "stopped")

    class Child:
        returncode = None
        pid = 123
        polls = 0

        def poll(self):
            self.polls += 1
            if self.polls > 2:
                self.returncode = -15
            return self.returncode

        def wait(self):
            self.returncode = -15

    child = Child()
    monkeypatch.setattr(job.subprocess, "Popen", lambda *args, **kwargs: child)
    monkeypatch.setattr(job.os, "getpgid", lambda pid: pid)
    monkeypatch.setattr(job.os, "killpg", lambda pgid, signal: None)
    monkeypatch.setattr(job.time, "sleep", lambda seconds: sleeps.append(seconds))
    event.set()

    assert job._run_once(event) == "stopped"
    assert sleeps == [0.2]


def test_enabled_loop_runs_at_scheduled_time(monkeypatch):
    monkeypatch.setenv("NPS_WORKPLACE_JOB_ENABLED", "1")
    event = threading.Event()
    calls = []
    monkeypatch.setattr(job, "_seconds_until_run", lambda now: 0)
    monkeypatch.setattr(job, "_run_once", lambda stop_event: calls.append("run"))
    waits = iter([False, True])
    monkeypatch.setattr(event, "wait", lambda timeout: next(waits))
    job.run_scheduler_loop(event)
    assert calls == ["run"]
