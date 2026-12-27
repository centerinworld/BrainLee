#!/usr/bin/env python3
"""Summarize api_rate_limiter caller audit JSONL files without writing anything."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=ROOT / "research_outputs" / "api_caller_audit")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--date", dest="day")
    group.add_argument("--days", type=int)
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser.parse_args()


def _files(directory: Path, day: str | None, days: int | None) -> list[Path]:
    if day:
        return [directory / f"{day}.jsonl"]
    if days is not None:
        if days < 1:
            return []
        today = date.today()
        return [directory / f"{today - timedelta(days=n):%Y-%m-%d}.jsonl" for n in range(days)]
    return sorted(directory.glob("*.jsonl"))


def main() -> int:
    args = _args()
    if not args.dir.is_dir():
        print(f"audit directory not found: {args.dir}", file=sys.stderr)
        return 2
    files = _files(args.dir, args.day, args.days)
    if not files or any(not path.is_file() for path in files):
        print("no audit files found", file=sys.stderr)
        return 2
    pair = Counter()
    quota = Counter()
    first = last = None
    malformed = 0
    valid = 0
    for path in files:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict) or not all(k in row for k in ("api", "caller", "ts")):
                        raise ValueError
                    pair[f"{row['api']}|{row['caller']}"] += 1
                    if row.get("api") == "DART":
                        quota[str(row.get("quota_key", "UNASSIGNED"))] += 1
                    ts = str(row["ts"])
                    first = ts if first is None or ts < first else first
                    last = ts if last is None or ts > last else last
                    valid += 1
                except (ValueError, TypeError, json.JSONDecodeError):
                    malformed += 1
    if valid == 0:
        print("no parseable audit lines", file=sys.stderr)
        return 2
    result = {"files": [str(p) for p in files], "api_caller_counts": dict(sorted(pair.items())),
              "dart_quota_key_counts": dict(sorted(quota.items())), "first_ts": first,
              "last_ts": last, "malformed_lines": malformed, "valid_lines": valid}
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    else:
        print(f"files: {len(files)}\nvalid_lines: {valid}\nmalformed_lines: {malformed}\nfirst_ts: {first}\nlast_ts: {last}")
        print("api|caller counts:")
        for key, count in sorted(pair.items()): print(f"  {key}: {count}")
        print("DART quota_key counts:")
        for key, count in sorted(quota.items()): print(f"  {key}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
