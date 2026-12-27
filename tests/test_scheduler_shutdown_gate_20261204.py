import threading

import scheduler


def test_sleeping_loop_woken_by_stop_does_not_start_job(monkeypatch):
    ran = []
    monkeypatch.setattr(scheduler, "_run_job_safe_claimed", lambda name, fn: ran.append(name) or True)
    inst = scheduler.CollectionScheduler()
    inst._started = True
    monkeypatch.setattr(scheduler, "_seconds_until", lambda *a, **k: 3600.0)
    thread = threading.Thread(target=inst._loop_disclosure, daemon=True)
    inst._wait_secs = lambda secs: None
    try:
        thread.start()
        inst.stop()
        thread.join(5)
        assert not thread.is_alive()
        assert ran == []
        assert scheduler._run_job_safe("x", lambda: None) is False
    finally:
        scheduler._SCHEDULER_STOPPING.clear()
    assert scheduler._run_job_safe("x", lambda: None) is True
    assert ran == ["x"]


def test_claim_rechecks_shutdown_after_claim_lock(monkeypatch):
    calls = []
    monkeypatch.setattr(scheduler, "_run_job_safe_claimed", lambda name, fn: calls.append(name) or True)
    scheduler._SCHEDULER_STOPPING.set()
    try:
        assert scheduler._run_job_safe("raced", lambda: None) is False
        assert calls == []
    finally:
        scheduler._SCHEDULER_STOPPING.clear()


def test_radar_loop_does_not_refresh_after_shutdown_wakeup(monkeypatch):
    refreshed = []
    inst = scheduler.CollectionScheduler()
    inst._stop_event.clear()
    inst._wait_secs = lambda _secs: inst._stop_event.set()
    monkeypatch.setattr(scheduler, "_SCHEDULER_STOPPING", threading.Event())
    monkeypatch.setattr("routes.market_radar.refresh_foreign_prices_sync", lambda: refreshed.append(True))
    inst._loop_radar_price_update()
    assert refreshed == []
