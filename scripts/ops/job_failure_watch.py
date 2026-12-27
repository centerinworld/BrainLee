#!/usr/bin/env python3
"""Read-only report of collection jobs that are repeatedly failing or stale."""
from __future__ import annotations

import argparse
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "data" / "collection_health.db"
DEFAULT_OUTPUT = ROOT / "research_outputs" / "job_failure_watch_latest.md"
FAILURE_STATUSES = {"failed", "error"}
SUCCESS_STATUSES = {"success", "closed_ok"}
DORMANT_AFTER_SECONDS = 14 * 24 * 60 * 60


def _parse_time(value: object) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _first_line(value: object) -> str:
    text = str(value or "").strip()
    return text.splitlines()[0].replace("|", r"\|") if text else "—"


def read_runs(db_path: Path) -> list[dict]:
    """Read the ledger without creating a journal, transaction, or other DB write."""
    uri = f"file:{Path(db_path).resolve()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """SELECT run_id, job_name, attempt, status, started_at, finished_at,
                      duration_seconds, error, details_json
                 FROM collection_job_runs
                 ORDER BY run_id"""
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _typical_interval_seconds(runs: list[dict]) -> float | None:
    times = [_parse_time(row.get("started_at")) for row in runs]
    times = sorted(t for t in times if t is not None)
    intervals = [(later - earlier).total_seconds() for earlier, later in zip(times, times[1:])]
    positive = [seconds for seconds in intervals if seconds > 0]
    return float(median(positive)) if positive else None


def _group_runs(runs: list[dict]) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in runs:
        grouped.setdefault(str(row["job_name"]), []).append(row)
    return grouped


def _ordered_runs(job_runs: list[dict]) -> list[dict]:
    return sorted(job_runs, key=lambda row: (row["run_id"], str(row.get("started_at") or "")))


def _last_run_time(row: dict) -> datetime | None:
    return _parse_time(row.get("started_at") or row.get("finished_at"))


def _is_dormant(job_runs: list[dict], now: datetime) -> bool:
    ordered = _ordered_runs(job_runs)
    last_run = _last_run_time(ordered[-1])
    if last_run is None or (now - last_run).total_seconds() <= DORMANT_AFTER_SECONDS:
        return False
    cutoff = now.timestamp() - DORMANT_AFTER_SECONDS
    return not any(
        str(row.get("status") or "").lower() in FAILURE_STATUSES
        and (run_time := _last_run_time(row)) is not None
        and run_time.timestamp() >= cutoff
        for row in ordered
    )


def summarize_dormant(runs: list[dict], now: datetime | None = None) -> list[dict]:
    """Return ledger jobs that have gone quiet without a recent failure."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    dormant = []
    for job_name, job_runs in _group_runs(runs).items():
        if not _is_dormant(job_runs, now):
            continue
        latest = _ordered_runs(job_runs)[-1]
        last_run = _last_run_time(latest)
        dormant.append({
            "job_name": job_name,
            "last_run": last_run.isoformat(timespec="seconds") if last_run else "—",
            "latest_status": latest.get("status") or "—",
        })
    return sorted(dormant, key=lambda row: row["job_name"])


def summarize(runs: list[dict], now: datetime | None = None) -> list[dict]:
    """Return only jobs meeting either alert rule, ranked by failure count/staleness."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    grouped = _group_runs(runs)

    alerts = []
    for job_name, job_runs in grouped.items():
        if _is_dormant(job_runs, now):
            continue
        ordered = _ordered_runs(job_runs)
        consecutive = 0
        latest_error = "—"
        for row in reversed(ordered):
            status = str(row.get("status") or "").lower()
            if status == "skipped_backoff":
                continue
            if status in FAILURE_STATUSES:
                consecutive += 1
                if latest_error == "—":
                    latest_error = _first_line(row.get("error"))
                continue
            break

        successes = [row for row in ordered if str(row.get("status") or "").lower() in SUCCESS_STATUSES]
        last_success = _parse_time(successes[-1].get("finished_at") or successes[-1].get("started_at")) if successes else None
        first_run = _parse_time(ordered[0].get("started_at"))
        age_start = last_success or first_run
        age_seconds = max(0.0, (now - age_start).total_seconds()) if age_start else None
        typical = _typical_interval_seconds(ordered)
        stale = bool(typical and age_seconds is not None and age_seconds > 2 * typical)
        if consecutive < 2 and not stale:
            continue
        latest = ordered[-1]
        ratio = age_seconds / typical if typical else 0.0
        alerts.append({
            "job_name": job_name,
            "consecutive_failures": consecutive,
            "latest_status": latest.get("status") or "—",
            "last_success": last_success.isoformat(timespec="seconds") if last_success else "never",
            "typical_interval_seconds": typical,
            "no_success_seconds": age_seconds,
            "stale": stale,
            "latest_error": latest_error if consecutive else _first_line(latest.get("error")),
            "rank_ratio": ratio,
        })
    return sorted(alerts, key=lambda row: (-row["consecutive_failures"], -row["rank_ratio"], row["job_name"]))


def _duration(seconds: float | None) -> str:
    if seconds is None or not math.isfinite(seconds):
        return "—"
    if seconds < 3600:
        return f"{seconds / 60:.1f}m"
    return f"{seconds / 3600:.1f}h"


def render_markdown(alerts: list[dict], checked_at: datetime, dormant: list[dict] | None = None) -> str:
    dormant = dormant or []
    lines = [
        "# Collection job failure watch",
        "",
        f"Read-only ledger report; checked at `{checked_at.isoformat(timespec='seconds')}`.",
        "",
        "| Job | Consecutive failures | Latest status | Last success | Typical interval | No success for | Latest error |",
        "|---|---:|---|---|---:|---:|---|",
    ]
    if not alerts:
        lines.append("| _(none)_ | 0 | — | — | — | — | No alerting jobs |")
    else:
        for row in alerts:
            lines.append(
                f"| {row['job_name']} | {row['consecutive_failures']} | {row['latest_status']} | "
                f"{row['last_success']} | {_duration(row['typical_interval_seconds'])} | "
                f"{_duration(row['no_success_seconds'])} | {row['latest_error']} |"
            )
    if dormant:
        lines.extend([
            "",
            "## Dormant / disabled jobs",
            "",
            "| Job | Last run | Latest status |",
            "|---|---|---|",
        ])
        lines.extend(f"| {row['job_name']} | {row['last_run']} | {row['latest_status']} |" for row in dormant)
    lines.extend(["", "Alert rules: at least 2 consecutive `failed`/`error` runs, or no success for more than twice the median run interval. `skipped_backoff` is ignored; `success` and `closed_ok` reset failure streaks. Jobs whose last run is older than 14 days with no failure in that window are listed as dormant/disabled.", ""])
    return "\n".join(lines)


def build_report(db_path: Path = DEFAULT_DB, output_path: Path = DEFAULT_OUTPUT, now: datetime | None = None) -> str:
    checked_at = now or datetime.now(timezone.utc)
    runs = read_runs(db_path)
    alerts = summarize(runs, checked_at)
    dormant = summarize_dormant(runs, checked_at)
    report = render_markdown(alerts, checked_at, dormant)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report, encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        report = build_report(args.db, args.output)
    except Exception as exc:  # noqa: BLE001 - an ops report must never fail its caller
        report = "# Collection job failure watch\n\n"
        report += f"Read-only ledger report could not be read: `{type(exc).__name__}: {exc}`\n"
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
    print(report, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
