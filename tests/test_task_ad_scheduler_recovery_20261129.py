"""Offline contract tests for startup recovery of restart-interrupted jobs."""

import sqlite3
from datetime import datetime

import scheduler


def _ledger(rows):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE collection_job_runs (run_id INTEGER, job_name TEXT, status TEXT, "
        "error TEXT, started_at TEXT, finished_at TEXT)"
    )
    conn.executemany(
        "INSERT INTO collection_job_runs VALUES (?, ?, ?, ?, ?, ?)", rows
    )
    return conn


def test_only_whitelisted_restart_interrupted_jobs_are_candidates(monkeypatch):
    now = datetime(2026, 11, 29, 12, 0, 0)
    conn = _ledger([
        (1, "HOT섹터블로그", "interrupted", "scheduler_restarted", "2026-11-29T11:00:00", None),
        (2, "가격커버리지백필", "interrupted", "scheduler_restarted", "2026-11-29T11:00:00", None),
    ])
    monkeypatch.setattr(scheduler, "_connect_ledger", lambda: conn)

    candidates = scheduler._startup_recovery_candidates(now)

    assert [name for name, _ in candidates] == ["HOT섹터블로그"]
    assert "가격커버리지백필" not in scheduler._STARTUP_RECOVERY_WHITELIST


def test_whitelist_methods_are_registered_scheduler_methods():
    for method_name, _interval in scheduler._STARTUP_RECOVERY_WHITELIST.values():
        assert callable(getattr(scheduler.CollectionScheduler, method_name, None))


def test_recent_success_suppresses_recovery(monkeypatch):
    now = datetime(2026, 11, 29, 12, 0, 0)
    conn = _ledger([
        (1, "AI주도섹터", "success", None, "2026-11-29T11:30:00", "2026-11-29T11:31:00"),
        (2, "AI주도섹터", "interrupted", "scheduler_restarted", "2026-11-29T11:45:00", None),
    ])
    monkeypatch.setattr(scheduler, "_connect_ledger", lambda: conn)

    assert scheduler._startup_recovery_candidates(now) == []


def test_recovery_runs_each_candidate_once_through_safe_path(monkeypatch):
    scheduler_instance = scheduler.CollectionScheduler()
    calls = []
    monkeypatch.setattr(scheduler, "_startup_recovery_candidates", lambda: [
        ("HOT섹터블로그", "_job_sector_blog"),
    ])
    monkeypatch.setattr(scheduler, "_precompute_memory_guard", lambda: True)
    monkeypatch.setattr(scheduler, "_run_job_safe", lambda name, fn: calls.append((name, fn)) or True)
    monkeypatch.setattr(scheduler_instance, "_wait_secs", lambda seconds: None)

    scheduler_instance._startup_recover_interrupted_jobs()

    assert [name for name, _ in calls] == ["HOT섹터블로그"]
