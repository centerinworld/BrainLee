"""Backfill data-center memory price observations from Wayback snapshots.

The normal mode performs discovery/fetch/parse only and prints the planned
rows.  ``--apply`` is required before any PostgreSQL DDL or upsert.  Network
fetches are separated by at least two seconds, and CDX records are processed
in timestamp order so an interrupted run can resume with ``--from-timestamp``.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime
import json
import logging
import random
from pathlib import Path
import re
import sys
import time
from typing import Iterable
from uuid import uuid4

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import requests

from collectors.dram_spot_collector import upsert_memory_price_rows
from memory_price_items import normalize_memory_item
from db_compat import connect_primary_db
from memory_price_datacenter import (
    DRAM_SPOT_WAYBACK_URL,
    DRAMEXCHANGE_HOME_WAYBACK_URL,
    NAND_CONTRACT_WAYBACK_URL,
    parse_wayback_page,
)

logger = logging.getLogger(__name__)
CDX_URL = "http://web.archive.org/cdx/search/cdx"
DEFAULT_MAX_APPLY_ROWS = 1000
DEFAULT_PROGRESS_PATH = Path("research_outputs/memory_wayback_progress.json")
DEFAULT_STAGING_PATH = Path("research_outputs/memory_wayback_rows.csv")
RETRY_WAITS = (30.0, 60.0, 120.0, 300.0)
STAGING_FIELDS = ("price_date", "market", "segment", "item", "daily_high", "daily_low",
                  "session_high", "session_low", "session_avg", "session_change_pct",
                  "source_url", "source", "source_name", "price_date_source", "price_date_fallback")


class _PoliteRequester:
    """One rate limiter and bounded retry policy for CDX and page requests."""

    def __init__(self, session, *, min_interval: float = 6.0, max_retries: int = 6,
                 sleep_fn=time.sleep, monotonic_fn=time.monotonic, random_fn=random.random,
                 circuit_breaker_failures: int = 5, circuit_breaker_pause: float = 600.0) -> None:
        self.session = session
        self.min_interval = max(0.0, float(min_interval))
        self.max_retries = max(1, int(max_retries))
        self.sleep_fn = sleep_fn
        self.monotonic_fn = monotonic_fn
        self.random_fn = random_fn
        self.circuit_breaker_failures = max(1, int(circuit_breaker_failures))
        self.circuit_breaker_pause = max(0.0, float(circuit_breaker_pause))
        self.consecutive_failures = 0
        self._last_request: float | None = None

    def get(self, url: str, **kwargs):
        for attempt in range(self.max_retries + 1):
            if self._last_request is not None:
                remaining = self.min_interval - (self.monotonic_fn() - self._last_request)
                if remaining > 0:
                    self.sleep_fn(remaining + self.random_fn() * min(1.0, self.min_interval * 0.25))
            self._last_request = self.monotonic_fn()
            try:
                response = self.session.get(url, **kwargs)
                status = int(getattr(response, "status_code", 200))
                if status == 429 or status >= 500:
                    if attempt < self.max_retries - 1:
                        self._failure_pause(attempt)
                        continue
                response.raise_for_status()
                self.consecutive_failures = 0
                return response
            except requests.RequestException:
                self.consecutive_failures += 1
                if attempt >= self.max_retries - 1:
                    raise
                self._failure_pause(attempt)
        raise RuntimeError("Wayback request retry loop ended unexpectedly")

    def _failure_pause(self, attempt: int) -> None:
        if self.consecutive_failures >= self.circuit_breaker_failures:
            logger.warning("Wayback circuit breaker: pausing %.0fs after %d failures",
                           self.circuit_breaker_pause, self.consecutive_failures)
            self.sleep_fn(self.circuit_breaker_pause)
            self.consecutive_failures = 0
            return
        self.sleep_fn(RETRY_WAITS[min(attempt, len(RETRY_WAITS) - 1)])


def list_cdx_snapshots(
    original_url: str,
    *,
    session=requests,
    from_year: int = 2020,
    to_year: int | None = None,
    limiter: _PoliteRequester | None = None,
    collapse: str = "digest",
    max_snapshots: int | None = None,
) -> list[dict]:
    """Return deduplicated CDX snapshots in timestamp order."""
    params = {
        "url": original_url,
        "output": "json",
        "fl": "timestamp,original,statuscode,mimetype,digest",
        "filter": ["statuscode:200", "mimetype:text/html"],
        "collapse": collapse,
        "from": str(from_year),
    }
    if to_year is not None:
        params["to"] = str(to_year)
    requester = limiter or _PoliteRequester(session, min_interval=6.0)
    response = requester.get(CDX_URL, params=params, timeout=30)
    payload = response.json()
    if not payload:
        return []
    if isinstance(payload[0], list):
        headers, records = payload[0], payload[1:]
        snapshots = [dict(zip(headers, record)) for record in records]
    else:
        snapshots = payload
    snapshots = sorted(
        [row for row in snapshots if str(row.get("statuscode", "200")) == "200"],
        key=lambda row: str(row.get("timestamp", "")),
    )
    if max_snapshots and len(snapshots) > max_snapshots:
        # Retain one representative per ISO week first, then fill remaining
        # capacity chronologically. This gives a useful long-run shape while
        # still allowing dense recent history when the cap is small.
        weekly: dict[str, dict] = {}
        for row in snapshots:
            stamp = str(row.get("timestamp", ""))[:8]
            try:
                key = date.fromisoformat(f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}").isocalendar()[:2]
                week = f"{key[0]}-{key[1]:02d}"
            except ValueError:
                continue
            weekly.setdefault(week, row)
        chosen = list(weekly.values())[:max_snapshots]
        if len(chosen) < max_snapshots:
            chosen_keys = {str(x.get("timestamp")) for x in chosen}
            chosen.extend(x for x in snapshots if str(x.get("timestamp")) not in chosen_keys)
            chosen = chosen[:max_snapshots]
        snapshots = sorted(chosen, key=lambda row: str(row.get("timestamp", "")))
    return snapshots


def raw_snapshot_url(snapshot: dict) -> str:
    timestamp = snapshot["timestamp"]
    original = snapshot.get("original") or snapshot.get("url")
    return f"http://web.archive.org/web/{timestamp}id_/{original}"


def fetch_snapshot_pages(
    snapshots: Iterable[dict],
    *,
    session=requests,
    sleep_seconds: float = 2.1,
    limiter: _PoliteRequester | None = None,
) -> Iterable[tuple[dict, str]]:
    """Yield raw pages with a minimum polite gap between requests."""
    requester = limiter or _PoliteRequester(session, min_interval=max(6.0, sleep_seconds))
    for snapshot in snapshots:
        url = raw_snapshot_url(snapshot)
        try:
            response = requester.get(url, timeout=45, headers={"User-Agent": "stock-dashboard memory-price backfill"})
        except requests.RequestException as exc:
            logger.warning("skip failed Wayback snapshot %s: %s", url, exc)
            continue
        yield snapshot, response.text


def collect_network_rows(
    *,
    from_year: int = 2025,
    to_year: int | None = None,
    from_timestamp: str | None = None,
    sleep_seconds: float = 6.0,
    session=requests,
    progress_path: str | Path = DEFAULT_PROGRESS_PATH,
    staging_path: str | Path = DEFAULT_STAGING_PATH,
    max_snapshots: int | None = None,
) -> tuple[list[dict], dict[str, int]]:
    progress_file = Path(progress_path)
    staging_file = Path(staging_path)
    progress_file.parent.mkdir(parents=True, exist_ok=True)
    staging_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        progress = json.loads(progress_file.read_text(encoding="utf-8")) if progress_file.exists() else {}
    except (OSError, ValueError):
        logger.warning("invalid progress file; starting a new run: %s", progress_file)
        progress = {}
    progress.setdefault("done", {})
    progress.setdefault("parsed_row_counts", {})
    if not staging_file.exists():
        with staging_file.open("w", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=STAGING_FIELDS).writeheader()
    staged_keys = set()
    with staging_file.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            staged_keys.add((row.get("price_date"), row.get("market"), row.get("item")))
    all_rows: list[dict] = []
    counts: dict[str, int] = {}
    limiter = _PoliteRequester(session, min_interval=max(6.0, sleep_seconds))
    sources = (("dram", DRAM_SPOT_WAYBACK_URL, "digest"),
               ("nand", NAND_CONTRACT_WAYBACK_URL, "digest"),
               ("dramexchange", DRAMEXCHANGE_HOME_WAYBACK_URL, "timestamp:8"))
    for market, original, collapse in sources:
        snapshots = list_cdx_snapshots(original, session=session, from_year=from_year, to_year=to_year,
                                       limiter=limiter, collapse=collapse,
                                       max_snapshots=max_snapshots if market == "dramexchange" else None)
        if from_timestamp:
            snapshots = [s for s in snapshots if str(s.get("timestamp", "")) >= from_timestamp]
        counts[f"{market}_snapshots"] = len(snapshots)
        parsed = 0
        skipped = 0
        for snapshot, html in fetch_snapshot_pages(snapshots, session=session, sleep_seconds=sleep_seconds, limiter=limiter):
            snapshot_key = raw_snapshot_url(snapshot)
            if snapshot_key in progress["done"]:
                skipped += 1
                continue
            rows = parse_wayback_page(
                html,
                captured_at=str(snapshot["timestamp"]),
                source_url=original,
                source_name=f"Internet Archive Wayback / {'DRAMeXchange' if market == 'dramexchange' else 'TrendForce'} ({snapshot['timestamp']})",
            )
            with staging_file.open("a", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=STAGING_FIELDS)
                for row in rows:
                    row = dict(row)
                    row["item"], row["segment"] = normalize_memory_item(
                        row.get("item", ""), market=row.get("market"), segment=row.get("segment") or "spot"
                    )
                    key = (row.get("price_date"), row.get("market"), row.get("item"))
                    if key in staged_keys:
                        continue
                    writer.writerow({field: row.get(field) for field in STAGING_FIELDS})
                    staged_keys.add(key)
                    all_rows.append(row)
            parsed += len(rows)
            progress["done"][snapshot_key] = {"timestamp": snapshot.get("timestamp"), "url": snapshot_key,
                                                "parsed_rows": len(rows)}
            progress["parsed_row_counts"][snapshot_key] = len(rows)
            progress_file.write_text(json.dumps(progress, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        counts[f"{market}_rows"] = parsed
        counts[f"{market}_skipped"] = skipped
    return all_rows, counts


def load_staging_rows(path: str | Path = DEFAULT_STAGING_PATH) -> list[dict]:
    """Load and type-normalize the resumable local staging CSV."""
    result = []
    with Path(path).open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            for field in ("daily_high", "daily_low", "session_high", "session_low", "session_avg", "session_change_pct"):
                if row.get(field) in (None, ""):
                    row[field] = None
                else:
                    row[field] = float(row[field])
            row["price_date_fallback"] = row.get("price_date_fallback", "").lower() == "true"
            row["item"], row["segment"] = normalize_memory_item(
                row.get("item", ""), market=row.get("market"), segment=row.get("segment") or "spot"
            )
            result.append(row)
    return result


def stage_rows(rows: Iterable[dict], path: str | Path = DEFAULT_STAGING_PATH) -> int:
    """Append normalized rows to the local, deduplicated staging CSV."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = set()
    if target.exists():
        with target.open(newline="", encoding="utf-8") as handle:
            existing = {(row.get("price_date"), row.get("market"), row.get("item")) for row in csv.DictReader(handle)}
    new_rows = 0
    with target.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=STAGING_FIELDS)
        if target.stat().st_size == 0:
            writer.writeheader()
        for row in rows:
            row = dict(row)
            row["item"], row["segment"] = normalize_memory_item(
                row.get("item", ""), market=row.get("market"), segment=row.get("segment") or "spot"
            )
            key = (row.get("price_date"), row.get("market"), row.get("item"))
            if key in existing:
                continue
            writer.writerow({field: row.get(field) for field in STAGING_FIELDS})
            existing.add(key)
            new_rows += 1
    return new_rows


