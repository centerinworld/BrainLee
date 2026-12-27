"""Collect KIS top-of-book snapshots; dry-run by default.

This command writes raw response files in dry-run mode, but never writes the
database unless ``--apply`` and the explicit approval environment variable are
both present.  Scheduler wiring is intentionally a later, separately reviewed
change.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date
from pathlib import Path

from collectors.kis_orderbook_daily import RAW_ROOT, collect_many, load_universe
from db_utils import connect_stock_db
from kis_client import KISClient


APPROVAL = "user_approved_kis_orderbook_daily_apply_20261031"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--limit", type=int, default=0, help="0 means the full current universe")
    parser.add_argument("--raw-root", type=Path, default=RAW_ROOT)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply and os.environ.get("KIS_ORDERBOOK_APPLY_APPROVAL") != APPROVAL:
        raise SystemExit(f"refusing live orderbook write: KIS_ORDERBOOK_APPLY_APPROVAL={APPROVAL} required")

    conn = connect_stock_db()
    try:
        items = load_universe(conn, args.date)
        if args.limit:
            items = items[: max(0, args.limit)]
        client = KISClient()
        summary = collect_many(items, args.date, client.get_orderbook, raw_root=args.raw_root, conn=conn, dry_run=not args.apply)
    finally:
        conn.close()
    output = Path("research_outputs") / f"kis_orderbook_{'apply' if args.apply else 'dryrun'}_{args.date.replace('-', '')}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, default=str, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, ensure_ascii=False, indent=2))
    print(f"output={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
