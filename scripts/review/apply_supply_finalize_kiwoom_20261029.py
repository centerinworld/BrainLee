#!/usr/bin/env python3
"""Finalize price_history investor amounts from trusted Kiwoom EOD values.

Dry-run is the default.  --apply requires the approved policy reference.
The date trust gate is fail-closed: at least 95% of the median daily rows,
zero NULL natfor/individual values, and every Kiwoom update after 17:30.
"""
from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

APPROVAL = "user_approved_20261029_supply_finalize"
RUN_ID_PREFIX = "supply_finalize_kiwoom"
BACKUP = "price_history_supply_finalize_backup_20261029"
CODE_PATTERN = r'^[0-9A-Z]{6}$'
MARKET_VALUES = ('KOSPI', 'KOSDAQ', '유가증권', '코스닥')


def run_id_for_date(day: str, scope: str = "") -> str:
    """Make the idempotency key specific to the Kiwoom trading date."""
    suffix = f"_{scope}" if scope else ""
    return f"{RUN_ID_PREFIX}_{str(day).replace('-', '')}_alphanumeric_datekey_v3{suffix}"


def _dates(conn):
    return [r[0] for r in conn.execute(
        "SELECT bas_dt FROM stock_price_daily WHERE volume>0 GROUP BY bas_dt ORDER BY bas_dt DESC LIMIT 20"
    ).fetchall()]


def _rows(conn, dates, stock_codes=None):
    iso = [f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in dates]
    sql = """
        SELECT p.stock_code,p.date::text,s.market,
               p.inst_net_buy_amt,p.frn_net_buy_amt,p.ind_net_buy_amt,
               k.orgn,k.frgnr_invsr,k.natfor,k.ind_invsr,k.updated_at
          FROM price_history p
          JOIN stock_universe s ON s.stock_code=p.stock_code
          JOIN kiwoom_investor_daily k ON k.stock_code=p.stock_code AND k.dt=p.date::text
         WHERE p.date=ANY(?) AND s.market = ANY(?)
           AND p.stock_code ~ '^[0-9A-Z]{6}$'
           AND EXISTS (SELECT 1 FROM security_master_history m
                       WHERE m.stock_code=p.stock_code
                         AND m.security_type IN ('주권','외국주권','주식예탁증서','preferred')
                       AND COALESCE(m.stock_name,'') NOT LIKE '%스팩%')
    """
    params = [iso, list(MARKET_VALUES)]
    if stock_codes:
        sql += " AND p.stock_code=ANY(?)"
        params.append(list(stock_codes))
    return conn.execute(sql, tuple(params)).fetchall()


def _trusted_dates(rows, dates):
    counts = {d: sum(1 for r in rows if r[1] == f"{d[:4]}-{d[4:6]}-{d[6:]}") for d in dates}
    median = statistics.median(counts.values()) if counts else 0
    trusted = []
    reasons = {}
    for d in dates:
        iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
        rs = [r for r in rows if r[1] == iso]
        null_natfor = sum(r[8] is None for r in rs)
        null_ind = sum(r[9] is None for r in rs)
        before_close = sum(str(r[10] or "")[11:16] < "17:30" for r in rs)
        why = []
        if counts[d] < median * 0.95: why.append("row_count_below_95pct_median")
        if null_natfor or null_ind: why.append("null_natfor_or_individual")
        if before_close: why.append("updated_before_17_30")
        if not why: trusted.append(iso)
        reasons[iso] = {"rows": counts[d], "null_natfor": null_natfor, "null_individual": null_ind,
                        "updated_before_17_30": before_close, "trusted": not why, "reasons": why}
    return trusted, reasons


def plan(conn, stock_codes=None):
    dates = _dates(conn)
    rows = _rows(conn, dates, stock_codes=stock_codes)
    trusted, date_quality = _trusted_dates(rows, dates)
    trusted_set = set(trusted)
    fields = {
        "inst_net_buy_amt": (3, 6),
        "frn_net_buy_amt": (4, None),
        "ind_net_buy_amt": (5, 9),
    }
    result = {"run_id_prefix": RUN_ID_PREFIX, "approval_ref": APPROVAL, "dates": dates,
              "trusted_dates": trusted, "date_quality": date_quality, "fields": {}, "rows": []}
    for name, (old_i, kw_i) in fields.items():
        fill = replace = match = 0
        for r in rows:
            if r[1] not in trusted_set: continue
            new = (r[7] or 0) + (r[8] or 0) if name == "frn_net_buy_amt" else r[kw_i]
            old = r[old_i]
            if old is None: fill += 1
            elif abs(float(old) - float(new)) <= 1: match += 1
            else: replace += 1
            if old is None or abs(float(old) - float(new)) > 1:
                result["rows"].append({"stock_code": r[0], "date": r[1], "field": name,
                                       "old": old, "new": new})
        result["fields"][name] = {"fill": fill, "replace": replace, "match": match,
                                   "total": fill + replace + match}
    return result