def _gap_report_rows(db_rows: Iterable[dict], staging_rows: Iterable[dict]) -> list[dict]:
    aliases = {
        "DDR5 16Gb 4800/5600": ("DDR5 16Gb (2Gx8) 4800/5600",),
        "DDR5 16Gb eTT": ("DDR5 16Gb (2Gx8) eTT",),
        "DDR4 16Gb 3200": ("DDR4 16Gb (2Gx8) 3200",),
        "MLC 64Gb": ("MLC 64Gb", "MLC 64Gb 8GBx8"),
        "TLC 512Gb wafer": ("TLC 512Gb", "TLC 512Gb wafer"),
        "DDR5 RDIMM 32GB": ("DDR5 RDIMM 32GB", "DDR5 RDIMM 32GB 4800/5600"),
    }
    all_rows = list(db_rows) + list(staging_rows)
    output = []
    for label, names in aliases.items():
        dates = sorted({str(row.get("price_date"))[:10] for row in all_rows if str(row.get("item")) in names and row.get("price_date")})
        gaps = sorted(((date.fromisoformat(right) - date.fromisoformat(left)).days for left, right in zip(dates, dates[1:])), reverse=True)
        output.append({"item": label, "first_date": dates[0] if dates else None, "last_date": dates[-1] if dates else None,
                       "points": len(dates), "largest_gaps_days": gaps[:5]})
    return output


