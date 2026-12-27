#!/usr/bin/env python3
"""Sleep until something needs Claude, print why, exit.

Replaces the hourly "queue check" prompt: polling here costs no model tokens.
Read-only. Run in the background; the exit is the wake-up signal.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "research_outputs" / "claude_ops_wait.json"
LEDGER = ROOT / "data" / "collection_health.db"
QUEUE = ROOT / "research_outputs" / "WORK_QUEUE.md"
POLL_SECONDS = 600
HEARTBEAT_SECONDS = 3 * 3600
SWAP_LIMIT_MB = 3 * 1024
SERVER_LIMIT_MB = 3 * 1024


def new_failures(since: str, seen: set[int]) -> list[tuple]:
    conn = sqlite3.connect(LEDGER, timeout=10)
    try:
        rows = conn.execute(
            "SELECT rowid,job_name,status,started_at,substr(coalesce(error,''),1,160) "
            "FROM collection_job_runs WHERE status IN ('failed','interrupted') "
            "AND coalesce(finished_at,started_at)>=? ORDER BY started_at",
            (since,),
        ).fetchall()
    finally:
        conn.close()
    return [row for row in rows if row[0] not in seen]


def new_gems_failures(since: str) -> list[str]:
    """Failed Gemini research runs; replaces polling the run table every 30 minutes."""
    env = dict(
        line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    for key, value in env.items():
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))
    sys.path[:0] = [p for p in (str(ROOT), str(ROOT / "runtime_pg_bootstrap")) if p not in sys.path]
    from db_compat import connect_primary_db

    conn = connect_primary_db(timeout=15, readonly=True)
    try:
        rows = conn.execute(
            "SELECT id,topic_key,substr(coalesce(error,''),1,120) FROM gems_topic_research_runs "
            "WHERE status='failed' AND finished_at>=? ORDER BY id",
            (since.replace("T", " "),),  # this table stores a space separator
        ).fetchall()
    finally:
        conn.close()
    return [f"gems run {r[0]} {r[1]} failed: {r[2]}" for r in rows]


LANES_QUEUE = Path("/Users/brainlee/.claude/jobs/88142915/tmp/queue")
LANES_IDLE_SECONDS = 30 * 60


def lanes_empty() -> bool:
    """True when no Codex job is queued, backlogged or running (lanes would sit idle)."""
    return not any(LANES_QUEUE.glob(pattern) for pattern in ("*.job", "running/*.job", "backlog/*.job"))


def swap_used_mb() -> float:
    out = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True).stdout
    match = re.search(r"used = ([\d.]+)M", out)
    return float(match.group(1)) if match else 0.0


def server_footprint_mb() -> float | None:
    """None when nothing listens on :8000."""
    pids = subprocess.run(["lsof", "-tiTCP:8000", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
    if not pids:
        return None
    out = subprocess.run(["footprint", pids[0]], capture_output=True, text=True).stdout
    match = re.search(r"Footprint: ([\d.]+) (KB|MB|GB)", out)
    if not match:
        return 0.0
    return float(match.group(1)) * {"KB": 1 / 1024, "MB": 1, "GB": 1024}[match.group(2)]


def main() -> None:
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    now = datetime.now().isoformat(timespec="seconds")
    since = state.get("since", now)
    seen = set(state.get("seen", []))
    # Resource alerts fire once, then stay quiet until the value recovers.
    alerted = set(state.get("alerted", []))
    gems_seen = set(state.get("gems", []))
    started = time.time()
    server_down = 0
    idle_since: float | None = None
    idle_alerted = False
    while True:
        reasons: list[str] = []
        try:
            failures = new_failures(since, seen)
            for row in failures:
                reasons.append("job " + " | ".join(str(v) for v in row[1:]))
                seen.add(row[0])
            for text in new_gems_failures(since):
                if text not in gems_seen:
                    reasons.append(text)
                    gems_seen.add(text)
            open_items = [l for l in QUEUE.read_text(encoding="utf-8").splitlines() if l.startswith("- [ ]")]
            if open_items:
                reasons.append(f"open queue items: {len(open_items)}")
            if lanes_empty():
                idle_since = idle_since or time.time()
                if time.time() - idle_since >= LANES_IDLE_SECONDS and not idle_alerted:
                    reasons.append(f"lanes idle {int((time.time() - idle_since) / 60)} min: queue Codex work now")
                    idle_alerted = True
            else:
                idle_since, idle_alerted = None, False
            swap = swap_used_mb()
            footprint = server_footprint_mb()
            server_down = server_down + 1 if footprint is None else 0
            for key, bad, text in (
                ("swap", swap > SWAP_LIMIT_MB, f"swap {swap:.0f}MB"),
                ("footprint", (footprint or 0) > SERVER_LIMIT_MB, f"server footprint {footprint or 0:.0f}MB"),
                ("down", server_down >= 2, "nothing listening on :8000"),
            ):
                if bad and key not in alerted:
                    reasons.append(text)
                    alerted.add(key)
                elif not bad:
                    alerted.discard(key)
        except Exception as exc:  # a broken watcher must wake Claude, not sleep silently
            reasons.append(f"watcher error: {type(exc).__name__}: {exc}")
        if not reasons and time.time() - started >= HEARTBEAT_SECONDS:
            reasons.append("3h heartbeat: nothing needed attention (check lanes and backlog)")
        if reasons:
            STATE.write_text(
                json.dumps({"since": datetime.now().isoformat(timespec="seconds"),
                            "seen": sorted(seen)[-500:], "alerted": sorted(alerted),
                            "gems": sorted(gems_seen)[-100:]}),
                encoding="utf-8",
            )
            print("\n".join(reasons[:30]))
            return
        if "--once" in sys.argv:
            print("quiet")
            return
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
