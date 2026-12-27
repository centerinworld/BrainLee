"""B-23 CapEx: read-only, full raw recalculation with mandatory exclusions."""
from __future__ import annotations
import gzip, hashlib, json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.review import sessionB_capex_v21_20261106 as v21

INP = ROOT / "research_outputs/sessionB_capex_v22_20261106.json"
OUT = ROOT / "research_outputs/sessionB_capex_v23_20261106.json"

def candidate_exclusion(before, after, unit_currency, rcept_nos):
    if unit_currency != "KRW": return "currency_unverified"
    if before not in (None, 0) and after is not None and before * after < 0: return "sign_flip"
    if after is not None and after < 0: return "negative_q_from_diff"
    if after == 0: return "zero_after"
    if before not in (None, 0) and after is not None:
        ratio = abs(after / before)
        if ratio > 100 or ratio < 0.01: return "magnitude_unexplained"
    if not rcept_nos or any(v in (None, "") for v in rcept_nos): return "rcept_missing"
    return None

def _currency(paths):
    for p in paths:
        try:
            rows = json.loads(gzip.decompress(Path(p).read_bytes()))
            values = [r.get("currency") for r in rows if r.get("currency")]
            if values: return values[0]
        except Exception: continue
    return None

def _formula(q):
    if q == 0: return "thstrm_amount; 2023-2024: next-year frmtrm_amount; 2025+: thstrm_amount"
    if q == 4: return "annual_basis_value - Q3 YTD thstrm_amount (D-6)"
    return "current-quarter YTD thstrm_amount - prior-quarter YTD thstrm_amount"

def main():
    src = json.loads(INP.read_text(encoding="utf-8")); recalculated=[]; candidates=[]; rejected=Counter()
    for old in src.get("candidates", []):
        x=dict(old); code,year,quarter,fs=str(x["stock_code"]),int(x["year"]),int(x["quarter"]),str(x["report_type"])
        d=v21.dart(code,year,quarter,fs); after=d.get("value"); sources=d.get("sources",[])
        rcepts=[s.get("rcept_no") for s in sources]; account_ids=[s.get("account_id") for s in sources]; report_codes=[s.get("report_code") for s in sources]
        paths=list(dict.fromkeys(x.get("raw_paths",[])+[s.get("path") for s in sources if s.get("path")]))
        unit=_currency(paths); ps,pe=v21.fiscal_period(code,year,quarter); reason=candidate_exclusion(x.get("before"),after,unit,rcepts)
        if reason is None and x.get("row_id") is None: reason="row_id_missing"
        if reason is None and (not account_ids or any(v in (None,"","UNKNOWN") for v in account_ids)): reason="account_id_missing"
        rec=dict(x); rec.update({"row_id":x.get("row_id"),"field":"capex_q" if quarter else "capex","op":"null_fill" if x.get("before") is None else "value_fill","before":x.get("before"),"after":after,"rcept_nos":rcepts,"account_ids":account_ids,"report_codes":report_codes,"formula":_formula(quarter),"unit":unit,"company_reporting_currency":unit,"period_start":ps,"period_end":pe,"q_start":ps if quarter else None,"q_end":pe if quarter else None,"source":"dart_capex_ppe","as_of":datetime.now(timezone.utc).isoformat(),"raw_paths_reopened":paths,"dart_value_recalculated":after,"raw_recalculation":{"sources":sources,"ytd":d.get("ytd"),"q3m":d.get("q3m")},"exclusion_reason":reason})
        recalculated.append(rec)
        if reason: rejected[reason]+=1
        else: candidates.append(rec)
    assert all(x.get("row_id") is not None for x in candidates)
    assert all(x.get("rcept_nos") and all(v not in (None,"") for v in x["rcept_nos"]) for x in candidates)
    assert all(x.get("account_ids") and all(v not in (None,"","UNKNOWN") for v in x["account_ids"]) for x in candidates)
    h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    out={"run_id":"B23-capex-20261106","generated_at":datetime.now(timezone.utc).isoformat(),"read_only":True,"db_writes":0,"source_run_id":src.get("run_id"),"source_candidate_count":len(src.get("candidates",[])),"recalculation_rows":recalculated,"rejected_counts":dict(rejected),"candidates":candidates,"candidate_hash":h,"candidate_counts":{"null_fill":sum(x["op"]=="null_fill" for x in candidates),"value_fill":sum(x["op"]=="value_fill" for x in candidates),"total":len(candidates)},"080580_explanation":{"policy":"2023 annual uses 2024 OFS frmtrm","recalculated_from_raw":True,"account_selection":"aggregate first; PP&E components only when aggregate absent","component_sum":9760730129,"reason":"earlier 477612030 used the pre-policy annual/account path"},"exceptions_untouched":True}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"); print(json.dumps({"source_candidates":len(src.get("candidates",[])),"kept":len(candidates),"rejected":dict(rejected),"candidate_hash":h},ensure_ascii=False))
if __name__ == "__main__": main()
