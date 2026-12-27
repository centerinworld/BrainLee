#!/usr/bin/env python3
"""Q3 unit/C13 non-December re-audit.  PostgreSQL and DART are read-only.

The 2026-10-26 candidates were committed in c695476.  This script deliberately
does not import the old verdicts as truth: it re-reads the DART raw files,
applies the shared fiscal-key/account mapping, and emits correction/exception
plans only.  No INSERT/UPDATE/DELETE is present by design.
"""
from __future__ import annotations

import argparse, csv, gzip, hashlib, json, math, subprocess, sys
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs"
sys.path.insert(0, str(ROOT))
from fin_norm import raw, dart_key_for_fiscal

TOL = 2_000_000.0
MULTIPLIERS = (1, 1_000, 1_000_000)
KST = timezone(timedelta(hours=9))

_REQUIRED_EVIDENCE = ("statement_scope", "account_id", "unit", "period_start",
                      "period_end", "fiscal_year", "fiscal_quarter",
                      "restatement_provenance")


def _first(mapping, *names):
    for name in names:
        if name in mapping and mapping[name] not in (None, ""):
            return mapping[name]
    return None


_EVIDENCE_ALIASES = {
    "statement_scope": ("statement_scope", "scope", "sj_div"),
    "account_id": ("account_id", "accountId"),
    "unit": ("unit", "currency", "unit_name"),
    "period_start": ("period_start",),
    "period_end": ("period_end",),
    "fiscal_year": ("fiscal_year",),
    "fiscal_quarter": ("fiscal_quarter",),
    "restatement_provenance": ("restatement_provenance", "restated_from", "restatement"),
    "source_id": ("source_id", "rcept_no", "mapped_file"),
}


def _evidence_value(mapping, field):
    return _first(mapping, *_EVIDENCE_ALIASES[field])


def _evidence_channels(cell):
    """Return channels without allowing one untrusted channel to overwrite another."""
    channels = []
    for name in ("evidence", "raw", "source", "source_row"):
        value = cell.get(name)
        if value is not None:
            if not isinstance(value, dict):
                return [], ["evidence_channel_invalid"]
            channels.append((name, value))
    if not channels:
        return [], ["source_provenance_missing"]
    reasons = []
    for field in _EVIDENCE_ALIASES:
        values = []
        for name, channel in channels:
            value = _evidence_value(channel, field)
            if value not in (None, ""):
                values.append((name, value))
        if len({json.dumps(value, sort_keys=True, default=str) for _, value in values}) > 1:
            reasons.append("conflicting_evidence")
    return channels, reasons


def evaluate_c13_cell(cell):
    """Evaluate one artifact cell at the public CLI boundary.

    The artifact is untrusted evidence.  In particular, a numeric match cannot
    pass unless the source row proves the same fiscal basis, statement scope,
    account, unit, period, and restatement lineage.  Missing or contradictory
    evidence is deliberately unresolved (never a correction/exception).
    """
    c = dict(cell or {})
    channels, reasons = _evidence_channels(c)
    merged = {}
    for _, channel in channels:
        for key, value in channel.items():
            if value not in (None, "") and key not in merged:
                merged[key] = value
    if not any(_evidence_value(channel, "source_id") not in (None, "") for _, channel in channels):
        reasons.append("source_provenance_missing")
    fs = str(_first(c, "report_type", "fs", "basis") or "").upper()
    if fs not in {"CFS", "OFS"}:
        reasons.append("basis_missing_or_invalid")
    expected_scope = "consolidated" if fs == "CFS" else "separate"
    scope = str(_first(merged, "statement_scope", "scope", "sj_div") or "").lower()
    scope_aliases = {"cfs": "consolidated", "ofs": "separate", "consolidated": "consolidated", "separate": "separate"}
    if scope_aliases.get(scope) != expected_scope:
        reasons.append("statement_scope_mismatch")
    account = _first(merged, "account_id", "accountId")
    if not account:
        reasons.append("account_identity_missing")
    unit = str(_first(merged, "unit", "currency", "unit_name") or "").upper()
    expected_unit = str(_first(c, "expected_unit") or "KRW").upper()
    if unit != expected_unit:
        reasons.append("unit_mismatch")
    fy, fq = _first(c, "year", "fiscal_year"), _first(c, "quarter", "fiscal_quarter")
    if _first(merged, "fiscal_year") != fy or _first(merged, "fiscal_quarter") != fq:
        reasons.append("fiscal_period_mismatch")
    ps, pe = _first(merged, "period_start"), _first(merged, "period_end")
    if not ps or not pe or (_first(c, "expected_period_start") and ps != c["expected_period_start"]) or (_first(c, "expected_period_end") and pe != c["expected_period_end"]):
        reasons.append("period_mismatch")
    restated = _first(merged, "restatement_provenance", "restated_from", "restatement")
    if not restated:
        reasons.append("restatement_provenance_missing")
    if _first(merged, "calendar_quarter", "calendar_period") and not _first(merged, "fiscal_period"):
        reasons.append("calendar_quarter_substitution")
    conflicts = _first(c, "conflicts", "conflicting_evidence") or []
    if conflicts:
        reasons.append("conflicting_evidence")
    status = str(_first(c, "status", "numeric_status") or "").upper()
    if status and status not in {"MATCH", "PASS"}:
        reasons.append("numeric_evidence_unresolved")
    passed = not reasons
    key = [c.get("stock_code"), int(fy) if str(fy).isdigit() else fy, int(fq) if str(fq).isdigit() else fq, c.get("field")]
    return {"cell": key, "verdict": "PASS" if passed else "UNRESOLVED",
            "verdict_line": "VERDICT: PASS" if passed else "VERDICT: REJECT | " + ",".join(sorted(set(reasons))),
            "provenance": {"source_id": _first(merged, "source_id", "rcept_no", "mapped_file"),
                           "account_id": account, "statement_scope": scope_aliases.get(scope), "basis": fs,
                           "unit": unit, "period_start": ps, "period_end": pe,
                           "restatement_provenance": restated},
            "reasons": sorted(set(reasons))}