def gap_report(*, staging_path: str | Path = DEFAULT_STAGING_PATH, conn=None) -> list[dict]:
    owns_conn = conn is None
    db_rows = []
    if conn is None:
        try:
            conn = connect_primary_db(timeout=30, readonly=True)
        except Exception as exc:
            logger.warning("gap report database unavailable; staging-only: %s", exc)
            conn = None
    if conn is not None:
        try:
            result = conn.execute("SELECT price_date, item FROM memory_price_daily").fetchall()
            db_rows = [{"price_date": row[0], "item": row[1]} for row in result]
        except Exception as exc:
            logger.warning("gap report table unavailable; staging-only: %s", exc)
        finally:
            if owns_conn:
                conn.close()
    staging_rows = load_staging_rows(staging_path) if Path(staging_path).exists() else []
    report = _gap_report_rows(db_rows, staging_rows)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return report


def _date_from_fixture(path: Path, html: str) -> str | None:
    match = re.search(r"(?:^|[^\d])(20\d{6})(?:[^\d]|$)", path.stem)
    if match:
        raw = match.group(1)
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    match = re.search(r"dateModified\"\s*:\s*\"(20\d\d-\d\d-\d\d)", html)
    if match:
        return match.group(1)
    match = re.search(r"Last\s+Update\s*:?\s*(20\d\d-\d\d-\d\d)", html, re.I)
    if match:
        return match.group(1)
    match = re.search(r"Last\s+Update\s*:?\s*([A-Za-z]{3})\.?\s*(\d{1,2})[ ,]+(20\d\d)", html, re.I)
    if match:
        months = {name: index for index, name in enumerate(
            ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
        )}
        month = months.get(match.group(1).lower()[:3])
        if month:
            return date(int(match.group(3)), month, int(match.group(2))).isoformat()
    return None


