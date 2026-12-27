"""C-122: read-only local-DART analysis of extreme CapEx ratios."""
import gzip, hashlib, json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import fin_truth

ROOT = Path(__file__).resolve().parents[2]
KPI = ROOT / "research_outputs/kpi_claude_check_20261110_postexc_baseline_dryrun.json"
OUT = ROOT / "research_outputs/sessionC_c122_ratio_lt002_20261110.json"
PROCESSED_FILES = [
    "sessionA_srcincon3_20261109.json", "sessionA_dart013_pre_listing23_20261109.json",
    "sessionF_srcincon_null5_v2_20261109.json", "sessionA_fx_basis_residual_v3_20261109.json",
    "sessionA_fx_corrections_residual_v2_20261109.json", "sessionA_capex_rule_resolved3_v1_20261109.json",
    "sessionB_capex_q_fill_stage1_v4_20261109.json", "da_null_fill_cf_v2_20261109.json", "da_null_fill_fd_v2_20261109.json",
]

def raw_path(code, year, quarter, fs):
    return ROOT.parent / "data_raw/dart_fnltt" / str(code) / f"{year}_{quarter}_{fs}.json.gz"

def read(path):
    if not path.exists(): return None
    with gzip.open(path, "rt", encoding="utf-8") as fh: return json.load(fh)

def calc(code, year, quarter, fs):
    current_path = raw_path(code, year, 0 if quarter == 0 else quarter, fs); current = read(current_path)
    paths = [str(current_path)]
    if current is None: return None, paths, None
    if quarter == 0:
        hit = fin_truth.select_cf_total(current, "capex", allow_cip_addon=True, allow_capitalized_borrowing_cost=True)
    else:
        prior_path = raw_path(code, year, quarter - 1, fs); paths.append(str(prior_path))
        hit = fin_truth.select_capex_with_cip_period(current, read(prior_path), quarter=quarter, allow_cip_addon=True, allow_capitalized_borrowing_cost=True)
    return (hit.get("thstrm_amount") if hit else None), paths, hit

def processed_keys():
    out = set()
    for name in PROCESSED_FILES:
        p = ROOT / "research_outputs" / name
        if not p.exists(): continue
        d = json.loads(p.read_text())
        for container in (d.get("rows", []), d.get("candidates", []), d.get("registration_targets", [])):
            for r in container:
                key = r.get("key")
                if isinstance(key, list) and len(key) >= 5: out.add(tuple(key[:5]))
                elif all(k in r for k in ("stock_code", "year", "quarter", "report_type", "field")):
                    out.add(tuple(r[k] for k in ("stock_code", "year", "quarter", "report_type", "field")))
    return out

def main():
    d = json.loads(KPI.read_text()); selected=[]
    for r in d["rows"]:
        if len(r) < 10 or r[-1] != "capex" or r[5] is None or r[6] is None: continue
        if float(r[6]) < 100_000_000 or float(r[5]) / float(r[6]) >= .02: continue
        selected.append(r)
    selected.sort(key=lambda r: tuple(r[:4]))
    done = processed_keys(); rows=[]
    for r in selected:
        code,year,q,fs,field=r[:5]; key=tuple(r[:5]); policy,paths,hit=calc(code,year,q,fs); exists=[Path(p).exists() for p in paths]
        foreign=str(code).startswith("9") or str(code)=="008700"
        if key in done: cls="already_processed"
        elif foreign: cls="foreign_sessionF"
        elif not all(exists): cls="raw_missing"
        elif policy is None: cls="policy_value_unresolved"
        elif abs(float(policy)-float(r[6])) <= 2_000_000 and abs(float(r[5])-float(policy)) > 2_000_000: cls="db_policy_correction_candidate"
        elif abs(float(r[5])-float(policy)) <= 2_000_000 and abs(float(r[6])-float(policy)) > 2_000_000: cls="db_policy_matches_fnguide_only_diff"
        elif abs(float(policy)-float(r[6])) <= 2_000_000: cls="db_policy_correction_candidate"
        else: cls="investigate_policy_difference"
        rows.append({"key":list(key),"db_value":r[5],"fnguide_value":r[6],"db_fnguide_ratio":float(r[5])/float(r[6]),"policy_value":policy,"raw_paths":paths,"raw_exists":exists,"raw_account_evidence":hit.get("component_rows",[hit]) if hit else [],"classification":cls,"source_note":"외화/008700은 세션 F 담당." if foreign else None,"kpi_status":r[8],"kpi_cause":r[9]})
    counts={}
    for r in rows: counts[r["classification"]]=counts.get(r["classification"],0)+1
    doc={"task":"C-122","read_only":True,"db_writes":0,"api_calls":0,"input":str(KPI.relative_to(ROOT)),"requested_count":91,"recomputed_input_count":len(selected),"input_count_note":"현재 KPI 파일의 명시 조건으로 재현한 수치가 91이 아니라 78이다; NULL DB는 비율 계산에서 제외했다.","processed_key_count":len(done),"classification_counts":counts,"rows":rows,"candidate_file":None,"approval_request":None}
    doc["result_hash"]=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"requested":91,"recomputed":len(rows),"counts":counts,"result_hash":doc["result_hash"],"db_writes":0},ensure_ascii=False))
if __name__=='__main__': main()
