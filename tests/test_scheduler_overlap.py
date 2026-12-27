from __future__ import annotations

import subprocess
import sys
import threading
import time
import logging

import scheduler


def _stub_job_bookkeeping(monkeypatch):
    monkeypatch.setattr(scheduler, "start_collection_run", lambda name, attempt=1: 1)
    monkeypatch.setattr(scheduler, "finish_collection_run", lambda *args, **kwargs: None)
    monkeypatch.setattr(scheduler, "evaluate_job_outputs", lambda name: [])
    monkeypatch.setattr(scheduler, "refresh_job_health_snapshot", lambda name, outputs: None)


def test_same_job_name_skips_overlap_and_releases_slot(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    _stub_job_bookkeeping(monkeypatch)
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def job():
        calls.append("started")
        entered.set()
        release.wait(timeout=2)

    first = threading.Thread(target=scheduler._run_job_safe, args=("offline-overlap", job))
    first.start()
    assert entered.wait(timeout=2)

    assert scheduler._run_job_safe("offline-overlap", job) is True
    assert calls == ["started"]
    assert "skipped_overlap" in caplog.text

    release.set()
    first.join(timeout=2)
    assert not first.is_alive()
    assert scheduler._run_job_safe("offline-overlap", lambda: calls.append("after")) is True
    assert calls == ["started", "after"]


def test_overlap_claim_covers_subprocess_launching_callable(monkeypatch):
    _stub_job_bookkeeping(monkeypatch)
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def subprocess_job():
        calls.append("started")
        entered.set()
        subprocess.run([sys.executable, "-c", "import time; time.sleep(0.05)"], check=True)
        release.wait(timeout=2)

    first = threading.Thread(target=scheduler._run_job_safe, args=("offline-subprocess", subprocess_job))
    first.start()
    assert entered.wait(timeout=2)
    time.sleep(0.01)

    assert scheduler._run_job_safe("offline-subprocess", subprocess_job) is True
    assert calls == ["started"]

    release.set()
    first.join(timeout=2)
    assert not first.is_alive()
