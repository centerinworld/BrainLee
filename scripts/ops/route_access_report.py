#!/usr/bin/env python3
"""Report route access counters, optionally joined to a JSON route list."""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "data" / "route_access.db"
DEFAULT_ROUTES = ROOT / "data" / "routes.json"


def _route_keys(path: Path) -> set[tuple[str, str]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.get("routes", payload) if isinstance(payload, dict) else payload
    keys: set[tuple[str, str]] = set()
    for item in items if isinstance(items, list) else []:
        if isinstance(item, str):
            keys.add(("*", item))
        elif isinstance(item, dict) and item.get("path"):
            methods = item.get("methods", [item.get("method", "*")])
            if isinstance(methods, str):
                methods = [methods]
            keys.update((str(method).upper(), str(item["path"])) for method in methods)
    return keys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--routes-json", type=Path, default=DEFAULT_ROUTES)
    args = parser.parse_args()
    if not args.db.is_file():
        print(f"no route access database: {args.db}")
        return 0
    with sqlite3.connect(f"file:{args.db.resolve()}?mode=ro", uri=True) as conn:
        rows = conn.execute(
            "SELECT day, method, path, hits, last_seen "
            "FROM route_access_daily ORDER BY day, hits DESC, method, path"
        ).fetchall()
    if not args.routes_json.is_file():
        for day, method, path, hits, last_seen in rows:
            print(f"{day} {method:7} {hits:8} {last_seen} {path}")
        return 0
    known = _route_keys(args.routes_json)
    for day, method, path, hits, last_seen in rows:
        status = "known" if (method, path) in known or ("*", path) in known else "unlisted"
        print(f"{day} {method:7} {hits:8} {last_seen} {status:8} {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
