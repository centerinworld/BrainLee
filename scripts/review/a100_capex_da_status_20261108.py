"""Read-only A-100 CapEx queue merge and D&A open-item status."""
from __future__ import annotations
import gzip, hashlib, json, re
from collections import Counter
from pathlib import Path
from datetime import date
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research_outputs"
RAW = ROOT.parent / "data_raw" / "dart_fnltt"

def key_tuple(k):
    return tuple(k[x] for x in ("stock_code", "year", "quarter", "report_type", "field"))

def merge_capex():
    old = json.loads((OUT / "sessionA_capex_null70_fetch_queue_20261108.json").read_text())
    xbrl = json.loads((OUT / "sessionA_capex_xbrl14_20261108.json").read_text())
    rows = {key_tuple(r["key"]): dict(r, queue_source="A-95") for r in old["rows"]}
    added = []
    for r in xbrl["rows"]:
        if r["classification"] not in {"DOCUMENT_MISSING_QUEUE", "DOCUMENT_COMPANION_MISSING"}:
            continue
        k = key_tuple(r["key"])
        if k in rows:
            rows[k]["merged_sources"] = sorted(set(rows[k].get("merged_sources", []) + ["A-100"]))
            continue
        missing = []
        if r["classification"] == "DOCUMENT_MISSING_QUEUE":
            missing = [f"{r['key']['stock_code']}/{r['key']['year']}_{r['key']['quarter']}_{r['key']['report_type']}.json.gz"]
        rows[k] = {"key": r["key"], "reason_code": "RAW_FILE_MISSING_QUEUE" if missing else "PRIOR_PERIOD_MISSING", "missing_files": missing, "raw_paths": r.get("document_paths", []), "rcept_nos": r.get("rcept_nos", []), "request_to": "세션1", "queue_source": "A-100"}
        added.append(r["key"])
    result = {"read_only": True, "db_writes": 0, "request_to": "세션1", "count": len(rows), "base_count": len(old["rows"]), "added_unique": len(added), "deduped_existing": 8-len(added) if len(added) <= 8 else 0, "rows": sorted(rows.values(), key=lambda x: key_tuple(x["key"]))}
    (OUT / "sessionA_capex_null70_fetch_queue_merged_20261108.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    return result

def raw_has_da(code, year, q, fs):
    qs = [0, 3] if q == 4 else [q]
    terms = ("감가상각", "상각비", "depreciation", "amortization")
    for qq in qs:
        p = RAW / str(code) / f"{year}_{qq}_{fs}.json.gz"
        if not p.exists():
            continue
        try:
            obj = json.loads(gzip.open(p, "rt", encoding="utf-8").read())
        except Exception:
            continue
        hits = []
        def walk(v):
            if isinstance(v, dict):
                nm = str(v.get("account_nm", "")) + " " + str(v.get("account_id", ""))
                if any(t.lower() in nm.lower() for t in terms): hits.append(nm)
                for vv in v.values(): walk(vv)
            elif isinstance(v, list):
                for vv in v: walk(vv)
        walk(obj)
        if hits:
            return True
    return False

def d_and_a():
    official = json.loads((OUT / "kpi_unresolved_keys_field_verif_20261108_063719.json").read_text())
    keys = official["areas"]["감가상각"]["keys"]
    assert len(keys) == 6756
    c = connect_primary_db(readonly=True)
    # Primary cause is mutually exclusive: protected marker, FG missing, DB NULL, stale snapshot, other.
    protected_tags = ("fnguide_direct_da_q", "restated_q", "q2_fix84", "fnguide_direct_capex_q")
    counts, rows = Counter(), []
    for k in keys:
        table = "cash_flow_data" if k["field"] == "depreciation" else "financial_data"
        col = k["field"]
        dbrow = c.execute(f"SELECT id, data_source, {col} FROM {table} WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY CASE WHEN is_annual=%s THEN 0 ELSE 1 END, id DESC LIMIT 1", (k["stock_code"], k["year"], k["quarter"], k["report_type"], k["quarter"]==0)).fetchone()
        ds = str(dbrow[1] or "") if dbrow else ""
        dbv = dbrow[2] if dbrow else k.get("db_value")
        fg = k.get("fnguide_value")
        fetched = None
        vf = c.execute("SELECT fnguide_fetched FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s ORDER BY verified_at DESC NULLS LAST LIMIT 1", (k["stock_code"], k["year"], k["quarter"], k["report_type"], k["field"])).fetchone()
        if vf: fetched = str(vf[0])[:10] if vf[0] else None
        if any(t in ds for t in protected_tags): cause = "protected_marker"
        elif fg is None: cause = "fnguide_value_missing"
        elif dbv is None: cause = "db_null"
        elif fetched != "2026-11-08" and fetched != "20261108": cause = "stale_snapshot"
        else: cause = "other"
        counts[cause] += 1
        rows.append(dict(k, data_source=ds, row_id=dbrow[0] if dbrow else None, fetched=fetched, primary_cause=cause))
    unres = 0
    for r in rows:
        if r["fnguide_value"] is None and not raw_has_da(r["stock_code"], r["year"], r["quarter"], r["report_type"]):
            unres += 1
    daily = json.loads((OUT / "da_fnguide_quarterly_candidates_daily_20261108_063821.json").read_text())
    daily_stocks = len({r.get("stock_code") for r in daily.get("rows", []) if r.get("stock_code")})
    stale = counts["stale_snapshot"]
    return {"official_run_id": official["run_id"], "official_unresolved": len(keys), "primary_cause_counts": dict(counts), "unresolvable_no_fnguide_and_no_dart_da_detail": unres, "refresh_speed": {"daily_artifact": "da_fnguide_quarterly_candidates_daily_20261108_063821.json", "groups": daily.get("groups"), "unique_stocks": daily_stocks, "stale_cells": stale, "estimated_days": (stale/daily_stocks if daily_stocks else None), "definition": "06:37 측정일에 FnGuide fetch 시각이 2026-11-08이 아닌 잔여를 stale로 계산"}, "sample_rows": rows[:20]}

def main():
    capex = merge_capex()
    da = d_and_a()
    mismatches = [r for r in json.loads((OUT/"sessionA_capex_xbrl14_20261108.json").read_text())["rows"] if r["classification"]=="CALCULATED_FNGUIDE_MISMATCH"]
    for r in mismatches:
        if not any(r.get("account_rows", [])):
            r["cause"] = "구성요소·합계 계정 행을 문서에서 추출하지 못함"
        elif r.get("fnguide_value") and abs(float(r.get("fnguide_value"))/max(abs(float(r.get("calculated_value") or 1)), 1)) >= 100:
            r["cause"] = "문서 단위 토큰 또는 금액 스케일 해석 차이"
        else:
            r["cause"] = "기간 또는 계정 정의 차이(원문·FnGuide 추가 대조 필요)"
    result = {"read_only": True, "db_writes": 0, "capex_queue": {k:v for k,v in capex.items() if k != "rows"}, "capex_mismatch_6": mismatches, "da": da}
    (OUT / "sessionA_da_open_item_status_20261108.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps({"capex_queue": result["capex_queue"], "da": {k:v for k,v in da.items() if k not in {"rows"}}}, ensure_ascii=False, indent=2))
if __name__ == "__main__": main()
