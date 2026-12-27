import types

import scheduler


def test_stockeasy_sync_backoff_is_24_hours():
    assert scheduler._STOCKEASY_SYNC_BACKOFF_BASE_SECONDS == 24 * 60 * 60
    assert scheduler._STOCKEASY_SYNC_BACKOFF_CAP_SECONDS == 24 * 60 * 60


def test_default_is_paused_and_explicit_zero_resumes(monkeypatch):
    monkeypatch.delenv("STOCKEASY_JOBS_PAUSED", raising=False)
    assert scheduler._stockeasy_paused() is True
    for v, expected in (("1", True), ("0", False), ("false", False), ("No", False), ("off", False), ("", True), ("yes", True)):
        monkeypatch.setenv("STOCKEASY_JOBS_PAUSED", v)
        assert scheduler._stockeasy_paused() is expected


def test_paused_job_is_not_run_and_resumed_job_runs(monkeypatch):
    ran = []
    monkeypatch.setattr(scheduler, "_run_job_safe", lambda name, fn: (ran.append(name), True)[1])
    s = types.SimpleNamespace()
    monkeypatch.setenv("STOCKEASY_JOBS_PAUSED", "1")
    assert scheduler.CollectionScheduler._run_stockeasy_job(s, "스탁이지동기화", lambda: None) is False and ran == []
    monkeypatch.setenv("STOCKEASY_JOBS_PAUSED", "0")
    assert scheduler.CollectionScheduler._run_stockeasy_job(s, "스탁이지동기화", lambda: None) is True and ran == ["스탁이지동기화"]


def test_paused_stockeasy_loops_are_not_registered(monkeypatch):
    jobs = [(name, object()) for name in ("기타", "스탁이지분석", "스탁이지주간", "스탁이지30분동기화")]
    monkeypatch.setenv("STOCKEASY_JOBS_PAUSED", "1")
    assert [name for name, _ in scheduler._filter_registered_jobs(jobs)] == ["기타"]
    monkeypatch.setenv("STOCKEASY_JOBS_PAUSED", "0")
    assert [name for name, _ in scheduler._filter_registered_jobs(jobs)] == [name for name, _ in jobs]


def test_stockeasy_sync_opens_circuit_after_three_failures_and_records_skips(monkeypatch):
    calls = []
    ledger = []
    monkeypatch.setenv("STOCKEASY_JOBS_PAUSED", "0")
    monkeypatch.setattr(scheduler, "_run_job_safe", lambda name, fn: calls.append(name) or False)
    monkeypatch.setattr(
        scheduler,
        "record_collection_outcome",
        lambda name, **kwargs: ledger.append((name, kwargs)),
    )
    subject = types.SimpleNamespace(_stockeasy_sync_backoff=scheduler._StockeasySyncBackoff())

    assert [scheduler.CollectionScheduler._run_stockeasy_job(subject, "스탁이지동기화", lambda: None) for _ in range(3)] == [False, False, False]
    assert scheduler.CollectionScheduler._run_stockeasy_job(subject, "스탁이지동기화", lambda: None) is False
    assert calls == ["스탁이지동기화"] * 3
    assert ledger[-1][0] == "스탁이지동기화"
    assert ledger[-1][1]["status"] == "skipped_backoff"


def test_stockeasy_sync_success_resets_circuit(monkeypatch):
    monkeypatch.setenv("STOCKEASY_JOBS_PAUSED", "0")
    monkeypatch.setattr(scheduler, "_run_job_safe", lambda name, fn: True)
    backoff = scheduler._StockeasySyncBackoff()
    backoff.failure_count = 3
    backoff.deadline = 0
    subject = types.SimpleNamespace(_stockeasy_sync_backoff=backoff)

    assert scheduler.CollectionScheduler._run_stockeasy_job(subject, "스탁이지동기화", lambda: None) is True
    assert backoff.failure_count == 0
    assert backoff.deadline is None
