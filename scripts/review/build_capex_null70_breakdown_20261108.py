"""Read-only breakdown of the 70 unavailable CapEx cells."""
from __future__ import annotations
import gzip, json, re, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db

INPUT = ROOT / "research_outputs/sessionB_capex_null111_20261107.json"
DART013 = ROOT / "research_outputs/dart_013_periodic_audit_20261107_v3.jsonl"
UNVER = ROOT / "research_outputs/sessionA_unverifiable_dart013_20261108.json"
FETCH = ROOT / "research_outputs/fetch_request_consolidated_20261107.json"
OUTPUT = ROOT / "research_outputs/sessionA_capex_null70_breakdown_20261108.json"

def expected_paths(key):
    code, year, q, fs, _ = key
    qs = {0: [0], 1: [1], 2: [2, 1], 3: [3, 2], 4: [0, 3]}[int(q)]
    return [ROOT.parent / "data_raw/dart_fnltt" / str(code) / f"{year}_{x}_{fs}.json.gz" for x in qs]

def cf_rows(path):
    data = json.loads(gzip.open(path, "rt", encoding="utf-8").read())
    rows = data if isinstance(data, list) else data.get("list", [])
    return [r for r in rows if r.get("sj_div") == "CF"]

def ppe_rows(rows):
    terms = ("유형자산의 취득", "투자활동으로 분류된 유형자산의 취득", "토지의 취득", "건물의 취득", "기계장치의 취득", "건설중인자산의 취득", "차량운반구의 취득", "비품의 취득", "시설장치의 취득")
    return [r for r in rows if any(t in str(r.get("account_nm", "")) for t in terms)]

def main():
    d = json.loads(INPUT.read_text())
    rows = [r for r in d["rows"] if r.get("classification") == "raw_or_calculation_unavailable"]
    if len(rows) != 70: raise SystemExit(f"COUNT expected=70 actual={len(rows)}")
    audit = {}
    for line in DART013.read_text().splitlines():
        x = json.loads(line); audit[tuple(map(str, x["key"]))] = x
    unver_keys = {tuple([x["stock_code"], x["year"], x["quarter"], x["report_type"], x["field"]]) for x in json.loads(UNVER.read_text())["registration_targets"]}
    fetch = json.loads(FETCH.read_text()).get("files", [])
    fetch_text = json.dumps(fetch, ensure_ascii=False)
    conn = connect_primary_db(readonly=True)
    out = []
    for r in rows:
        key = tuple(r["key"]); code, year, q, fs, field = key
        paths = expected_paths(key); missing = [p for p in paths if not p.exists()]
        ak = tuple(map(str, key[:4])); ax = audit.get(ak, {})
        listed = ax.get("listed_date")
        if listed is None:
            z = conn.execute("select listed_date from stock_universe where stock_code=%s order by base_date desc limit 1", (str(code),)).fetchone()
            listed = str(z[0]) if z else None
        period_end = f"{year}-03-31" if int(q)==1 else f"{year}-06-30" if int(q)==2 else f"{year}-09-30" if int(q)==3 else f"{year}-12-31"
        pre = bool(listed and str(listed) > period_end)
        reason = None; detail = {}
        if missing:
            if ax.get("classification") == "DART_013_NO_FILING" and pre:
                reason = "UNVERIFIABLE_DART_013"
            elif ax.get("classification") == "XBRL_NOT_AVAILABLE":
                reason = "XBRL_NOT_PROVIDED"
            else:
                reason = "RAW_FILE_MISSING_QUEUE"
            detail = {"missing_files": [str(x) for x in missing], "fetch_request_match": any(str(x) in fetch_text for x in missing), "dart013_audit": ax.get("classification"), "pre_listing_period": pre}
            if reason == "UNVERIFIABLE_DART_013":
                ae = ax.get("evidence", {})
                detail.update({"queried_at": ae.get("queried_at"), "endpoint": ae.get("endpoint"), "response_code": ae.get("response_code"), "other_report_type_absent": ae.get("other_report_type_absent")})
        else:
            allrows = [cf_rows(p) for p in paths]
            hits = [ppe_rows(x) for x in allrows]
            usable = [bool(h and any(str(x.get("thstrm_amount", "")).strip() for x in h)) for h in hits]
            # Missing/blank prior-period CapEx prevents a quarter difference.
            if len(usable) > 1 and not usable[-1]:
                reason = "PRIOR_PERIOD_MISSING"
                detail = {"missing_role": "직전 분기 누계", "ppe_rows": [[{k: x.get(k) for k in ("account_id","account_nm","thstrm_amount","thstrm_add_amount","frmtrm_amount")} for x in h] for h in hits]}
            else:
                # Only classify as account-not-disclosed when the matching body ZIP
                # exists and its text has no PPE-acquisition section/row.
                missing_positions = [i for i, ok in enumerate(usable) if not ok]
                rcepts = r.get("rcept_nos", [])
                docs = list((ROOT.parent / "data_raw/dart_doc" / str(code)).glob("*.zip"))
                matching = [p for p in docs if any(str(rc) in p.name for rc in rcepts)]
                body_has = False
                for p in matching:
                    with zipfile.ZipFile(p) as z:
                        for n in z.namelist():
                            if n.lower().endswith(('.xml','.txt','.html','.htm')):
                                try: body_has = body_has or ("유형자산의 취득" in z.read(n).decode("utf-8", "ignore"))
                                except Exception: pass
                reason = "ACCOUNT_NOT_DISCLOSED" if matching and not body_has else "XBRL_NOT_PROVIDED"
                detail = {"missing_period_positions": missing_positions, "document_paths": [str(x) for x in matching], "document_ppe_row_found": body_has, "checked_sections": "현금흐름표 투자활동", "ppe_rows": [[{k: x.get(k) for k in ("account_id","account_nm","thstrm_amount","thstrm_add_amount","frmtrm_amount")} for x in h] for h in hits]}
        out.append({"key": {"stock_code": code, "year": year, "quarter": q, "report_type": fs, "field": field}, "row_id": r.get("row_id"), "reason_code": reason, "evidence": {"raw_paths": [str(x) for x in paths], "rcept_nos": r.get("rcept_nos", []), "listed_date": listed, "period_end": period_end, "db_value": r.get("before"), "fnguide_value": r.get("fnguide_value"), **detail}, "excluded_overlap_with_dart013": tuple(key) in unver_keys})
    from collections import Counter
    counts = Counter(x["reason_code"] for x in out)
    assert sum(counts.values()) == 70
    reg = []
    for x in out:
        if x["reason_code"] == "UNVERIFIABLE_DART_013":
            k = x["key"]
            reg.append({"stock_code": k["stock_code"], "year": k["year"], "quarter": k["quarter"], "report_type": k["report_type"], "field": k["field"], "reason_code": x["reason_code"], "approved_basis": "사용자 결정 2026-11-07 (나)", "evidence": x["evidence"]})
    result = {"read_only": True, "db_writes": 0, "source": str(INPUT.relative_to(ROOT)), "input_count": 70, "excluded_dart013_overlap": sum(x["excluded_overlap_with_dart013"] for x in out), "counts": dict(counts), "sum_assert": sum(counts.values()) == 70, "rows": out, "registration_targets": reg}
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": str(OUTPUT), "counts": dict(counts), "db_writes": 0}, ensure_ascii=False))

if __name__ == "__main__": main()
