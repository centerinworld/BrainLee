#!/usr/bin/env python3
"""Read-only Tiingo cross-check for tickers the Yahoo-only planner left manual.

For each ticker (default: planner manual_invalid/manual_partial rows) compare three series on common dates:
stored (our DB), yahoo (auto_adjust, the sync's source) and tiingo (adjClose, independent).

  stored_ok_yahoo_off   stored == tiingo (<=2% on >=99% of common dates, all stored dates covered by tiingo)
                        while yahoo disagrees  -> nothing to repair in our data; Yahoo's adjustment is off
  replace_consensus     yahoo == tiingo (<=2% on >=99% of common dates), yahoo covers all stored dates,
                        stored != tiingo, yahoo rows pass OHLC/volume/range rules; its split-like jumps are
                        also in tiingo (=> real moves)  -> safe to replace with the yahoo rows
  manual                anything else (reason recorded)

Tiingo responses are cached under research_outputs/tiingo_cache/ (free tier hourly cap): the run does at most
--max-calls fresh calls and can be re-run to continue. No DB writes.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import statistics
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "ops"))

from us_basis_repair_plan import _fetch_source, plan_ticker, sanitize_source, split_like_jumps  # noqa: E402
from us_price_integrity import USPricePoint, large_price_events  # noqa: E402

TOL = 0.02
MATCH_FRACTION = 0.99
OHL_TOL = 0.05          # vendors differ intraday; adjusted open/high/low must still agree within 5%
OHL_FRACTION = 0.98
MIN_OVERLAP = 60
CACHE_TTL_SECONDS = 24 * 3600
CACHE = ROOT / "research_outputs" / "tiingo_cache"


def agree(a: dict[str, float], b: dict[str, float]) -> tuple[int, int]:
    """(matching, common) over common dates where rel diff <= TOL."""
    common = [d for d in a if d in b and a[d] > 0 and b[d] > 0]
    ok = sum(1 for d in common if abs(a[d] / b[d] - 1.0) <= TOL)
    return ok, len(common)


def ohl_agree(y_rows: list[tuple], t_rows: list[tuple]) -> tuple[int, int]:
    """(matching, common) rows where adjusted open/high/low agree within OHL_TOL."""
    t = {r[0]: r for r in t_rows}
    common = [r for r in y_rows if r[0] in t]
    ok = 0
    for r in common:
        tr = t[r[0]]
        if all(a > 0 and b > 0 and abs(a / b - 1.0) <= OHL_TOL for a, b in zip(r[1:4], tr[1:4])):
            ok += 1
    return ok, len(common)


def rows_sha256(rows: list[tuple]) -> str:
    import hashlib
    return hashlib.sha256(json.dumps([list(r) for r in rows], separators=(",", ":")).encode()).hexdigest()


def classify(ticker: str, stored: dict[str, float], yahoo: list[tuple], tiingo: list[tuple]) -> dict:
    """Pure decision. yahoo/tiingo rows: (date,o,h,l,c[,vol]); stored: date->close."""
    out = {"ticker": ticker, "stored_rows": len(stored), "yahoo_rows": len(yahoo), "tiingo_rows": len(tiingo)}
    if not tiingo:
        return {**out, "decision": "manual", "reason": "no tiingo data"}
    ys, _ = sanitize_source(yahoo)
    ts, _ = sanitize_source(tiingo)
    y = {r[0]: r[4] for r in ys}
    t = {r[0]: r[4] for r in ts}
    t_cov = all(d in t for d in stored)
    sv_t = agree(stored, t)
    yv_t = agree(y, t)
    sv_y = agree(stored, y)
    out.update(stored_vs_tiingo=f"{sv_t[0]}/{sv_t[1]}", yahoo_vs_tiingo=f"{yv_t[0]}/{yv_t[1]}",
               stored_vs_yahoo=f"{sv_y[0]}/{sv_y[1]}")
    stored_ok = sv_t[1] > 0 and sv_t[0] >= MATCH_FRACTION * sv_t[1] and t_cov
    yahoo_ok = yv_t[1] > 0 and yv_t[0] >= MATCH_FRACTION * yv_t[1]
    if stored_ok and not (sv_y[1] and sv_y[0] >= MATCH_FRACTION * sv_y[1]):
        return {**out, "decision": "stored_ok_yahoo_off",
                "reason": "stored matches independent tiingo; yahoo adjustment disagrees (no repair)"}
    if stored_ok:
        return {**out, "decision": "stored_ok_yahoo_off", "reason": "stored matches tiingo and yahoo (stale block)"}
    if yahoo_ok:
        # every yahoo row that would be written must be validated by tiingo: match fraction over the FULL write set
        y_full_ok = sum(1 for d, c in y.items() if d in t and c > 0 and t[d] > 0 and abs(c / t[d] - 1.0) <= TOL)
        missing_stored = [d for d in y if d not in t and d in stored]   # a stored date tiingo cannot validate
        if missing_stored:
            return {**out, "decision": "manual",
                    "reason": f"tiingo coverage gap on {len(missing_stored)} stored dates (e.g. {missing_stored[0]})"}
        if yv_t[1] < MIN_OVERLAP or y_full_ok < MATCH_FRACTION * len(y):
            return {**out, "decision": "manual",
                    "reason": f"tiingo validates only {y_full_ok}/{len(y)} yahoo rows (coverage gap)"}
        oh = ohl_agree(ys, ts)
        if oh[1] == 0 or oh[0] < OHL_FRACTION * oh[1]:
            return {**out, "decision": "manual", "reason": f"adjusted OHL disagree with tiingo ({oh[0]}/{oh[1]})"}
        # replace with yahoo only when the planner's other rules hold (ignoring split-like, which tiingo confirms)
        plan = plan_ticker(ticker, sorted(stored.items()), yahoo, ignore_split_like=True)
        if plan["decision"] != "replace_full":
            return {**out, "decision": "manual", "reason": f"yahoo==tiingo but planner: {plan['decision']} ({plan['reason']})"}
        ev = large_price_events([USPricePoint(r[0], r[4]) for r in ys if r[4] > 0])
        ty = {r[0]: r[4] for r in ts}
        unconfirmed = []
        for e in split_like_jumps(ev):
            pd_, ed = e["previous_date"], e["event_date"]
            if pd_ in ty and ed in ty and ty[pd_] > 0:
                if abs((ty[ed] / ty[pd_]) / e["ratio"] - 1.0) > TOL:
                    unconfirmed.append(ed)
            else:
                unconfirmed.append(ed)
        if unconfirmed:
            return {**out, "decision": "manual", "reason": f"split-like jumps not confirmed by tiingo: {unconfirmed[:3]}"}
        return {**out, "decision": "replace_consensus", "tiingo_sha256": rows_sha256(ts),
                "reason": f"yahoo==tiingo on {y_full_ok}/{len(y)} rows; OHL ok; jumps confirmed"}
    return {**out, "decision": "manual", "reason": "yahoo and tiingo disagree; stored matches neither"}


def cache_fresh(fetched_at) -> bool:
    """finite 0 <= age <= TTL (a future-dated fetched_at is NOT fresh)."""
    try:
        age = time.time() - float(fetched_at)
    except (TypeError, ValueError):
        return False
    return math.isfinite(age) and 0 <= age <= CACHE_TTL_SECONDS


def load_cache(ticker: str) -> tuple[list[tuple], float] | None:
    """(rows, fetched_at epoch) from cache; legacy list files use mtime as fetched_at."""
    cp = CACHE / f"{ticker}.json"
    if not cp.exists():
        return None
    try:
        data = json.loads(cp.read_text())
    except (OSError, ValueError):
        return None
    if isinstance(data, list):
        return [tuple(r) for r in data], cp.stat().st_mtime
    try:
        rows = [tuple(r) for r in data["rows"]]
        if rows_sha256(rows) != data.get("rows_sha256"):
            return None  # altered/corrupt cache -> treated as missing
        return rows, float(data["fetched_at"])
    except (KeyError, TypeError, ValueError):
        return None


def fetch_tiingo(ticker: str, token: str) -> list[tuple] | None:
    import requests
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = load_cache(ticker)
    if cached and cache_fresh(cached[1]):
        return cached[0]
    r = requests.get(f"https://api.tiingo.com/tiingo/daily/{ticker}/prices",
                     params={"startDate": "1990-01-01", "token": token, "format": "json"}, timeout=90)
    if r.status_code == 429:
        return None
    rows = []
    if r.status_code == 200:
        for x in r.json():
            rows.append((x["date"][:10], x["adjOpen"], x["adjHigh"], x["adjLow"], x["adjClose"], x.get("adjVolume")))
    (CACHE / f"{ticker}.json").write_text(json.dumps(
        {"ticker": ticker, "fetched_at": time.time(), "start": "1990-01-01", "rows_sha256": rows_sha256(rows),
         "rows": rows}))
    time.sleep(1.0)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan-csv", required=True)
    ap.add_argument("--max-calls", type=int, default=40)
    ap.add_argument("--out-dir", default=str(ROOT / "research_outputs"))
    args = ap.parse_args()
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    token = os.environ.get("TIINGO_API_KEY", "").strip()
    if not token:
        print("TIINGO_API_KEY missing", file=sys.stderr)
        return 2
    with open(args.plan_csv, encoding="utf-8") as fh:
        tickers = sorted({r["ticker"] for r in csv.DictReader(fh) if r["decision"] in ("manual_invalid", "manual_partial")})
    from db_compat import connect_primary_db
    ro = connect_primary_db(readonly=True)
    stored: dict[str, dict[str, float]] = {}
    try:
        for tk in tickers:
            cur = ro.cursor()
            cur.execute("SELECT date, close FROM us_price_history WHERE ticker=? AND close>0 ORDER BY date", (tk,))
            stored[tk] = {str(r[0])[:10]: float(r[1]) for r in cur.fetchall()}
        ro.rollback()
    finally:
        ro.close()
    yahoo = _fetch_source(tickers)
    results, calls, pending = [], 0, []
    for tk in tickers:
        c0 = load_cache(tk)
        cached = bool(c0 and cache_fresh(c0[1]))
        if not cached and calls >= args.max_calls:
            pending.append(tk)
            continue
        rows = fetch_tiingo(tk, token)
        if not cached:
            calls += 1
        if rows is None:
            pending.append(tk)
            break
        results.append(classify(tk, stored[tk], yahoo.get(tk, []), rows))
    pending += [t for t in tickers if t not in {r["ticker"] for r in results} and t not in pending]
    stamp = date.today().strftime("%Y%m%d")
    out = Path(args.out_dir)
    cols = ["ticker", "decision", "reason", "stored_vs_tiingo", "yahoo_vs_tiingo", "stored_vs_yahoo",
            "stored_rows", "yahoo_rows", "tiingo_rows", "tiingo_sha256"]
    with open(out / f"us_basis_crosscheck_{stamp}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    summ: dict[str, int] = {}
    for r in results:
        summ[r["decision"]] = summ.get(r["decision"], 0) + 1
    print(json.dumps({"checked": len(results), "pending": pending, "summary": summ}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
