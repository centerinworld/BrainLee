import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts" / "ops"))

import job_failure_watch as watch


def test_job_failure_watch_reads_temp_db_and_writes_ranked_report(tmp_path):
    db_path = tmp_path / "collection_health.db"
    output_path = tmp_path / "job_failure_watch_latest.md"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """CREATE TABLE collection_job_runs (
            run_id INTEGER PRIMARY KEY, job_name TEXT, attempt INTEGER, status TEXT,
            started_at TEXT, finished_at TEXT, duration_seconds REAL,
            error TEXT, details_json TEXT
        )"""
    )
    rows = [
        (1, "alpha", 1, "success", "2026-11-28T08:00:00+00:00", "2026-11-28T08:01:00+00:00", 60, None, "{}"),
        (2, "alpha", 1, "failed", "2026-11-28T09:00:00+00:00", "2026-11-28T09:01:00+00:00", 60, "first error\ntrace", "{}"),
        (3, "alpha", 1, "skipped_backoff", "2026-11-28T10:00:00+00:00", None, None, "backoff", "{}"),
        (4, "alpha", 1, "error", "2026-11-28T11:00:00+00:00", "2026-11-28T11:01:00+00:00", 60, "latest error\nmore detail", "{}"),
        (5, "beta", 1, "success", "2026-11-28T06:00:00+00:00", "2026-11-28T06:01:00+00:00", 60, None, "{}"),
        (6, "beta", 1, "success", "2026-11-28T11:00:00+00:00", "2026-11-28T11:01:00+00:00", 60, None, "{}"),
    ]
    conn.executemany("INSERT INTO collection_job_runs VALUES (?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    before = conn.execute("SELECT COUNT(*) FROM collection_job_runs").fetchone()[0]
    conn.close()

    checked_at = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    report = watch.build_report(db_path, output_path, checked_at)

    assert output_path.read_text(encoding="utf-8") == report
    assert "| alpha | 2 | error |" in report
    assert "latest error" in report
    assert "first error" not in report
    assert "| beta |" not in report
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM collection_job_runs").fetchone()[0] == before
    conn.close()


def test_dormant_jobs_are_separate_and_recent_failures_stay_in_alerts():
    checked_at = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    runs = [
        {"run_id": 1, "job_name": "disabled", "status": "success", "started_at": "2026-11-01T08:00:00+00:00"},
        {"run_id": 2, "job_name": "old-failure", "status": "failed", "started_at": "2026-11-01T08:00:00+00:00", "error": "old"},
        {"run_id": 3, "job_name": "recent-failure", "status": "failed", "started_at": "2026-11-20T08:00:00+00:00", "error": "recent"},
        {"run_id": 4, "job_name": "recent-failure", "status": "error", "started_at": "2026-11-21T08:00:00+00:00", "error": "latest"},
    ]

    dormant = watch.summarize_dormant(runs, checked_at)
    alerts = watch.summarize(runs, checked_at)
    report = watch.render_markdown(alerts, checked_at, dormant)

    assert [row["job_name"] for row in dormant] == ["disabled", "old-failure"]
    assert [row["job_name"] for row in alerts] == ["recent-failure"]
    assert report.index("| recent-failure |") < report.index("## Dormant / disabled jobs")
    assert "| disabled | 2026-11-01T08:00:00+00:00 | success |" in report
