#!/usr/bin/env python3
"""Build NULL-only DART-backed income-statement owner CSVs (read-only)."""
from __future__ import annotations

import argparse, csv, json, os, sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "review"))
from owner_raw_check import RawSource, expected_value, fiscal_key_fn  # noqa: E402

FIELDS = ("gross_profit", "cost_of_sales", "tax_expense", "pretax_income")
HEADER = ("op", "table", "stock_code", "year", "quarter", "is_annual", "report_type",
          "field", "row_id", "before", "after", "evidence_json", "source_job")

def truthy(v):
    return str(v).strip().lower() in {"1", "true", "t", "yes", "y"}

def cell_key(r):
    return (str(r["stock_code"]).zfill(6), int(r["year"]), int(r["quarter"]),
            truthy(r["is_annual"]), str(r["report_type"]).upper(), r["field"])

def recent_owner_keys(plan: Path, now=None):
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=3)
    keys = set()
    for p in plan.glob("*/owner*.csv"):
        mtime = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc)
        if mtime < cutoff:
            continue
        with p.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                try:
                    keys.add(cell_key(r))
                except (KeyError, TypeError, ValueError):
                    continue
    return keys

def shard(rows, size=2000):
    return [rows[i:i + size] for i in range(0, len(rows), size)]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True); ap.add_argument("--raw-root", required=True)
    ap.add_argument("--plan", required=True); ap.add_argument("--years", default="2020:2025")
    a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    y0, y1 = map(int, a.years.split(":"))
    from db_compat import connect_primary_db
    conn = connect_primary_db(timeout=900, readonly=True)
    cols = ",".join(FIELDS)
    rows = conn.execute(f"SELECT id,stock_code,year,quarter,is_annual,report_type,{cols} FROM financial_data WHERE year BETWEEN %s AND %s AND ({' OR '.join(f'{f} IS NULL' for f in FIELDS)}) ORDER BY id", (y0, y1)).fetchall()
    conn.close()
    excluded = recent_owner_keys(Path(a.plan))
    src = RawSource([a.raw_root])
    key = fiscal_key_fn(assume_december=False)
    stats = {f: Counter(total=0, kept=0, excluded=0, no_file=0, no_line=0, other=0) for f in FIELDS}
    kept = []
    emitted = set()
    for row in rows:
        d = dict(row); ann = bool(d["is_annual"]); q = 0 if ann and d["quarter"] is None else int(d["quarter"])
        for f in FIELDS:
            if d[f] is not None: continue
            stats[f]["total"] += 1
            r = {"stock_code": d["stock_code"], "year": d["year"], "quarter": q, "is_annual": ann, "report_type": d["report_type"], "field": f}
            if cell_key(r) in excluded:
                stats[f]["excluded"] += 1; continue
            if cell_key(r) in emitted:
                stats[f]["other"] += 1; continue
            exp = expected_value(src, key, d["stock_code"], d["year"], q, ann, d["report_type"], f)
            if exp["value"] is None:
                reason = exp.get("missing") or "other"; stats[f][reason if reason in {"no_file", "no_line"} else "other"] += 1; continue
            stats[f]["kept"] += 1
            emitted.add(cell_key(r))
            ev = {"raw_path": exp["files"], "basis": d["report_type"], "how": exp["how"]}
            kept.append({"op":"UPDATE_NULL_ONLY", "table":"financial_data", "stock_code":str(d["stock_code"]).zfill(6), "year":d["year"], "quarter":q, "is_annual":str(ann).lower(), "report_type":d["report_type"], "field":f, "row_id":d["id"], "before":"", "after":repr(exp["value"]), "evidence_json":json.dumps(ev, sort_keys=True), "source_job":"IS4FILL1"})
    for i, part in enumerate(shard(kept), 1):
        p = out / f"owner_is4fill1_{i:02d}.csv"
        with p.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=HEADER); w.writeheader(); w.writerows(part)
    (out / "summary.json").write_text(json.dumps({"rows_queried":len(rows),"kept_total":len(kept),"excluded_total":sum(x["excluded"] for x in stats.values()),"by_field":{f:dict(v) for f,v in stats.items()}}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"rows_queried":len(rows),"kept_total":len(kept),"shards":len(shard(kept)),"by_field":{f:dict(v) for f,v in stats.items()}}, sort_keys=True))

if __name__ == "__main__": main()