def audit_c13_artifact(payload):
    rows = payload.get("rows", payload if isinstance(payload, list) else [])
    results = [evaluate_c13_cell(row) for row in rows]
    results.sort(key=lambda x: tuple("" if v is None else str(v) for v in x["cell"]))
    return {"results": results, "db_writes": 0, "read_only": True,
            "verdicts": {"pass": sum(r["verdict"] == "PASS" for r in results),
                         "unresolved": sum(r["verdict"] != "PASS" for r in results)}}


def run_c13_cli(path):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    out = audit_c13_artifact(payload)
    print(json.dumps(out, ensure_ascii=False, sort_keys=True, indent=2))
    print("VERDICT: PASS" if out["verdicts"]["unresolved"] == 0 else "VERDICT: REJECT | unresolved_evidence")
    return 0 if out["verdicts"]["unresolved"] == 0 else 2

def git_show(path: str):
    return json.loads(subprocess.check_output(["git", "-C", str(ROOT), "show", "c695476:" + path]))

def num(v):
    if v is None or v == "": return None
    try: return float(str(v).replace(",", ""))
    except (TypeError, ValueError): return None

def close(a, b):
    return a is not None and b is not None and abs(a-b) <= TOL

def multiplier_match(db, dart):
    if db is None or dart is None: return {"status":"ACCOUNT_UNAVAILABLE", "multiplier":None}
    for m in MULTIPLIERS:
        # A raw absolute tolerance alone would accept an EPS value (97) as
        # operating profit (52,805).  Reject that account-selection shape even
        # though the difference is below 2m; the scale ratio is the evidence.
        candidate = dart*m
        ratio = max(abs(db), abs(candidate)) / max(min(abs(db), abs(candidate)), 1.0)
        if close(db, candidate) and ratio <= 10:
            return {"status":"MATCH" if m == 1 else "UNIT_SCALE", "multiplier":m,
                    "canonical_value":dart, "difference":db-dart*m}
    return {"status":"MISMATCH", "multiplier":None, "canonical_value":dart,
            "difference":db-dart}

def raw_for(code, year, q, fs, field):
    # Q3 financial_data stores the three-month value.  DART's thstrm_amount is
    # the three-month column; thstrm_add_amount is YTD and must not be mixed in.
    col = "thstrm_amount"
    by, bq = dart_key_for_fiscal(code, int(year), int(q))
    p = ROOT.parent / "data_raw" / "dart_fnltt" / code / f"{by}_{bq}_{fs}.json.gz"
    value = raw(code, int(year), int(q), fs, field, col)
    rcept = None; account_id = None; account_nm = None; currency = None
    if p.exists():
        rows = json.loads(gzip.decompress(p.read_bytes()))
        currency = rows[0].get("currency") if rows else None
        # Use the shared extractor's selected value, then identify the evidence row.
        for r in rows:
            vals = [r.get(col), r.get("thstrm_amount")]
            if value is not None and any(num(x) is not None and abs(num(x)-value) <= 0.5 for x in vals):
                account_id, account_nm, rcept = r.get("account_id"), r.get("account_nm"), r.get("rcept_no")
                break
    return {"value":value, "mapped_file":str(p), "dart_key":[by,bq], "rcept_no":rcept,
            "account_id":account_id, "account_nm":account_nm, "currency":currency,
            "file_exists":p.exists(), "column":col}

