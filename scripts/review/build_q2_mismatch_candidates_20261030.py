#!/usr/bin/env python3
"""Read-only Q2 CFS/OFS mismatch classification and R1-compatible candidates."""
from __future__ import annotations
import csv, json, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
import fin_norm, fin_truth
from scripts.review.apply_r1_rounded_to_dart_20261029 import group_ok
from scripts.review.scale_guard_20261030 import scale_suspect

FIELDS = ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")
IS_FIELDS = {"revenue", "operating_profit", "net_income"}
TOL = 2_000_000

def drow(r):
    return dict(r._mapping) if hasattr(r, "_mapping") else dict(r)

def near(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= TOL

def raw_value(code, year, quarter, fs, field):
    col = "thstrm_add_amount" if field in IS_FIELDS and quarter in (1, 2, 3) else "thstrm_amount"
    return fin_norm.raw(str(code), int(year), int(quarter), str(fs), field, col)

def account_evidence(code, year, quarter, fs, field, db):
    """Return the raw account/column that matches DB, if any."""
    if field not in IS_FIELDS:
        return {"matched": near(db, raw_value(code, year, quarter, fs, field)),
                "account_id": None, "account_nm": None, "column": "thstrm_amount"}
    col = "thstrm_add_amount" if quarter in (1, 2, 3) else "thstrm_amount"
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(year), int(quarter))
    path = fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"
    if not path.exists():
        return {"matched": False, "account_id": None, "account_nm": None, "column": col}
    import gzip
    rows = json.loads(gzip.decompress(path.read_bytes()))
    matches = []
    for row in rows:
        if row.get("sj_div") not in ("IS", "CIS"):
            continue
        v = row.get(col)
        try:
            v = float(str(v).replace(",", ""))
        except (TypeError, ValueError):
            continue
        if field in ("operating_profit", "net_income") and v > 0 and fin_norm.is_loss_label(row.get("account_nm") or ""):
            v = -v
        if near(db, v):
            matches.append((row.get("account_id"), row.get("account_nm"), v))
    return {"matched": bool(matches), "account_id": matches[0][0] if matches else None,
            "account_nm": matches[0][1] if matches else None, "raw_match": matches[0][2] if matches else None,
            "column": col, "match_count": len(matches)}

def classify(row, field, db, expected, raw, evidence, other_fs_value):
    ds = str(row.get("data_source") or "").lower()
    if any(x in ds for x in ("restated", "restate", "fnguide_basis")) and near(db, expected):
        return "정책상 정상(restated/policy)"
    if evidence.get("matched"):
        return "계정 선택 오류"
    if other_fs_value is not None and near(other_fs_value, expected):
        return "연결·별도 혼동"
    if raw is not None and db not in (None, 0):
        ratio = abs(float(db) / float(raw))
        if ratio >= 1000 or (0 < ratio < 0.001):
            return "단위"
    return "값 오류"