def collect_fixture_rows(fixture_dir: str | Path) -> list[dict]:
    """Parse saved HTML fixtures without network access."""
    root = Path(fixture_dir)
    rows: list[dict] = []
    for path in sorted(root.glob("*.html")):
        html = path.read_text(encoding="utf-8", errors="ignore")
        captured = _date_from_fixture(path, html)
        if not captured:
            logger.warning("skip fixture without capture date: %s", path)
            continue
        if "dramexchange" in path.name.lower():
            market_url = DRAMEXCHANGE_HOME_WAYBACK_URL
        elif "flash" in path.name.lower() or "nand" in path.name.lower():
            market_url = NAND_CONTRACT_WAYBACK_URL
        else:
            market_url = DRAM_SPOT_WAYBACK_URL
        rows.extend(parse_wayback_page(
            html,
            captured_at=captured,
            source_url=market_url,
            source_name=f"offline Wayback fixture: {path.name}",
        ))
    return rows


def _ensure_write_audit_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memory_price_write_audit (
            run_id TEXT NOT NULL,
            table_name TEXT NOT NULL,
            row_key TEXT NOT NULL,
            approval_ref TEXT NOT NULL,
            before_json TEXT,
            after_json TEXT NOT NULL,
            verification_status TEXT NOT NULL DEFAULT 'pending',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            verified_at TIMESTAMP,
            PRIMARY KEY (run_id, table_name, row_key)
        )
        """
    )


def _read_daily_row(conn, row: dict):
    return conn.execute(
        """SELECT price_date, market, segment, item, daily_high, daily_low,
                  session_high, session_low, session_avg, session_change_pct,
                  source_url, source
           FROM memory_price_daily WHERE price_date=? AND market=? AND item=?""",
        (row["price_date"], row["market"], row["item"]),
    ).fetchone()


def _row_json(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)


def _daily_row_dict(row) -> dict | None:
    if row is None:
        return None
    columns = ("price_date", "market", "segment", "item", "daily_high", "daily_low",
               "session_high", "session_low", "session_avg", "session_change_pct", "source_url", "source")
    return dict(zip(columns, row))


def _same_value(expected, actual) -> bool:
    if expected is None:
        return actual is None
    if isinstance(expected, (int, float)):
        try:
            return float(expected) == float(actual)
        except (TypeError, ValueError):
            return False
    return str(expected) == str(actual)


def _verify_daily_rows(conn, rows: list[dict]) -> None:
    columns = ("price_date", "market", "segment", "item", "daily_high", "daily_low",
               "session_high", "session_low", "session_avg", "session_change_pct", "source_url", "source")
    for row in rows:
        actual = _read_daily_row(conn, row)
        if actual is None:
            raise RuntimeError(f"post-write readback missing {row['price_date']}/{row['market']}/{row['item']}")
        actual_map = dict(zip(columns, actual))
        expected = {**row, "source": row.get("source", "wayback")}
        for column in columns:
            if not _same_value(expected.get(column), actual_map.get(column)):
                raise RuntimeError(f"post-write readback mismatch {row['price_date']}/{row['market']}/{row['item']} field={column}")


def _apply_rows(
    rows: list[dict],
    *,
    approval_ref: str,
    max_rows: int,
    conn=None,
) -> int:
    if not approval_ref.strip():
        raise ValueError("--approval-ref is required with --apply")
    if max_rows < 1:
        raise ValueError("--max-rows must be positive")
    if len(rows) > max_rows:
        raise ValueError(f"refusing {len(rows)} rows; --max-rows is {max_rows}")
    owns_conn = conn is None
    conn = conn or connect_primary_db(timeout=30)
    run_id = f"memory_wayback_{date.today().isoformat()}_{uuid4().hex}"
    try:
        # Ensure the target exists before taking the explicit transaction.
        from collectors.dram_spot_collector import ensure_memory_price_daily_table
        ensure_memory_price_daily_table(conn)
        _ensure_write_audit_table(conn)
        conn.execute("BEGIN")
        for row in rows:
            before = _read_daily_row(conn, row)
            conn.execute(
                """INSERT INTO memory_price_write_audit
                   (run_id, table_name, row_key, approval_ref, before_json, after_json)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (run_id, "memory_price_daily", f"{row['price_date']}|{row['market']}|{row['item']}",
                 approval_ref.strip(), json.dumps(_daily_row_dict(before), default=str), _row_json(row)),
            )
        # The actual upsert is kept together with the audit rows in one transaction.
        upsert_memory_price_rows(conn, rows)
        _verify_daily_rows(conn, rows)
        conn.commit()
        # A separate read-only connection is the independent post-commit readback.
        verify_conn = connect_primary_db(timeout=30, readonly=True) if owns_conn else conn
        try:
            _verify_daily_rows(verify_conn, rows)
        finally:
            if owns_conn:
                verify_conn.close()
        conn.execute(
            "UPDATE memory_price_write_audit SET verification_status='verified', verified_at=? WHERE run_id=?",
            (datetime.now().replace(microsecond=0), run_id),
        )
        conn.commit()
        return len(rows)
    except Exception:
        conn.rollback()
        raise
    finally:
        if owns_conn:
            conn.close()


