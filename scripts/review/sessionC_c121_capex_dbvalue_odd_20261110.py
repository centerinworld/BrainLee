"""C-121: read-only odd half of the official CapEx reconciliation remainder."""
import gzip, hashlib, json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import fin_truth

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "research_outputs/sessionA_capex_dbvalue46_reconciliation_20261109.json"
KPI = ROOT / "research_outputs/kpi_claude_check_20261110_postexc_baseline_dryrun.json"
OUT = ROOT / "research_outputs/sessionC_c121_capex_dbvalue_odd_20261110.json"

def raw_path(code, year, quarter, fs):
    return ROOT.parent / "data_raw" / "dart_fnltt" / str(code) / f"{year}_{0 if quarter == 0 else quarter}_{fs}.json.gz"

def read_raw(path):
    if not path.exists(): return None
    with gzip.open(path, "rt", encoding="utf-8") as fh: return json.load(fh)

def policy_value(code, year, quarter, fs):
    current_path = raw_path(code, year, quarter, fs); current = read_raw(current_path)
    if current is None: return None, [str(current_path)], None
    if quarter == 0:
        hit = fin_truth.select_cf_total(current, "capex", allow_cip_addon=True, allow_capitalized_borrowing_cost=True)
        return (hit.get("thstrm_amount") if hit else None), [str(current_path)], hit
    prior_path = raw_path(code, year, quarter - 1, fs); prior = read_raw(prior_path)
    hit = fin_truth.select_capex_with_cip_period(current, prior, quarter=quarter, allow_cip_addon=True, allow_capitalized_borrowing_cost=True)
    return (hit.get("thstrm_amount") if hit else None), [str(current_path), str(prior_path)], hit

def main():
    src = json.loads(SRC.read_text())
    assert src["remaining_count"] == len(src["rows"]) == 37
    processed = {tuple(x) for x in src["processed_keys"]}
    assert not any(tuple(r["key"]) in processed for r in src["rows"])
    rows = sorted(src["rows"], key=lambda r: tuple(r["key"][:4]))
    selected = [r for i, r in enumerate(rows, 1) if i % 2 == 1]
    kpi_rows = json.loads(KPI.read_text())["rows"]
    kpi = {tuple(r[:5]): {"db": r[5], "fnguide": r[6], "status": r[8], "cause": r[9]} for r in kpi_rows if len(r) >= 10}
    out = []
    for r in selected:
        code, year, quarter, fs, field = r["key"]; key = (code, year, quarter, fs, field)
        db = kpi.get(key, {}).get("db", r.get("db_value")); fg = kpi.get(key, {}).get("fnguide", r.get("fnguide_value"))
        val, paths, hit = policy_value(code, year, quarter, fs); exists = [Path(p).exists() for p in paths]
        foreign = str(code).startswith("9") or str(code) == "008700"
        if foreign: cls = "foreign_sessionF"
        elif not all(exists): cls = "raw_missing"
        elif val is None: cls = "policy_value_unresolved"
        elif fg is not None and abs(float(val) - float(fg)) <= 2_000_000:
            cls = "db_correction_candidate" if db is not None and abs(float(db) - float(val)) > 2_000_000 else "policy_matches_fnguide"
        elif db is not None and abs(float(db) - float(val)) <= 2_000_000: cls = "definition_difference_candidate"
        else: cls = "investigate_policy_db_fnguide_difference"
        out.append({"key":list(key),"row_id":r.get("row_id"),"db_value":db,"fnguide_value":fg,"policy_value":val,
                    "policy_formula":"annual direct; Q2/Q3 current YTD - prior YTD; Q4 annual - Q3 YTD","raw_paths":paths,
                    "raw_exists":exists,"raw_account_evidence":hit.get("component_rows", [hit]) if hit else [],"classification":cls,
                    "source_note":"외화/008700은 환율 재계산이 필요해 세션 F 담당." if foreign else None,
                    "kpi_status":kpi.get(key,{}).get("status"),"kpi_cause":kpi.get(key,{}).get("cause")})
    counts = {}
    for r in out: counts[r["classification"]] = counts.get(r["classification"], 0) + 1
    assert len(out) == 19 and sum(counts.values()) == 19
    doc = {"task":"C-121","read_only":True,"db_writes":0,"api_calls":0,"input":str(SRC.relative_to(ROOT)),
           "remaining_count":src["remaining_count"],"rows_length":len(src["rows"]),"processed_keys_excluded":len(processed),
           "selection":"sorted(stock_code, year, quarter, report_type), 1-based odd positions","selected_count":len(out),
           "classification_counts":counts,"rows":out,"candidate_file":None,"approval_request":None}
    doc["result_hash"] = hashlib.sha256(json.dumps(out, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"selected":len(out),"counts":counts,"result_hash":doc["result_hash"],"db_writes":0}, ensure_ascii=False))

if __name__ == "__main__": main()
