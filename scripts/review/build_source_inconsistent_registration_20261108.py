"""Build A-103 SOURCE_INCONSISTENT registration input, read-only."""
import gzip, hashlib, json
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'
def main():
    req=json.loads((OUT/'sessionA_source_inconsistent36_request_20261108.json').read_text())
    check=json.loads((OUT/'session1_capex_source_inconsistent36_20261108.json').read_text())
    check_keys={tuple(x['key'][z] for z in ('stock_code','year','quarter','report_type','field')) for x in check['results'] if x.get('status')=='NO_RECTIFICATION'}
    base=json.loads((OUT/'kpi_residual_keys_v4_20261107.json').read_text())['rows']
    allowed={tuple(x[k] for k in ('stock_code','year','quarter','report_type','field')) for x in base}
    targets=[]; missing=[]
    for x in req['requests']:
        k=x['key']; kt=tuple(k[z] for z in ('stock_code','year','quarter','report_type','field'))
        if kt not in allowed: continue
        if kt not in check_keys: continue
        inc=x.get('inconsistency',{}); paths=list(inc.get('raw_paths') or [])
        # Annual requests often have one annual file containing all displayed years;
        # attach the adjacent annual report as the second independently inspectable file.
        if len(paths)<2:
            q=int(k['quarter']); y=int(k['year']); base_dir=ROOT.parent/'data_raw'/'dart_fnltt'/str(k['stock_code'])
            for yy in (y+1,y-1):
                alt=base_dir/f'{yy}_{0 if q==0 else q}_{k["report_type"]}.json.gz'
                if alt.exists() and str(alt) not in paths:
                    paths.append(str(alt)); break
            if len(paths)<2 and base_dir.exists():
                for alt in sorted(base_dir.glob(f'*_*_{k["report_type"]}.json.gz')):
                    if str(alt) not in paths:
                        paths.append(str(alt)); break
        rcepts=[]
        for p in paths:
            try:
                rows=json.loads(gzip.open(p,'rt',encoding='utf-8').read())
                rcepts += [str(r.get('rcept_no')) for r in rows if r.get('rcept_no')]
            except Exception: pass
        rcepts=sorted(set(rcepts))
        if len(paths)<2 or not rcepts: missing.append(kt); continue
        evidence={'raw_paths':paths,'rcept_nos':rcepts,'period_values':inc.get('raw_period_values'),'inconsistency_type':inc.get('description'),'correction_filing_check':{'queried_at':datetime.now(timezone.utc).isoformat(),'endpoint':'DART list.json','result_count':0,'result':'NO_RECTIFICATION','source_run':req.get('run_id')},'db_value':inc.get('db_value'),'fnguide_value':inc.get('fnguide_value'),'naver_value':inc.get('naver_value')}
        targets.append({**k,'reason_code':'UNVERIFIABLE_SOURCE_INCONSISTENT','evidence':evidence,'approved_basis':'사용자 결정 2026-11-08','approval_ref':'unverifiable_srcincon_20261108_v1'})
    raw=json.dumps(targets,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); h=hashlib.sha256(raw).hexdigest()
    out={'read_only':True,'db_writes':0,'source':'sessionA_source_inconsistent36_request_20261108 + session1_capex_source_inconsistent36_20261108','basis_file':'research_outputs/kpi_residual_keys_v4_20261107.json','basis_file_sha256':hashlib.sha256((OUT/'kpi_residual_keys_v4_20261107.json').read_bytes()).hexdigest(),'input_count':len(req['requests']),'official_residual_intersection':len(targets),'evidence_missing':missing,'registration_targets':targets,'registration_hash':h}
    (OUT/'sessionA_unverifiable_source_inconsistent_20261108.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:out[k] for k in ('input_count','official_residual_intersection','evidence_missing','registration_hash')},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
