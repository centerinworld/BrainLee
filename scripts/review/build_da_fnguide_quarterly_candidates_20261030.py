#!/usr/bin/env python3
"""Build read-only quarterly D&A candidates from verified wcomp raw mappings.

The output is intentionally compatible with the existing v5 group/applier shape.
No database writes are performed.
"""
import argparse, json, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
from scripts.review.compare_db_vs_fnguide_raw_20261003 import RAW, parse_code
from scripts.review.depreciation_rules import is_depreciation_account

TOL = 2_000_000

def _raw_codes(since):
    for d in sorted(p for p in RAW.iterdir() if p.is_dir()):
        files = list(d.glob("*.json.gz"))
        if not files:
            continue
        newest = max(files, key=lambda p: p.stat().st_mtime)
        if since and newest.stat().st_mtime < since:
            continue
        yield d.name

def _row(table, field, code, year, q, fs, current, correction, kind, q3, group):
    return {"id": None, "table": table, "stock_code": code, "year": year, "quarter": q,
            "is_annual": q == 0, "report_type": fs, "field": field,
            "current_value": current, "correction_value": correction,
            "row_kind": kind, "q3_cumulative": q3, "group_key": group,
            "source": "fnguide_wcomp_parse_code"}

def _annual_2025(parsed, fs):
    vals = parsed.get((2025, 0, fs), {})
    if vals.get("_precision") in ("eok", "억원", "rounded"):
        return None
    return vals.get("depreciation")

def build(conn, since=None):
    held = Counter(); rows = []; groups = defaultdict(list)
    for code in _raw_codes(since):
        parsed, _ = parse_code(code)
        for (year, q, fs), vals in parsed.items():
            if not isinstance(q, int) or q not in (1, 2, 3, 4):
                continue
            dep = vals.get("depreciation")
            if dep is None:
                held["FG_DA_MISSING"] += 1; continue
            # parse_code is the approved raw mapping; reject explicit rounded/eok markers if added upstream.
            if vals.get("_precision") in ("eok", "억원", "rounded"):
                held["FG_UNIT_ROUNDED_OR_UNKNOWN"] += 1; continue
            prior = []
            if q == 4:
                # 2025 Q4 is taken directly from the raw quarter column; no annual-minus-YTD derivation.
                db = conn.execute("SELECT id,depreciation_q,depreciation,data_source FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=4 AND is_annual=0 AND report_type=? ORDER BY id DESC LIMIT 1", (code, year, fs)).fetchone()
                if year != 2025:
                    continue
                if not db:
                    held["NO_CASHFLOW_ROW"] += 1; continue
                g = f"cash_flow_data|{code}|{year}|{fs}|depreciation_q"
                row = _row("cash_flow_data", "depreciation_q", code, year, q, fs, db[1], dep, "quarter_3m_direct_q4", None, g); row["id"] = int(db[0]); row["data_source"] = db[3]; row["fg_annual_2025"] = _annual_2025(parsed, fs); rows.append(row); groups[g].append(row)
                continue
            for pq in (1, 2, 3):
                if pq > q: break
                pv = parsed.get((year, pq, fs), {}).get("depreciation")
                if pv is None:
                    prior = []; break
                prior.append(pv)
            if not prior:
                held["MISSING_PRIOR_QUARTER"] += 1; continue
            cum = sum(prior)
            g = f"cash_flow_data|{code}|{year}|{fs}|depreciation"
            db = conn.execute("SELECT id,depreciation_q,depreciation,data_source FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=? AND is_annual=0 AND report_type=? ORDER BY id DESC LIMIT 1", (code, year, q, fs)).fetchone()
            if not db:
                held["NO_CASHFLOW_ROW"] += 1; continue
            row = _row("cash_flow_data", "depreciation_q", code, year, q, fs, db[1], dep, "quarter_3m", sum(prior[:q]), g); row["id"] = int(db[0]); row["data_source"] = db[3]; row["fg_annual_2025"] = _annual_2025(parsed, fs); rows.append(row); groups[g].append(row)
            row = _row("cash_flow_data", "depreciation", code, year, q, fs, db[2], cum, "quarter_cumulative", cum, g); row["id"] = int(db[0]); row["data_source"] = db[3]; row["fg_annual_2025"] = _annual_2025(parsed, fs); rows.append(row); groups[g].append(row)
            # financial_data quarterly semantics are mixed in the live DB; do not guess 3m vs cumulative.
            held["FINANCIAL_DA_SEMANTICS_AMBIGUOUS"] += 1
    return rows, groups, held

def legacy_q4_anomalies(conn):
    return [dict(r) for r in conn.execute("""SELECT stock_code,year,quarter,depreciation_q,depreciation,data_source
        FROM cash_flow_data WHERE quarter=4 AND is_annual=0 AND year IN (2023,2024)
          AND (depreciation_q < 0 OR (depreciation IS NOT NULL AND abs(depreciation_q) > abs(depreciation)*0.6))
        ORDER BY year,stock_code""").fetchall()]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--since", help="YYYYMMDD raw-file mtime lower bound"); ap.add_argument("--output", default="research_outputs/da_fnguide_quarterly_candidates_20261030.json"); a = ap.parse_args()
    since = None
    if a.since:
        import datetime
        since = datetime.datetime.strptime(a.since, "%Y%m%d").timestamp()
    c = connect_primary_db(readonly=True, timeout=900)
    common_da_rule = is_depreciation_account("유형자산감가상각비")
    rows, groups, held = build(c, since)
    legacy = legacy_q4_anomalies(c)
    legacy_path = ROOT / "research_outputs" / "da_q4_legacy_anomalies_20261030.json"
    legacy_path.write_text(json.dumps({"read_only": True, "db_writes": 0, "years": [2023, 2024], "rows": legacy}, ensure_ascii=False, indent=2), encoding="utf-8")
    examples = [{"group_key": k, "rows": v} for k, v in list(groups.items())[:10]]
    out = {"approval_ref":"user_approved_20261029_da_pipeline_fnguide_dart_check", "read_only":True, "db_writes":0, "common_da_rule_loaded":common_da_rule, "since":a.since, "rows":rows, "groups":len(groups), "held_reason_counts":dict(held), "example_groups":examples, "q4_2025_depreciation_q_cells":sum(1 for x in rows if x["year"] == 2025 and x["quarter"] == 4)}
    Path(a.output).parent.mkdir(parents=True, exist_ok=True); Path(a.output).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"groups":len(groups),"rows":len(rows),"held_reason_counts":dict(held),"q4_2025_depreciation_q_cells":sum(1 for x in rows if x["year"] == 2025 and x["quarter"] == 4),"legacy_anomaly_rows":len(legacy),"db_writes":0,"output":a.output},ensure_ascii=False))
if __name__ == "__main__": main()
