#!/usr/bin/env python3
"""Apply the full-history replacement for tickers the planner classified `replace_full`.

SAFE BY DEFAULT: without --apply this is a dry run (reads DB + source, writes nothing).
`--apply` requires --approval-ref and performs, per ticker and in its own transaction:

  1. re-plan against a fresh source download; skip unless the decision is STILL `replace_full`
  2. an EMPTY backup table is created once; inside each ticker's own transaction the ticker's full
     current rows are copied into it (so the backup is exactly what that transaction overwrote)
  3. under LOCK TABLE us_price_history (SHARE ROW EXCLUSIVE; blocks concurrent writers such as the
     06:30 sync) the FULL stored (ticker,date) key set (no close filter) must be a subset of the
     source dates, then source rows (open/high/low/close/volume) are upserted; no deletes
  4. read-back inside the transaction: every source row matches, and no >2% same-date mismatch remains;
     otherwise ROLLBACK that ticker
  5. typed audit row per ticker in us_basis_repair_log (approval_ref, plan hash, backup table, status)
  Source volume must be finite and >= 0 for every row, else the ticker is skipped (never NULL/NaN written).

Afterwards run: sync_us_daily_quotes_and_factors.py --tickers <list> to recompute factors and confirm
the integrity gate no longer reports `stored_adjustment_basis_differs_from_source`.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "ops"))

from us_basis_repair_plan import _fetch_source, plan_ticker, sanitize_source  # noqa: E402
from us_price_integrity import overlap_basis_mismatches  # noqa: E402

BACKUP_PREFIX = "us_price_history_backup_basis_"
LOG_TABLE = "us_basis_repair_log"
REL_TOL = 1e-9


def _num_eq(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= REL_TOL * max(1.0, abs(float(b)))


def source_rows_for_upsert(ticker: str, source: list[tuple]) -> list[tuple]:
    rows, _ = sanitize_source(source)
    out = []
    for r in rows:
        vol = r[5] if len(r) > 5 else None
        out.append((ticker, r[0], r[1], r[2], r[3], r[4], vol))
    return out


def ensure_log_table(conn) -> None:
    conn.execute(
        f"CREATE TABLE IF NOT EXISTS {LOG_TABLE} (run_id TEXT NOT NULL, ticker TEXT NOT NULL, status TEXT NOT NULL, "
        "rows_written INTEGER, detail TEXT, approval_ref TEXT, plan_sha256 TEXT, backup_table TEXT, "
        "ts TEXT, PRIMARY KEY (run_id, ticker))"
    )


def create_backup(conn, run_id: str) -> str:
    """Create an EMPTY backup table with us_price_history's columns; rows are copied per ticker in-transaction."""
    name = BACKUP_PREFIX + re.sub(r"[^0-9a-z]", "", run_id.lower())
    conn.execute(f"CREATE TABLE {name} AS SELECT * FROM us_price_history WHERE 1=0")
    return name


def volume_ok(source: list[tuple]) -> bool:
    for r in source:
        v = r[5] if len(r) > 5 else None
        if v is None or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            return False
    return True


