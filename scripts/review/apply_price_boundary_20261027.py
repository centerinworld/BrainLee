#!/usr/bin/env python3
"""Apply KRX official values for boundary keys whose main row is absent.

The initial stage summary called these 94 failures, but the correct comparison
is ``price_history`` versus ``stock_price_daily``.  The current read-only audit
shows 30 missing main rows, zero existing-row mismatches, and two keys without
an official row.  This script applies only those 30 rows after the normal
overlap gate.  It never overwrites an existing price row.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from scripts.review.audit_price_margin_20261027 import boundary_dry_run  # noqa: E402

APPROVAL_REF = "user_approved_20261027_price_boundary94"
FIELDS = ("open", "high", "low", "close", "volume")
PLAN_OUTPUT = ROOT / "research_outputs/price_boundary94_apply_20261027_dry_run.json"


def _suspended(row):
    return any(float(row.get(k) or 0) == 0 for k in ("open", "high", "low")) and float(row.get("close") or 0) > 0


def _same(a, b):
    return a is not None and b is not None and all(abs(float(x or 0) - float(y or 0)) <= 0.5 for x, y in zip(a, b))


def _overlap(conn, code, first_day):
    rows = conn.execute(
        """SELECT s.bas_dt,s.open_price,s.high_price,s.low_price,s.close_price,s.volume
             FROM stock_price_daily s
             JOIN price_history p ON p.stock_code=s.stock_code
                AND p.date=substr(s.bas_dt,1,4)||'-'||substr(s.bas_dt,5,2)||'-'||substr(s.bas_dt,7,2)
            WHERE s.stock_code=? AND s.bas_dt<? AND s.close_price>0
              AND s.open_price>0 AND s.high_price>0 AND s.low_price>0
            ORDER BY s.bas_dt DESC LIMIT 5""", (code, first_day.replace("-", "")),
    ).fetchall()
    out = []
    for r in rows:
        day = str(r[0])[:4] + "-" + str(r[0])[4:6] + "-" + str(r[0])[6:8]
        official = list(r[1:6])
        existing = conn.execute(
            "SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?",
            (code, day),
        ).fetchone()
        out.append({"date": day, "official": official, "existing": list(existing) if existing else None,
                    "match": _same(existing, official)})
    return out


def plan(conn):
    audit = boundary_dry_run(conn)
    all_rows = audit["rows"]
    existing_mismatch = [r for r in all_rows if r["main"] is not None and r["krx_official"] is not None and not r["matches_main_krx"]]
    ratio_review = []
    for r in existing_mismatch:
        ratios = [float(a) / float(b) for a, b in zip(r["main"], r["krx_official"]) if b not in (None, 0) and a not in (None, 0)]
        ratio_review.append({"stock_code": r["stock_code"], "date": r["date"], "ratios": ratios,
                             "classification": "SPLIT_RATIO_REVIEW_REQUIRED"})
    candidates = []
    for r in all_rows:
        if r["krx_official"] is None or r["main"] is not None:
            continue
        new = r["krx_official"]
        row = {"stock_code": r["stock_code"], "date": r["date"], **dict(zip(FIELDS, new)),
               "quarantine": r["values"], "source": r["source"]}
        row["overlap"] = _overlap(conn, row["stock_code"], row["date"])
        row["overlap_ok"] = bool(row["overlap"]) and all(x["match"] for x in row["overlap"])
        row["gate_preview"] = "overlap_match" if row["overlap_ok"] and not _suspended(row) else ("suspended_zero_ohlc" if _suspended(row) else "overlap_missing_or_mismatch")
        candidates.append(row)
    return {"audit": {"boundary_keys": len(all_rows), "main_missing": sum(r["main"] is None and r["krx_official"] is not None for r in all_rows),
                       "existing_mismatch": len(existing_mismatch), "ratio_review": ratio_review,
                       "official_missing": sum(r["krx_official"] is None for r in all_rows)},
            "candidates": candidates,
            "planned": len(candidates),
            "gate_pass_preview": sum(r["gate_preview"] == "overlap_match" for r in candidates),
            "gate_rejected_preview": sum(r["gate_preview"] != "overlap_match" for r in candidates),
            "db_write_statements": 0}


def _gate(conn, row):
    if _suspended(row):
        return False, "suspended_zero_ohlc"
    from price_integrity import gate_price_batch
    batch = [(x["date"], *x["official"]) for x in row["overlap"]]
    batch.append((row["date"], row["open"], row["high"], row["low"], row["close"], row["volume"]))
    ok = gate_price_batch(conn, row["stock_code"], batch, "stock_price_daily_krx_official", today=datetime.now().date().isoformat(), provisional_days=0)
    return bool(ok), None if ok else "price_integrity_gate_rejected"


def apply_rows(conn, rows, approval_ref):
    if approval_ref != APPROVAL_REF:
        raise ValueError("wrong approval-ref")
    run_id = "price_boundary_krx_20261027_" + datetime.now().strftime("%Y%m%d_%H%M%S")
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('price_boundary_krx_20261027'))")
    changed = 0
    rejected = []
    accepted = []
    for row in rows:
        old = conn.execute("SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (row["stock_code"], row["date"])).fetchone()
        if old is not None:
            continue
        ok, reason = _gate(conn, row)
        if not ok:
            rejected.append({"stock_code": row["stock_code"], "date": row["date"], "reason": reason})
            continue
        conn.execute("""INSERT INTO price_history_fix_backup
            (run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,
             new_open,new_high,new_low,new_close,new_volume,reason,fixed_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, row["stock_code"], row["date"], None, None, None, None, None,
             row["open"], row["high"], row["low"], row["close"], row["volume"],
             "KRX official boundary backfill; approval=" + approval_ref, now))
        conn.execute("""INSERT INTO price_history(stock_code,date,open,high,low,close,volume)
            VALUES (?,?,?,?,?,?,?) ON CONFLICT(stock_code,date) DO NOTHING""",
            (row["stock_code"], row["date"], row["open"], row["high"], row["low"], row["close"], row["volume"]))
        accepted.append(row)
        changed += 1
    if changed:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
        cur = conn.execute("""INSERT INTO data_fix_log
            (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
            VALUES (?,?,?,?,?,?,?,?,?) RETURNING id""",
            (now, "price_history", "boundary KRX official rows", changed,
             "price_history missing -> stock_price_daily KRX official; overlap gate; approval=" + approval_ref,
             json.dumps({"planned": len(rows), "rejected": rejected}, ensure_ascii=False),
             json.dumps({"accepted": changed}, ensure_ascii=False), approval_ref, run_id))
        log_id = cur.fetchone()[0]
    else:
        log_id = None
    for row in accepted:
        got = conn.execute("SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (row["stock_code"], row["date"])).fetchone()
        if not _same(got, [row[k] for k in FIELDS]):
            raise RuntimeError("readback failed: " + row["stock_code"] + " " + row["date"])
    return {"run_id": run_id if changed else None, "log_id": log_id, "changed": changed, "readback": len(accepted), "rejected": rejected}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    ap.add_argument("--plan-output", default=str(PLAN_OUTPUT))
    args = ap.parse_args()
    if args.apply and args.approval_ref != APPROVAL_REF:
        ap.error("exact approval-ref required: " + APPROVAL_REF)
    conn = connect_primary_db(timeout=1800, readonly=not args.apply)
    try:
        payload = plan(conn)
        path = Path(args.plan_output)
        if not path.is_absolute(): path = ROOT / path
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(json.dumps({k: payload[k] for k in ("audit", "planned", "gate_pass_preview", "gate_rejected_preview", "db_write_statements")}, ensure_ascii=False))
        if args.apply:
            result = apply_rows(conn, payload["candidates"], args.approval_ref)
            conn.commit()
            print(json.dumps(result, ensure_ascii=False))
    except Exception:
        if args.apply: conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
