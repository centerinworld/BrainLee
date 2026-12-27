#!/usr/bin/env python3
"""Read-only repair PLAN for US tickers blocked by `stored_adjustment_basis_differs_from_source`.

The daily sync (sync_us_daily_quotes_and_factors.py) refuses to overwrite a ticker whose stored
adjusted closes differ from the source by >2% on the same dates. Those tickers keep failing until
their *entire* stored history is rebuilt on the source's current adjustment basis (splits,
spin-offs, special dividends re-adjust the whole past).

This tool never writes to the DB. For each ticker it downloads the full source history and
classifies whether a clean full-history replacement is possible:

  already_ok        no >2% mismatch against the current source (stale blocked list)
  replace_full      source is an exact superset of stored dates, OHLC valid, no split-like jumps -> candidate
  manual_partial    source starts late / ends early / lacks stored dates (rows would be orphaned)
  manual_invalid    source has invalid OHLC rows or implausible jumps
  manual_no_source  source returned nothing

Output: research_outputs/us_basis_repair_plan_<date>.csv (+ .json summary).
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "ops"))

import math
import re

from us_price_integrity import (  # noqa: E402
    USPricePoint, large_price_events, overlap_basis_mismatches, valid_ohlc,
)

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

COVER_SLACK_DAYS = 7          # source may start up to a week after the first stored row
CONST_RATIO_CV = 0.002        # ratio considered constant when (max-min)/mean < 0.2%


def classify_ratio(ratios: list[float]) -> str:
    """Describe the stored/source ratio pattern over overlapping dates."""
    if not ratios:
        return "no_overlap"
    mean = statistics.mean(ratios)
    constant = (max(ratios) - min(ratios)) <= CONST_RATIO_CV * max(mean, 1e-9)
    if abs(mean - 1.0) <= 0.02 and constant:
        return "match"
    if constant:
        return "const_dividend_like" if 0.9 < mean < 1.15 else "const_split_like"
    return "varying"


def split_like_jumps(events: list[dict], tol: float = 0.015) -> list[dict]:
    """Large adjacent moves whose ratio is ~k or ~1/k (k=2..20): an unadjusted split signature.

    A genuine +/-30% market move rarely lands on an integer multiple, whereas a split missed by the
    source adjustment does (2:1 -> 0.5, 3:1 -> 0.333, 1:10 reverse -> 10, ...).
    """
    out = []
    for e in events:
        r = e["ratio"]
        for k in range(2, 21):
            if abs(r - 1.0 / k) <= tol / k or abs(r - k) <= tol * k:
                out.append(e)
                break
    return out


def sanitize_source(source: list[tuple]) -> tuple[list[tuple], dict]:
    """Drop malformed dates / non-finite values, de-duplicate and sort. Returns (rows, counters)."""
    bad_date = non_finite = dup = 0
    seen: dict[str, tuple] = {}
    for r in source:
        d = str(r[0])[:10]
        if not DATE_RE.match(d):
            bad_date += 1
            continue
        try:
            datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            bad_date += 1
            continue
        vals = r[1:5]
        if len(vals) < 4:
            non_finite += 1
            continue
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
            non_finite += 1
            continue
        if d in seen:
            dup += 1
        seen[d] = (d, *[float(v) for v in vals], *r[5:])
    return [seen[d] for d in sorted(seen)], {"bad_date": bad_date, "non_finite": non_finite, "duplicate": dup}


def plan_ticker(
    ticker: str,
    stored: list[tuple[str, float]],
    source: list[tuple[str, float, float, float, float]],
    ignore_split_like: bool = False,
) -> dict:
    """Pure decision function. stored=(date,close); source=(date,o,h,l,c[,volume]) ascending."""
    source, bad = sanitize_source(source)
    out = {"ticker": ticker, "stored_rows": len(stored), "source_rows": len(source),
           "source_bad_rows": sum(bad.values())}
    if not source:
        return {**out, "decision": "manual_no_source", "reason": "source returned no rows"}
    stored_dates = [d for d, _ in stored]
    s_min, s_max = (min(stored_dates), max(stored_dates)) if stored_dates else (None, None)
    src_dates = [r[0] for r in source]
    out.update(stored_min=s_min, stored_max=s_max, source_min=min(src_dates), source_max=max(src_dates))

    invalid = [r[0] for r in source if not valid_ohlc(r[1], r[2], r[3], r[4])]
    out["source_invalid_ohlc"] = len(invalid)
    out["source_missing_volume"] = sum(1 for r in source if len(r) < 6 or r[5] is None
                                       or (isinstance(r[5], float) and not math.isfinite(r[5])))

    old = {d: c for d, c in stored if c and c > 0}
    ratios = [old[r[0]] / r[4] for r in source if r[0] in old and r[4] > 0]
    out["ratio_pattern"] = classify_ratio(ratios)
    out["ratio_mean"] = round(statistics.mean(ratios), 6) if ratios else None

    src_set = set(src_dates)
    stored_only = [d for d in old if d not in src_set]
    out["stored_only_dates"] = len(stored_only)

    events = large_price_events([USPricePoint(r[0], r[4]) for r in source if r[4] > 0])
    out["source_large_jumps"] = len(events)
    split_events = split_like_jumps(events)
    out["source_split_like_jumps"] = len(split_events)

    # Re-verify the block still exists against the fresh source (blocked-json may be stale).
    still = overlap_basis_mismatches(
        [(d, c) for d, c in stored], [(r[0], r[4]) for r in source])
    out["still_mismatch_dates"] = len(still)
    if bad["bad_date"] or bad["non_finite"] or bad["duplicate"]:
        return {**out, "decision": "manual_invalid", "reason": f"malformed source rows {bad}"}
    if invalid:
        return {**out, "decision": "manual_invalid", "reason": f"{len(invalid)} invalid OHLC rows in source"}
    if s_min and datetime.strptime(min(src_dates), "%Y-%m-%d").date() > (
        datetime.strptime(s_min, "%Y-%m-%d").date() + timedelta(days=COVER_SLACK_DAYS)
    ):
        return {**out, "decision": "manual_partial",
                "reason": f"source starts {min(src_dates)} after stored start {s_min}"}
    if s_max and datetime.strptime(max(src_dates), "%Y-%m-%d").date() < (
        datetime.strptime(s_max, "%Y-%m-%d").date() - timedelta(days=COVER_SLACK_DAYS)
    ):
        return {**out, "decision": "manual_partial",
                "reason": f"source ends {max(src_dates)} before stored end {s_max}"}
    if stored_only:  # replace_full requires an exact superset: no stored row may be orphaned
        return {**out, "decision": "manual_partial",
                "reason": f"{len(stored_only)} stored dates absent from source (must archive/delete explicitly)"}
    if not ratios:
        return {**out, "decision": "manual_partial", "reason": "no overlapping dates between stored and source"}
    if split_events and not ignore_split_like:
        return {**out, "decision": "manual_invalid",
                "reason": f"{len(split_events)} split-like (integer-ratio) jumps in source"}
    if not still:
        return {**out, "decision": "already_ok", "reason": "no >2% same-date mismatch against current source"}
    return {**out, "decision": "replace_full",
            "reason": "source covers stored range; OHLC valid; no split-like jumps "
                      f"({len(events)} real large moves kept)"}


def _fetch_source(tickers: list[str]) -> dict[str, list[tuple]]:
    import yfinance as yf  # imported lazily: tests do not need the network

    result: dict[str, list[tuple]] = {}
    for i in range(0, len(tickers), 20):
        batch = tickers[i:i + 20]
        df = yf.download(batch, period="max", group_by="ticker", auto_adjust=True,
                         threads=True, progress=False)
        for tk in batch:
            try:
                sub = df[tk] if len(batch) > 1 else df
                sub = sub.dropna(subset=["Close"])
            except Exception:
                result[tk] = []
                continue
            rows = []
            for idx, r in sub.iterrows():
                try:
                    vol = r["Volume"] if "Volume" in r else None
                    rows.append((str(idx)[:10], float(r["Open"]), float(r["High"]), float(r["Low"]),
                                 float(r["Close"]), None if vol is None else float(vol)))
                except Exception:
                    continue
            result[tk] = rows
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--blocked-json", required=True, help="json list of {ticker, reason} (sync integrity_failures)")
    ap.add_argument("--only-reason", default="stored_adjustment_basis_differs_from_source")
    ap.add_argument("--out-dir", default=str(ROOT / "research_outputs"))
    args = ap.parse_args()

    blocked = json.load(open(args.blocked_json, encoding="utf-8"))
    tickers = sorted({b["ticker"] for b in blocked if b.get("reason") == args.only_reason})
    from db_compat import connect_primary_db  # read-only usage

    conn = connect_primary_db(readonly=True)
    cur = conn.cursor()
    stored: dict[str, list[tuple[str, float]]] = {}
    for tk in tickers:
        cur.execute("SELECT date, close FROM us_price_history WHERE ticker=? AND close>0 ORDER BY date", (tk,))
        stored[tk] = [(str(r[0])[:10], float(r[1])) for r in cur.fetchall()]
    conn.close()

    source = _fetch_source(tickers)
    plans = [plan_ticker(tk, stored[tk], source.get(tk, [])) for tk in tickers]

    stamp = date.today().strftime("%Y%m%d")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(exist_ok=True)
    cols = ["ticker", "decision", "reason", "ratio_pattern", "ratio_mean", "stored_rows", "source_rows",
            "stored_min", "stored_max", "source_min", "source_max", "stored_only_dates",
            "source_invalid_ohlc", "source_large_jumps", "source_split_like_jumps",
            "source_bad_rows", "source_missing_volume", "still_mismatch_dates"]
    with open(out_dir / f"us_basis_repair_plan_{stamp}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(plans)
    summary: dict[str, int] = {}
    for p in plans:
        summary[p["decision"]] = summary.get(p["decision"], 0) + 1
    (out_dir / f"us_basis_repair_plan_{stamp}.json").write_text(
        json.dumps({"tickers": len(plans), "summary": summary}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"tickers": len(plans), "summary": summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