def run(rows: list[dict], *, apply: bool = False, confirm_apply: bool = False,
        approval_ref: str = "", max_rows: int = DEFAULT_MAX_APPLY_ROWS, conn=None) -> int:
    # Deduping here makes a resumed CDX run deterministic before the database
    # primary key handles the same guarantee at write time.
    unique = {(r["price_date"], r["market"], r["item"]): r for r in rows}
    rows = list(unique.values())
    if not apply:
        print(json.dumps({"dry_run": True, "planned_rows": len(rows)}, ensure_ascii=False))
        return len(rows)
    if not confirm_apply:
        raise ValueError("--confirm-apply is required with --apply")
    count = _apply_rows(rows, approval_ref=approval_ref, max_rows=max_rows, conn=conn)
    print(json.dumps({"dry_run": False, "upserted_rows": count, "approval_ref": approval_ref}, ensure_ascii=False))
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Wayback backfill for data-center memory price observations")
    parser.add_argument("--fixture-dir", help="offline saved HTML directory; skips CDX/network")
    parser.add_argument("--from-year", type=int, default=2020)
    parser.add_argument("--to-year", type=int)
    parser.add_argument("--from-timestamp", help="resume after/begin at this CDX timestamp")
    parser.add_argument("--sleep-seconds", type=float, default=6.0)
    parser.add_argument("--max-snapshots", type=int, help="cap DRAMeXchange home snapshots after weekly-density selection")
    parser.add_argument("--progress-file", default=str(DEFAULT_PROGRESS_PATH))
    parser.add_argument("--staging-file", default=str(DEFAULT_STAGING_PATH))
    parser.add_argument("--gap-report", action="store_true", help="print major-item date coverage and largest gaps")
    parser.add_argument("--apply", action="store_true", help="write rows to PostgreSQL; default is dry-run")
    parser.add_argument("--confirm-apply", action="store_true", help="explicitly confirm the approved write")
    parser.add_argument("--approval-ref", default="", help="non-empty approval/audit reference for --apply")
    parser.add_argument("--max-rows", type=int, default=DEFAULT_MAX_APPLY_ROWS,
                        help=f"hard row cap for --apply (default: {DEFAULT_MAX_APPLY_ROWS})")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    if args.gap_report:
        gap_report(staging_path=args.staging_file)
        return 0
    if args.apply:
        rows = load_staging_rows(args.staging_file)
        counts = {"staging_rows": len(rows)}
    elif args.fixture_dir:
        rows = collect_fixture_rows(args.fixture_dir)
        stage_rows(rows, args.staging_file)
        counts = {"fixture_rows": len(rows)}
    else:
        rows, counts = collect_network_rows(
            from_year=args.from_year,
            to_year=args.to_year,
            from_timestamp=args.from_timestamp,
            sleep_seconds=max(6.0, args.sleep_seconds),
            progress_path=args.progress_file,
            staging_path=args.staging_file,
            max_snapshots=args.max_snapshots,
        )
    print(json.dumps(counts, ensure_ascii=False))
    return 0 if run(rows, apply=args.apply, confirm_apply=args.confirm_apply,
                    approval_ref=args.approval_ref, max_rows=args.max_rows) >= 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