def main():
    c = connect_primary_db(readonly=True, timeout=900)
    dbrows = c.execute(
        "SELECT id,stock_code,year,quarter,report_type,data_source," + ",".join(FIELDS) +
        " FROM financial_data WHERE year=2026 AND quarter=2 AND report_type IN ('CFS','OFS') ORDER BY stock_code,id"
    ).fetchall()
    vf = {(str(r[0]), int(r[1]), int(r[2]), str(r[3]), str(r[4])): r[5]
          for r in c.execute("SELECT stock_code,year,quarter,report_type,field,fnguide_value FROM financial_field_verification WHERE year=2026 AND quarter=2 AND field = ANY(%s)", (list(FIELDS),)).fetchall()}
    rows, stats, candidates = [], Counter(), []
    excluded = Counter()
    scale_rows = []
    for rr in dbrows:
        row = drow(rr); code, y, q, fs = str(row["stock_code"]), int(row["year"]), int(row["quarter"]), str(row["report_type"])
        for field in FIELDS:
            db = row.get(field)
            expected = fin_truth.expected_financial_fnguide_basis(code, y, q, fs, field)
            raw = raw_value(code, y, q, fs, field)
            if db is None:
                excluded["DB_NULL"] += 1; continue
            if expected is None:
                excluded["EXPECTED_NONE"] += 1; continue
            if near(db, expected):
                excluded["POLICY_NORMAL_OR_MATCH"] += 1; continue
            fg = vf.get((code, y, q, fs, field))
            other = c.execute(f"SELECT {field} FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type<>%s ORDER BY id DESC LIMIT 1", (code,y,q,fs)).fetchone()
            other_v = None if not other else other[0]
            ev = account_evidence(code,y,q,fs,field,db)
            category = classify(row, field, db, expected, raw, ev, other_v)
            stats[(fs, category)] += 1
            if raw not in (None, 0) and db not in (None, 0):
                ratio = abs(float(db) / float(raw))
                for label, lo, hi in (("1e3", 500, 2000), ("1e6", 500000, 2000000), ("1e-3", .0005, .002), ("1e-6", .0000005, .000002)):
                    if lo <= ratio <= hi:
                        scale_rows.append({"stock_code":code,"year":y,"field":field,"report_type":fs,"id":int(row["id"]),"db_value":db,"raw_value":raw,"ratio":ratio,"scale":label})
                        break
            item = {"table":"financial_data","id":int(row["id"]),"stock_code":code,"year":y,"quarter":q,"report_type":fs,"field":field,
                    "db_value":db,"raw_value":raw,"expected_value":expected,"fnguide_value":fg,"classification":category,
                    "raw_account_id":ev.get("account_id"),"raw_account_nm":ev.get("account_nm"),"raw_column":ev.get("column"),
                    "db_matches_raw_account":bool(ev.get("matched")),"other_fs_value":other_v}
            rows.append(item)
            # R1-style raw match is the only eligible correction source.
            if raw is not None and near(raw, expected):
                if not scale_suspect(db, raw):
                    candidates.append(item)
                else:
                    item["classification"] = "SCALE_SUSPECT"
    groups = defaultdict(list)
    for x in candidates:
        groups[(x["stock_code"],x["year"],x["report_type"],x["field"])].append(x)
    passed, held = [], []
    for g, xs in sorted(groups.items()):
        corr = {(int(x["id"]), x["field"]): float(x["raw_value"]) for x in xs}
        rr = c.execute("SELECT 1 FROM financial_data WHERE stock_code=%s AND year=%s AND report_type=%s AND quarter=0 LIMIT 1", (g[0],g[1],g[2])).fetchone()
        before = group_ok(c, *g) if rr else None
        after = group_ok(c, *g, corr=corr) if rr else None
        if after is True or (after is None and rr is None):
            for x in xs:
                x = dict(x); x["corrected_value"] = x["raw_value"]; x["group_check_before"] = before; x["group_check_after"] = after
                passed.append(x)
        else:
            held.append({"group": list(g), "cells": len(xs), "before": "NA" if before is None else before, "after": "NA" if after is None else after, "reason": "annual_row_missing" if rr is None else "group_ok_not_passed"})
    out = ROOT / "research_outputs/q2_mismatch_fix_candidates_20261030.json"
    class_counts = {f"{k[0]}|{k[1]}": v for k, v in stats.items()}
    dry_run = {"mode":"dry-run", "planned_cells":len(passed), "planned_rows":len({x['id'] for x in passed}),
               "backup_rows":len({x['id'] for x in passed}), "data_fix_log_rows":len(passed),
               "readback_checks":len(passed), "db_writes":0, "apply":False}
    payload = {"read_only": True, "db_writes": 0, "scope": "2026Q2 CFS/OFS six fields", "classification": class_counts,
               "excluded_counts": dict(excluded), "mismatch_cells": len(rows), "candidate_cells": len(passed), "candidate_groups": len({tuple((x['stock_code'],x['year'],x['report_type'],x['field'])) for x in passed}),
               "held_groups": held, "scale_rows": scale_rows, "dry_run": dry_run, "rows": passed}
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n")
    with out.with_suffix(".csv").open("w", newline="", encoding="utf-8-sig") as f:
        fields = list(passed[0]) if passed else ["id","stock_code","year","quarter","field"]
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(passed)
    print(json.dumps({"classification": class_counts, "excluded_counts": dict(excluded), "scale_rows": len(scale_rows), "mismatch_cells": len(rows), "candidate_cells": len(passed),
                      "candidate_groups": len({tuple((x['stock_code'],x['year'],x['report_type'],x['field'])) for x in passed}),
                      "group_failures": len(held), "output": str(out)}, ensure_ascii=False))

if __name__ == "__main__": main()