def apply_ticker(conn, ticker: str, rows: list[tuple], backup_table: str | None = None, pg_lock: bool = False) -> dict:
    """Backup + full-key check + upsert + readback in the caller's transaction (caller commits/rolls back)."""
    if pg_lock:
        conn.execute("SET LOCAL lock_timeout = '30s'")
        conn.execute("LOCK TABLE us_price_history IN SHARE ROW EXCLUSIVE MODE")
    src_dates = {r[1] for r in rows}
    cur = conn.execute("SELECT date FROM us_price_history WHERE ticker=?", (ticker,))
    orphans = [str(r[0])[:10] for r in cur.fetchall() if str(r[0])[:10] not in src_dates]
    if orphans:
        return {"ok": False, "detail": f"{len(orphans)} stored dates absent from source (e.g. {orphans[0]})"}
    if backup_table:
        conn.execute(f"INSERT INTO {backup_table} SELECT * FROM us_price_history WHERE ticker=?", (ticker,))
    conn.executemany(
        "INSERT INTO us_price_history (ticker, date, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?) "
        "ON CONFLICT (ticker, date) DO UPDATE SET open=excluded.open, high=excluded.high, "
        "low=excluded.low, close=excluded.close, volume=excluded.volume",
        rows,
    )
    cur = conn.execute(
        "SELECT date, open, high, low, close, volume FROM us_price_history WHERE ticker=? ORDER BY date", (ticker,))
    stored = {str(r[0])[:10]: tuple(r[1:6]) for r in cur.fetchall()}
    bad = 0
    for _, d, o, h, l, c, v in rows:
        s = stored.get(d)
        if s is None or not all(_num_eq(a, b) for a, b in zip(s, (o, h, l, c, v))):
            bad += 1
    if len(stored) != len(rows):
        bad += abs(len(stored) - len(rows))
    if bad:
        return {"ok": False, "detail": f"readback mismatch rows={bad}"}
    still = overlap_basis_mismatches([(d, v[3]) for d, v in sorted(stored.items()) if v[3]],
                                     [(d, c) for _, d, _o, _h, _l, c, _v in rows])
    if still:
        return {"ok": False, "detail": f"still {len(still)} basis mismatches after write"}
    return {"ok": True, "detail": f"rows={len(rows)}"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan-csv", required=True, help="us_basis_repair_plan_<date>.csv")
    ap.add_argument("--limit", type=int, default=0, help="first N replace_full tickers only (canary)")
    ap.add_argument("--decision", default="replace_full",
                    help="plan decision to select (replace_consensus for the Tiingo crosscheck csv)")
    ap.add_argument("--consensus", action="store_true",
                    help="tickers come from us_basis_repair_crosscheck.py; each is re-classified at apply time "
                         "against fresh yahoo + cached tiingo and must STILL be replace_consensus")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    args = ap.parse_args()
    if args.consensus != (args.decision == "replace_consensus"):
        print("--consensus and --decision replace_consensus must be used together", file=sys.stderr)
        return 2
    if args.apply and not args.approval_ref.strip():
        print("--apply requires --approval-ref", file=sys.stderr)
        return 2

    with open(args.plan_csv, encoding="utf-8") as fh:
        tickers = sorted({r["ticker"].strip().upper() for r in csv.DictReader(fh) if r["decision"] == args.decision})
    plan_sha = hashlib.sha256(Path(args.plan_csv).read_bytes()).hexdigest()
    bad_sym = [t for t in tickers if not re.fullmatch(r"[A-Z0-9.\-^]{1,12}", t)]
    if bad_sym:
        print(f"invalid ticker symbols in plan: {bad_sym[:5]}", file=sys.stderr)
        return 2
    if args.limit:
        tickers = tickers[: args.limit]

    from db_compat import connect_primary_db
    ro = connect_primary_db(readonly=True)
    stored = {}
    for tk in tickers:
        cur = ro.cursor()
        cur.execute("SELECT date, close FROM us_price_history WHERE ticker=? AND close>0 ORDER BY date", (tk,))
        stored[tk] = [(str(r[0])[:10], float(r[1])) for r in cur.fetchall()]
    ro.close()
    source = _fetch_source(tickers)

    eligible, skipped, evidence = [], [], {}
    for tk in tickers:
        if args.consensus:
            import json as _json
            import time as _time
            from us_basis_repair_crosscheck import cache_fresh, classify, load_cache
            lc = load_cache(tk)
            if lc is None or not cache_fresh(lc[1]):
                cc = {"decision": "stale_or_missing_tiingo_cache", "reason": "rerun crosscheck (cache > 24h/absent)"}
            else:
                cc = classify(tk, dict(stored[tk]), source.get(tk, []), lc[0])
                evidence[tk] = cc.get("tiingo_sha256", "")
            p = plan_ticker(tk, stored[tk], source.get(tk, []), ignore_split_like=True)
            if cc["decision"] != "replace_consensus":
                p = {**p, "decision": "manual_invalid", "reason": f"consensus lost: {cc['decision']} {cc['reason']}"}
        else:
            p = plan_ticker(tk, stored[tk], source.get(tk, []))
        raw = source.get(tk, [])
        clean = sanitize_source(raw)[0]
        if p["decision"] == "replace_full" and (len(clean) != len(raw) or not volume_ok(raw)):
            p = {**p, "decision": "manual_invalid",
                 "reason": "raw source has dropped/duplicate rows or volume missing/non-finite/negative"}
        (eligible if p["decision"] == "replace_full" else skipped).append((tk, p))
    summary = {"requested": len(tickers), "eligible": len(eligible),
               "skipped": [{"ticker": t, "decision": p["decision"], "reason": p["reason"]} for t, p in skipped],
               "applied": args.apply}
    if not args.apply:
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    if not eligible:
        print(json.dumps({**summary, "note": "nothing to apply (no-op)"}, ensure_ascii=False))
        return 0
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
    conn = connect_primary_db()
    ensure_log_table(conn)
    backup = create_backup(conn, run_id)
    conn.commit()
    results = []
    for tk, _ in eligible:
        rows = source_rows_for_upsert(tk, source[tk])
        try:
            res = apply_ticker(conn, tk, rows, backup_table=backup, pg_lock=True)
        except Exception as exc:  # noqa: BLE001 - any failure rolls the ticker back
            res = {"ok": False, "detail": f"exception {exc!r}"[:300]}
        if res["ok"]:
            conn.execute(f"INSERT INTO {LOG_TABLE} VALUES (?,?,?,?,?,?,?,?,?)",
                         (run_id, tk, "applied", len(rows),
                          res["detail"] + (f"; tiingo_sha256={evidence[tk]}" if tk in evidence else ""),
                          args.approval_ref, plan_sha, backup, datetime.now().isoformat(timespec="seconds")))
            conn.commit()
        else:
            conn.rollback()
            conn.execute(f"INSERT INTO {LOG_TABLE} VALUES (?,?,?,?,?,?,?,?,?)",
                         (run_id, tk, "rolled_back", 0, res["detail"], args.approval_ref, plan_sha, backup,
                          datetime.now().isoformat(timespec="seconds")))
            conn.commit()
        results.append({"ticker": tk, **res})
    conn.close()
    print(json.dumps({**summary, "run_id": run_id, "backup_table": backup,
                      "ok": sum(r["ok"] for r in results), "failed": [r for r in results if not r["ok"]]},
                     ensure_ascii=False))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