def q3_audit(conn):
    source = git_show("research_outputs/q3_unit_errors_dryrun_20261026.json")
    rows = []
    field_counts = Counter(); physical_keys = Counter()
    for item in source["rows"]:
        key = (item["table"], item["stock_code"], int(item["year"]), int(item["quarter"]), item["report_type"])
        physical_keys[key] += 1
        table = item["table"]
        db = conn.execute(f"SELECT * FROM {table} WHERE id=%s", (item["id"],)).fetchone()
        if not db: continue
        dbd = dict(db)
        fields = [f["field"] for f in item.get("fields", [])]
        # Ignore fields for which the old artifact never had a candidate; still record them as unavailable.
        out_fields = []
        for field in fields:
            if field not in {"revenue","operating_profit","net_income","total_assets","total_liabilities","total_equity","operating_cf","investing_cf","financing_cf","capex"}: continue
            ev = raw_for(item["stock_code"], item["year"], item["quarter"], item["report_type"], field)
            verdict = multiplier_match(num(dbd.get(field)), ev["value"])
            if not ev["file_exists"] or ev["value"] is None:
                verdict = {"status":"ACCOUNT_UNAVAILABLE", "multiplier":None, "canonical_value":None}
            field_counts[verdict["status"]] += 1
            if verdict["status"] == "UNIT_SCALE": field_counts[f"x{verdict['multiplier']}"] += 1
            out_fields.append({"field":field,"db_value":dbd.get(field),"raw":ev,**verdict})
        rows.append({"table":table,"id":item["id"],"stock_code":item["stock_code"],"year":int(item["year"]),"quarter":int(item["quarter"]),"report_type":item["report_type"],"fields":out_fields})
    duplicates = [{"key":list(k),"physical_rows":n} for k,n in physical_keys.items() if n > 1]
    # Annual cross-check is intentionally descriptive: the data may be YTD, so a failure is not silently treated as a correction.
    cross = []
    for item in rows:
        if item["table"] != "financial_data": continue
        code, year, fs = item["stock_code"], item["year"], item["report_type"]
        qrows = conn.execute("SELECT quarter,revenue,operating_profit,net_income FROM financial_data WHERE stock_code=%s AND year=%s AND report_type=%s ORDER BY quarter",(code,year,fs)).fetchall()
        for field in ("revenue","operating_profit","net_income"):
            vals={int(r[0]):r[field] for r in qrows if r[0] is not None}; annual=vals.get(0); qs=[vals.get(i) for i in (1,2,3,4)]
            cross.append({"stock_code":code,"year":year,"report_type":fs,"field":field,"annual":annual,"quarters":qs,"status":"PASS" if annual is not None and all(v is not None for v in qs) and abs(sum(qs)-annual)<=TOL else "INSUFFICIENT_OR_NOT_QUARTERLY"})
    return {"physical_rows":len(source["rows"]),"unique_keys":len(physical_keys),"duplicates":duplicates,"rows":rows,"field_counts":dict(field_counts),"annual_crosscheck":cross}

def c13_audit(conn):
    source = git_show("research_outputs/c13_residual32_verdicts_20261026.json")
    rows=[]
    for item in source["rows"]:
        if item.get("group") != "NONDEC": continue
        code,year,q,fs,field=item["stock_code"],int(item["year"]),int(item["quarter"]),item["fs"],item["field"]
        fiscal = conn.execute("SELECT config_value FROM stock_collection_config WHERE stock_code=%s AND config_key IN ('fs_quirk:fiscal_period','fs_quirk:fiscal_month') ORDER BY updated_at DESC NULLS LAST LIMIT 1",(code,)).fetchone()
        ev = raw_for(code,year,q,fs,field)
        verdict=multiplier_match(num(item.get("db_value")),ev["value"])
        fiscal_month = num(fiscal[0]) if fiscal else None
        basis="FISCAL_PERIOD_BASIS" if fiscal_month not in (None,12) and verdict["status"]=="MATCH" and ev["file_exists"] else ("DB_ERROR" if verdict["status"] in {"MISMATCH","UNIT_SCALE"} else "UNRESOLVED")
        rows.append({"stock_code":code,"year":year,"quarter":q,"report_type":fs,"field":field,"fiscal_period_config":fiscal[0] if fiscal else None,"db_value":item.get("db_value"),"fnguide_value":item.get("fnguide_value"),"raw":ev,**verdict,"basis_verdict":basis})
    return {"requested_cells":8,"rows":rows,"counts":dict(Counter(r["basis_verdict"] for r in rows))}

