#!/usr/bin/env python3
"""Build a provenance-checked external overlay for an index with DB holes.

The primary store remains canonical.  The overlay is accepted only for dates
where both ``price_history`` and ``stock_price_daily`` have no observation, and
only after it reproduces the canonical close on a large overlapping sample.
This script is read-only; it writes one JSON file supplied by ``--out``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path

import yfinance as yf

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SYMBOL = "^KQ11"


def _iso(value: object) -> str:
    text = str(value)[:10]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def _sha256_series(series: dict[str, float]) -> str:
    encoded = json.dumps(series, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--symbol", default=DEFAULT_SYMBOL)
    ap.add_argument("--start", default="2020-03-01")
    ap.add_argument("--end", default="2022-10-31")
    ap.add_argument("--tolerance", type=float, default=1e-6)
    ap.add_argument("--min-overlap", type=int, default=200)
    args = ap.parse_args()

    import sys
    sys.path.insert(0, str(ROOT))
    from db_compat import connect_primary_db

    raw = yf.download(args.symbol, start=args.start, end=args.end,
                      progress=False, auto_adjust=False, threads=False)
    if raw is None or raw.empty:
        raise SystemExit(f"yfinance returned no rows for {args.symbol}")
    close = raw["Close"]
    if getattr(close, "ndim", 1) > 1:
        close = close.iloc[:, 0]
    series = {_iso(index): float(value) for index, value in close.items()
              if value is not None and math.isfinite(float(value)) and float(value) > 0}
    if not series:
        raise SystemExit("overlay series is empty after validation")

    conn = connect_primary_db(readonly=True)
    try:
        canonical_rows = conn.execute(
            """SELECT date, close FROM price_history
                WHERE stock_code=? AND date>=? AND date<=? AND close>0""",
            (args.symbol, args.start, args.end),
        ).fetchall()
        canonical = {_iso(day): float(value) for day, value in canonical_rows}
        daily_rows = conn.execute(
            """SELECT bas_dt, close_price FROM stock_price_daily
                WHERE stock_code=? AND bas_dt>=? AND bas_dt<=? AND close_price>0""",
            (args.symbol, args.start.replace("-", ""), args.end.replace("-", "")),
        ).fetchall()
        daily = {_iso(day): float(value) for day, value in daily_rows}
    finally:
        conn.close()

    compared = sorted(set(canonical) & set(series))
    diffs = [abs(series[day] / canonical[day] - 1.0) for day in compared if canonical[day]]
    max_rel = max(diffs) if diffs else None
    mean_rel = sum(diffs) / len(diffs) if diffs else None
    status = "ok" if (len(compared) >= args.min_overlap and max_rel is not None
                      and max_rel <= args.tolerance) else "failed"
    payload = {
        "symbol": args.symbol,
        "source": "yfinance:Close (auto_adjust=False)",
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "requested": {"start": args.start, "end": args.end},
        "series": series,
        "series_sha256": _sha256_series(series),
        "validation": {
            "status": status,
            "tolerance_relative": args.tolerance,
            "min_overlap_days": args.min_overlap,
            "overlap_days": len(compared),
            "max_relative_difference": max_rel,
            "mean_relative_difference": mean_rel,
            "canonical_source": "price_history.close",
            "canonical_days": len(canonical),
            "stock_price_daily_days": len(daily),
            "overlap_start": compared[0] if compared else None,
            "overlap_end": compared[-1] if compared else None,
        },
        "usage_rule": "fill only dates absent from both price_history and stock_price_daily",
        "read_only": True,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"out": str(out), "rows": len(series), "validation": payload["validation"]},
                     ensure_ascii=False, sort_keys=True))
    return 0 if status == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