def apply(conn, result, scope: str = ""):
    grouped = {}
    for r in result["rows"]:
        grouped.setdefault((r["stock_code"], r["date"]), {})[r["field"]] = r["new"]
    date_groups = {}
    for (code, day), vals in grouped.items():
        date_groups.setdefault(day, {})[code] = vals
    pending_dates = []
    skipped_dates = []
    for day in sorted(date_groups):
        run_id = run_id_for_date(day, scope)
        if conn.execute("SELECT 1 FROM data_fix_log WHERE run_id LIKE ? LIMIT 1", (run_id + ":%",)).fetchone():
            skipped_dates.append(day)
        else:
            pending_dates.append(day)
    if not pending_dates:
        return {"run_ids": [run_id_for_date(day, scope) for day in sorted(date_groups)],
                "skipped_dates": skipped_dates, "changed": 0}
    conn.execute(f"""CREATE TABLE IF NOT EXISTS {BACKUP} (
        run_id TEXT NOT NULL, stock_code TEXT NOT NULL, date TEXT NOT NULL,
        old_inst DOUBLE PRECISION, old_frn DOUBLE PRECISION, old_ind DOUBLE PRECISION,
        new_inst DOUBLE PRECISION, new_frn DOUBLE PRECISION, new_ind DOUBLE PRECISION,
        fixed_at TEXT NOT NULL, PRIMARY KEY(run_id,stock_code,date))""")
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    for day in pending_dates:
        run_id = run_id_for_date(day, scope)
        for code, vals in date_groups[day].items():
            old = conn.execute("SELECT inst_net_buy_amt,frn_net_buy_amt,ind_net_buy_amt FROM price_history WHERE stock_code=? AND date=?", (code, day)).fetchone()
            conn.execute(f"INSERT INTO {BACKUP}(run_id,stock_code,date,old_inst,old_frn,old_ind,new_inst,new_frn,new_ind,fixed_at) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                         (run_id, code, day, old[0], old[1], old[2], vals.get("inst_net_buy_amt", old[0]), vals.get("frn_net_buy_amt", old[1]), vals.get("ind_net_buy_amt", old[2]), now))
            conn.execute("UPDATE price_history SET inst_net_buy_amt=COALESCE(?,inst_net_buy_amt), frn_net_buy_amt=COALESCE(?,frn_net_buy_amt), ind_net_buy_amt=COALESCE(?,ind_net_buy_amt) WHERE stock_code=? AND date=?",
                         (vals.get("inst_net_buy_amt"), vals.get("frn_net_buy_amt"), vals.get("ind_net_buy_amt"), code, day))
        for field in ("inst_net_buy_amt", "frn_net_buy_amt", "ind_net_buy_amt"):
            changed = sum(field in vals for vals in date_groups[day].values())
            if changed:
                conn.execute("INSERT INTO data_fix_log(table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(?,?,?,?,?,?,?,?)",
                             ("price_history", f"{day}/{field}", changed, "Kiwoom ka10059 EOD finalize; tolerance 1 MWON", "KIS provisional or NULL", "Kiwoom EOD amount", APPROVAL, run_id + ":" + field))
    # Readback is strict per changed cell.
    for r in result["rows"]:
        if r["date"] not in pending_dates:
            continue
        col = r["field"]
        got = conn.execute(f"SELECT {col} FROM price_history WHERE stock_code=? AND date=?", (r["stock_code"], r["date"])).fetchone()[0]
        if got is None or abs(float(got) - float(r["new"])) > 1:
            raise AssertionError({"readback": r, "got": got})
    return {"run_ids": [run_id_for_date(day, scope) for day in pending_dates],
            "skipped_dates": skipped_dates, "skipped": False,
            "changed_cells": sum(len(date_groups[day][code]) for day in pending_dates for code in date_groups[day]),
            "backup_rows": sum(len(date_groups[day]) for day in pending_dates)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    ap.add_argument("--scope", default="", help="별도 원문 재수집 묶음의 멱등 범위")
    ap.add_argument("--stock-code", action="append", dest="stock_codes", default=[])
    args = ap.parse_args()
    conn = connect_primary_db(timeout=300, readonly=not args.apply)
    try:
        result = plan(conn, stock_codes=args.stock_codes or None)
        print(json.dumps({k: v for k, v in result.items() if k != "rows"}, ensure_ascii=False))
        if not args.apply: return 0
        if args.approval_ref != APPROVAL: raise SystemExit("approval_ref mismatch")
        applied = apply(conn, result, scope=args.scope); conn.commit(); print(json.dumps(applied, ensure_ascii=False))
    except Exception:
        if args.apply: conn.rollback()
        raise
    finally: conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
