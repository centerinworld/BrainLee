from datetime import datetime

import scheduler


def test_restart_at_20261130_2027_waits_for_finality_then_runs_once():
    assert not scheduler._feature_snapshot_recovery_due(
        datetime(2026, 11, 30, 20, 27), "2026-10-30"
    )
    assert scheduler._feature_snapshot_recovery_due(
        datetime(2026, 11, 30, 20, 30), "2026-10-30"
    )
    assert not scheduler._feature_snapshot_recovery_due(
        datetime(2026, 12, 1, 20, 30), "2026-11-30"
    )


def test_failed_build_remains_due_for_next_evening_without_tight_retry():
    assert scheduler._feature_snapshot_recovery_due(
        datetime(2026, 12, 1, 20, 30), "2026-10-30"
    )
    assert not scheduler._feature_snapshot_recovery_due(
        datetime(2026, 12, 1, 20, 29), "2026-10-30"
    )


def test_monthly_loop_recovers_after_db_read_error(monkeypatch):
    scheduler_instance = scheduler.CollectionScheduler()
    waits = []
    connections = iter([RuntimeError("temporary DB outage"), object()])

    class FakeConnection:
        def execute(self, query):
            assert query == "SELECT MAX(snapshot_date)::text FROM strategy_feature_snapshot"
            return self

        def fetchone(self):
            return ("2026-10-30",)

        def close(self):
            pass

    def connect(**kwargs):
        assert kwargs == {"readonly": True, "timeout": 30}
        connection = next(connections)
        if isinstance(connection, Exception):
            raise connection
        return FakeConnection()

    def wait_secs(seconds):
        waits.append(seconds)

    def run_job(name, job):
        assert name == "월간피처스냅샷"
        job()
        scheduler_instance._stop_event.set()

    monkeypatch.setattr(scheduler, "connect_primary_db", connect)
    monkeypatch.setattr(scheduler_instance, "_wait_secs", wait_secs)
    monkeypatch.setattr(scheduler_instance, "_wait_until", lambda *args, **kwargs: None)
    monkeypatch.setattr(scheduler, "_feature_snapshot_recovery_due", lambda now, max_date: True)
    monkeypatch.setattr(scheduler, "_run_job_safe", run_job)
    monkeypatch.setattr(scheduler_instance, "_job_feature_snapshot_monthly", lambda: None)

    scheduler_instance._loop_feature_snapshot_monthly()

    assert waits == [180, 3600, 3600]
