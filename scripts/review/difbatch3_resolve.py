#!/usr/bin/env python3
from __future__ import annotations
import argparse, csv, gzip, json
from collections import Counter
from pathlib import Path

STATEMENT_PRIORITY = ("CIS", "IS", "BS")
FIELDS = {"revenue": "ifrs-full_Revenue", "operating_profit": ("dart_OperatingIncomeLoss", "ifrs-full_ProfitLossFromOperatingActivities"), "net_income": "ifrs-full_ProfitLoss", "total_assets": "ifrs-full_Assets", "total_liabilities": "ifrs-full_Liabilities"}
PARENT_NI = "ifrs-full_ProfitLossAttributableToOwnersOfParent"
CONTINUING_PARENT_NI = "ifrs-full_IncomeFromContinuingOperationsAttributableToOwnersOfParent"
FLOW = {"revenue", "operating_profit", "net_income"}
COL = {"revenue": 6, "operating_profit": 7, "net_income": 8, "total_assets": 9, "total_liabilities": 10}

def candidates(row):
    ev = json.loads(row["cell"]["evidence_json"])
    raw_path = Path(ev["raw_path"])
    field = row["cell"]["field"]
    if not raw_path.exists() and int(row["cell"].get("quarter", 0)) == 4:
        raw_path, _ = q4_sibling_paths(raw_path)
    with gzip.open(raw_path, "rt", encoding="utf-8") as fh:
        raw = json.load(fh)
    pairing_raw = raw
    if int(row["cell"].get("quarter", 0)) == 4 and field in FLOW:
        _, prior_path = q4_sibling_paths(raw_path)
        if prior_path.exists():
            with gzip.open(prior_path, "rt", encoding="utf-8") as fh:
                pairing_raw = json.load(fh)
    aid = ev.get("account_id") or FIELDS[field]
    if field == "net_income" and not ev.get("account_id"):
        def ok(r): return "ComprehensiveIncome" not in str(r.get("account_id", "")) and "포괄" not in str(r.get("account_nm", ""))
        eligible = [r for r in pairing_raw if ok(r) and r.get("sj_div") in STATEMENT_PRIORITY and str(r.get("currency", "KRW")).upper() == "KRW"]
        parent = [r for r in eligible if r.get("account_id") in (PARENT_NI, CONTINUING_PARENT_NI)]
        if not parent:
            total = next((r for r in eligible if r.get("account_id") == "ifrs-full_ProfitLoss"), None)
            custom = [r for r in eligible if r.get("account_id") == "-표준계정코드 미사용-" and "지배" in str(r.get("account_nm", "")) and "비지배" not in str(r.get("account_nm", ""))]
            nci = [r for r in eligible if "비지배" in str(r.get("account_nm", ""))]
            if total:
                try:
                    amount = "thstrm_add_amount" if int(row["cell"].get("quarter", 0)) == 4 else "thstrm_amount"
                    target = float(total[amount])
                    parent = [p for p in custom if any(abs(float(p[amount]) + float(n[amount]) - target) <= 2_000_000 for n in nci)]
                except (KeyError, TypeError, ValueError): parent = []
                if not parent: parent = [total]
            elif custom:
                parent = [custom[0]]
        hits = parent or [r for r in raw if r.get("account_id") == aid and r.get("sj_div") in STATEMENT_PRIORITY and str(r.get("currency", "KRW")).upper() == "KRW"]
    else:
        ids = aid if isinstance(aid, tuple) else (aid,)
        hits = [r for r in raw if r.get("account_id") in ids and str(r.get("currency", "KRW")).upper() == "KRW"]
        if field == "operating_profit":
            by_id = {r.get("account_id"): r for r in hits}
            if len(by_id) == 2:
                values = {_num(r.get("thstrm_amount")) for r in by_id.values()}
                if len(values) != 1:
                    hits = []
    ev = {**ev, "raw_path": str(raw_path)}
    return ev, hits

def resolve(row):
    ev, matches = candidates(row)
    if row["cell"].get("field") == "net_income":
        parent = [r for r in matches if "ComprehensiveIncome" not in str(r.get("account_id", "")) and "포괄" not in str(r.get("account_nm", "")) and (r.get("account_id") == PARENT_NI or any(x in str(r.get("account_nm", "")) for x in ("소유주지분순이익", "소유주지분당기순이익", "지배기업의 소유주지분")))]
        if parent:
            matches = parent
    eligible = [r for r in matches if r.get("sj_div") in STATEMENT_PRIORITY]
    if len(eligible) == 1:
        return eligible[0], "statement_subtotal", ev, matches
    vals = [int(r["thstrm_amount"]) for r in eligible if str(r.get("thstrm_amount", "")).lstrip("-").isdigit()]
    if vals and max(vals) - min(vals) <= 2_000_000:
        return eligible[0], "agree_within_2m", ev, matches
    return None, "ambiguous_after_policy", ev, matches

def _num(v):
    try: return None if v in (None, "", "null") else float(v)
    except (TypeError, ValueError): return None

def q4_sibling_paths(raw_path):
    name = Path(raw_path).name
    if "_0_" in name: return Path(raw_path), Path(raw_path).with_name(name.replace("_0_", "_3_"))
    return Path(raw_path).with_name(name.replace("_4_", "_0_")), Path(raw_path).with_name(name.replace("_4_", "_3_"))