def main():
    parser = argparse.ArgumentParser(description="Read-only C13 evidence audit")
    parser.add_argument("--c13-input", type=Path, help="JSON C13 artifact for boundary-only evaluation")
    args = parser.parse_args()
    if args.c13_input:
        return run_c13_cli(args.c13_input)
    from db_compat import connect_primary_db
    conn=connect_primary_db(readonly=True,timeout=120)
    q3=q3_audit(conn); c13=c13_audit(conn)
    now=datetime.now(KST).isoformat(timespec="seconds")
    dirty=bool(subprocess.check_output(["git","-C",str(ROOT),"status","--porcelain"],text=True).strip())
    meta={"generated_at":now,"source_commit":"c695476","current_head":subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip(),"git_dirty":dirty,"db_writes":0,"read_only":True,"tolerance_krw":TOL}
    q3out={"metadata":meta,"audit":q3,"dry_run":{"correction_candidates":[r for x in q3["rows"] for r in x["fields"] if r["status"] in {"MISMATCH","UNIT_SCALE"}],"planned_apply":False,"approval_ref":"user_approval_required_q3_field_corrections"}}
    c13out={"metadata":meta,"audit":c13,"dry_run":{"correction_candidates":[r for r in c13["rows"] if r["basis_verdict"]=="DB_ERROR"],"exception_candidates":[r for r in c13["rows"] if r["basis_verdict"]=="FISCAL_PERIOD_BASIS"],"planned_apply":False,"approval_ref":"user_approval_required_c13_nondec"}}
    (OUT/"q3_unit_errors_reaudit_20261027.json").write_text(json.dumps(q3out,ensure_ascii=False,indent=2)+"\n")
    (OUT/"c13_nondec_reaudit_20261027.json").write_text(json.dumps(c13out,ensure_ascii=False,indent=2)+"\n")
    with (OUT/"q3_unit_errors_reaudit_20261027.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w=csv.DictWriter(f, fieldnames=["table","id","stock_code","year","quarter","report_type","field","db_value","canonical_value","status","multiplier","rcept_no","account_id"]); w.writeheader()
        for x in q3["rows"]:
            for v in x["fields"]:
                w.writerow({"table":x["table"],"id":x["id"],"stock_code":x["stock_code"],"year":x["year"],"quarter":x["quarter"],"report_type":x["report_type"],"field":v["field"],"db_value":v.get("db_value"),"canonical_value":v.get("canonical_value"),"status":v["status"],"multiplier":v.get("multiplier"),"rcept_no":v["raw"].get("rcept_no"),"account_id":v["raw"].get("account_id")})
    with (OUT/"c13_nondec_reaudit_20261027.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w=csv.DictWriter(f, fieldnames=["stock_code","year","quarter","report_type","field","fiscal_period_config","db_value","fnguide_value","raw_value","mapped_file","status","basis_verdict","rcept_no"]); w.writeheader()
        for v in c13["rows"]:
            w.writerow({"stock_code":v["stock_code"],"year":v["year"],"quarter":v["quarter"],"report_type":v["report_type"],"field":v["field"],"fiscal_period_config":v["fiscal_period_config"],"db_value":v["db_value"],"fnguide_value":v["fnguide_value"],"raw_value":v["raw"].get("value"),"mapped_file":v["raw"].get("mapped_file"),"status":v["status"],"basis_verdict":v["basis_verdict"],"rcept_no":v["raw"].get("rcept_no")})
    plan={"metadata":meta,"q3":{"correction_count":len(q3out["dry_run"]["correction_candidates"]),"exception_count":0},"c13":{"correction_count":len(c13out["dry_run"]["correction_candidates"]),"exception_count":len(c13out["dry_run"]["exception_candidates"])},"apply":False,"contract":"A6 backup/data_fix_log/readback/idempotency contract; this file is dry-run only"}
    (OUT/"q3_c13_correction_exception_dryrun_20261027.json").write_text(json.dumps(plan,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"q3":q3["field_counts"],"q3_physical":q3["physical_rows"],"q3_unique":q3["unique_keys"],"q3_duplicates":q3["duplicates"],"c13":c13["counts"],"c13_rows":c13["rows"],"db_writes":0},ensure_ascii=False,indent=2))

if __name__=="__main__": main()
