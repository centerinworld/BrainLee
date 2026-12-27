#!/usr/bin/env python3
"""Read-only Stockeasy active/sold lifecycle candidate audit.

The three JSON inputs are immutable audit artifacts.  This command never opens a
database and never writes an input or Stockeasy/holding/signal/mirror table.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path


REASONS = {
    "repairable": "complete_independent_sell_evidence",
    "held": "incomplete_snapshot",
}


def _load(path: Path) -> list[dict]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
        raise ValueError(f"{path}: expected a JSON array of objects")
    return value


def _key(row: dict) -> tuple[str, str, str]:
    return (str(row.get("strategy", "")), str(row.get("date", "")), str(row.get("stock_code", "")))


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def audit(candidates: list[dict], site: list[dict], replay: list[dict]) -> dict:
    # An event id is a global evidence identity. Reuse in either artifact is
    # ambiguous (and includes the site/replay double-counting failure mode).
    all_events = site + replay
    event_ids = [x.get("event_id") for x in all_events if x.get("event_id") not in (None, "")]
    duplicate_ids = {k for k, n in Counter(event_ids).items() if n > 1}
    candidate_counts = Counter()
    results = []
    for candidate in sorted(candidates, key=lambda x: _key(x)):
        key = _key(candidate)
        reasons: list[str] = []
        if not all(key):
            reasons.append("missing_candidate_key")
        if candidate.get("is_active") is not True or not candidate.get("sold_at"):
            reasons.append("contradictory_lifecycle")
        site_rows = [x for x in site if _key(x) == key]
        replay_rows = [x for x in replay if _key(x) == key]
        if any(x.get("stock_code") == candidate.get("stock_code") and _key(x) != key for x in all_events):
            reasons.append("mismatched_strategy_date")
        if len(site_rows) != 1 or len(replay_rows) != 1:
            reasons.append("incomplete_snapshot" if not site_rows or not replay_rows else "duplicate_event")
        rows = site_rows + replay_rows
        if any(not isinstance(x.get("event_id"), str) or not x.get("event_id") for x in rows):
            reasons.append("missing_event_id")
        if any(x.get("event_id") in duplicate_ids for x in rows):
            reasons.append("duplicate_event")
        if any(x.get("event") != "sell" for x in rows):
            reasons.append("contradictory_lifecycle")
        if any(_timestamp(x.get("timestamp")) is None for x in rows):
            reasons.append("missing_timestamp")
        if site_rows and site_rows[0].get("snapshot_complete") is not True:
            reasons.append("partial_site_snapshot")
        if replay_rows and replay_rows[0].get("independent") is not True:
            reasons.append("missing_independent_replay")
        if site_rows and site_rows[0].get("event_id") == replay_rows[0].get("event_id"):
            reasons.append("duplicate_event")
        timestamps = [_timestamp(x.get("timestamp")) for x in rows]
        if len(timestamps) == 2 and all(timestamps) and timestamps[0] > timestamps[1]:
            reasons.append("event_order_invalid")
        reasons = sorted(set(reasons))
        status = "repairable" if not reasons else "held"
        reason = REASONS[status] if not reasons else ";".join(reasons)
        results.append({"candidate_key": list(key), "status": status, "reason_code": reason})
        candidate_counts[status] += 1
    return {
        "read_only": True,
        "writes": 0,
        "candidate_key": ["strategy", "date", "stock_code"],
        "event_order": "site_timestamp <= replay_timestamp; both must be dated",
        "counts": {k: candidate_counts.get(k, 0) for k in ("repairable", "held")},
        "results": results,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidates", type=Path, required=True)
    p.add_argument("--site-evidence", type=Path, required=True)
    p.add_argument("--replay-evidence", type=Path, required=True)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    result = audit(_load(args.candidates), _load(args.site_evidence), _load(args.replay_evidence))
    payload = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