def selected_value(row, selected, ev):
    if row["cell"].get("field") not in FLOW or int(row["cell"].get("quarter", 0)) != 4:
        return _num(selected.get("thstrm_amount"))
    annual, prior = q4_sibling_paths(ev["raw_path"])
    if not annual.exists() or not prior.exists():
        return None
    with gzip.open(annual, "rt", encoding="utf-8") as fh: annual_rows = json.load(fh)
    with gzip.open(prior, "rt", encoding="utf-8") as fh: prior_rows = json.load(fh)
    aid = selected.get("account_id")
    al = [r for r in annual_rows if r.get("account_id") == aid and str(r.get("currency", "KRW")).upper() == "KRW"]
    pl = [r for r in prior_rows if r.get("account_id") == aid and str(r.get("currency", "KRW")).upper() == "KRW"]
    if not al or not pl: return None
    annual_amount = _num(al[0].get("thstrm_amount"))
    prior_amount = _num(pl[0].get("thstrm_add_amount") or pl[0].get("thstrm_amount"))
    return None if annual_amount is None or prior_amount is None else annual_amount - prior_amount

def validate(owner_csv, connect):
    problems = []
    rows = list(csv.DictReader(open(owner_csv, encoding="utf-8")))
    keys = [(r["stock_code"], int(r["year"]), int(r["quarter"]), r["report_type"], r["field"]) for r in rows]
    with connect(readonly=True, timeout=120) as db:
        found = {}
        for code, year, quarter, basis, field in keys:
            rec = db.execute("SELECT id,year,quarter,is_annual,report_type,stock_code,revenue,operating_profit,net_income,total_assets,total_liabilities FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND is_annual=false AND report_type=%s", (code, year, quarter, basis)).fetchone()
            ext = db.execute("SELECT fnguide_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s", (code, year, quarter, basis, field)).fetchone()
            found[(code, year, quarter, basis, field)] = (rec, None if ext is None else _num(ext[0]))
    for r in rows:
        key = (r["stock_code"], int(r["year"]), int(r["quarter"]), r["report_type"], r["field"])
        rec, ext = found[key]; before, after = _num(r["before"]), _num(r["after"])
        if rec is None: problems.append({"key": key, "reason": "db_row_missing"}); continue
        if _num(rec[COL[r["field"]]]) != before: problems.append({"key": key, "reason": "before_mismatch"})
        if after is None: problems.append({"key": key, "reason": "after_missing"}); continue
        external_ok = ext is None or abs(after - ext) <= 2_000_000
        ratio = None if before in (None, 0) else after / before
        ratio_ok = ratio is not None and 0.5 <= ratio <= 2
        if not external_ok and not ratio_ok: problems.append({"key": key, "reason": "external_mismatch"})
    return problems

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--dropped", required=True); ap.add_argument("--owner-csv", required=True); ap.add_argument("--summary", required=True); ap.add_argument("--validate-db", action="store_true"); a = ap.parse_args()
    rows = [r for r in json.loads(Path(a.dropped).read_text()) if r.get("reason") == "raw_line_ambiguous"]
    out, patterns, reasons = [], Counter(), Counter()
    for row in rows:
        ev, matches = candidates(row); patterns[f"{'+'.join(sorted({m.get('sj_div','?') for m in matches}))}:{len(matches)}"] += 1
        selected, rule, ev, _ = resolve(row)
        if selected:
            after = selected_value(row, selected, ev)
            before = _num(row["cell"].get("before"))
            ratio = None if before in (None, 0) else after / before if after is not None else None
            if after is None:
                rule = "q4_source_missing"
            elif before is not None and abs(after - before) <= 2_000_000:
                rule = "no_op"
            elif ratio is None or not (0.5 <= ratio <= 2):
                rule = "ratio_outside_0_5_2"
            else:
                c = dict(row["cell"]); c["after"] = str(after); c["evidence_json"] = json.dumps({**ev, "selected_lines": [selected], "derived_after": after, "ratio": ratio, "rule": rule}, ensure_ascii=False); out.append(c)
        reasons[rule] += 1
    Path(a.owner_csv).parent.mkdir(parents=True, exist_ok=True)
    with open(a.owner_csv, "w", newline="", encoding="utf-8") as fh:
        if out: w = csv.DictWriter(fh, fieldnames=out[0]); w.writeheader(); w.writerows(out)
    problems = []
    if a.validate_db:
        import sys; sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from db_compat import connect_primary_db
        problems = validate(a.owner_csv, connect_primary_db)
        rejected = {tuple(p["key"]) for p in problems}
        if rejected:
            out = [r for r in out if (r["stock_code"], int(r["year"]), int(r["quarter"]), r["report_type"], r["field"]) not in rejected]
            with open(a.owner_csv, "w", newline="", encoding="utf-8") as fh:
                if out:
                    w = csv.DictWriter(fh, fieldnames=out[0]); w.writeheader(); w.writerows(out)
            reasons["db_or_external_gate_rejected"] += len(rejected)
            problems = validate(a.owner_csv, connect_primary_db)
    s = {"input": len(rows), "kept": len(out), "dropped": len(rows)-len(out), "pattern_counts": dict(patterns), "resolution_counts": dict(reasons), "preflight_problems": problems, "db_writes": 0}
    Path(a.summary).write_text(json.dumps(s, indent=2, ensure_ascii=False)+"\n"); print(json.dumps(s, ensure_ascii=False))
    raise SystemExit(1 if problems else 0)

if __name__ == "__main__": main()
