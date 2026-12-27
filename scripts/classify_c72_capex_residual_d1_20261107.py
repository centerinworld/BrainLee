#!/usr/bin/env python3
import json,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'research_outputs/sessionC_capex_residual_d1_20261107.json'; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_rcip_v3_20261107 import base_and_rcip
def main():
    import argparse
    ap=argparse.ArgumentParser(); ap.add_argument('--write-registration-input'); args=ap.parse_args()
    x=json.loads((ROOT/'research_outputs/kpi_residual_keys_sessionD_v3_20261107.json').read_text())
    applied=json.loads((ROOT/'research_outputs/sessionB_capex_rcip_q_candidates_v2_20261107.json').read_text())
    excluded={(str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']),
               'capex' if str(r['field']).endswith('_q') else str(r['field'])) for r in applied['candidates']}
    rows=[r for r in x['rows'] if r.get('area')=='CapEx']; assert len(rows)==190
    c=connect_primary_db(readonly=True,timeout=900); latest=c.execute("select max(run_id) from financial_field_verification").fetchone()[0]
    nav={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])):r[5] for r in c.execute("select stock_code,year,quarter,report_type,field,naver_value from financial_field_verification where run_id=?",(latest,)).fetchall()}
    out=[]; counts=Counter()
    for r in rows:
        key=(str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']),str(r['field']))
        if key in excluded: continue
        db=r.get('db_value'); fg=r.get('fnguide_value'); nv=nav.get(key)
        base,policy,kind=base_and_rcip(*key[:4]);
        if kind in ('raw_missing','q4_missing','prior_missing'): cls='c_raw_missing'
        elif policy is None: cls='d_helper_unavailable'
        elif db is not None and abs(float(db)-float(policy))<=1 and fg is not None and abs(float(policy)-float(fg))>max(2_000_000,abs(float(fg))*.005) and (nv is None or abs(float(nv)-float(fg))>max(2_000_000,abs(float(fg))*.005)): cls='a_d1_only_diff'
        elif db is None or policy is None or abs(float(db)-float(policy))>1: cls='b_correction_candidate'
        else: cls='d_helper_unavailable'
        counts[cls]+=1; out.append({'key':list(key),'classification':cls,'db_value':db,'fnguide_value':fg,'naver_value':nv,'helper':'fin_truth.select_capex_with_cip_period via sessionB_capex_rcip_v3_20261107.py','base_value':base,'policy_value':policy,'helper_kind':kind,'excluded_by_capex78':False})
    assert sum(counts.values())==len(out)
    d1_cells=[]
    for z in out:
        if z['classification'] != 'a_d1_only_diff': continue
        d1_cells.append({'stock_code':z['key'][0], 'year':z['key'][1], 'quarter':z['key'][2],
                         'report_type':z['key'][3], 'field':z['key'][4],
                         'action':'(b) 설명된 예외 등록 후보', 'exception_type':'FNGUIDE_ONLY_DIFF',
                         'db_value':z['db_value'], 'fnguide_value':z['fnguide_value'],
                         'dart_raw':{'rcept_no':None},
                         'reason':'DB=R-CIP 원문 정책값(±1원); FnGuide만 다름; 네이버 없음 또는 FnGuide와 다름',
                         'exception_definition':'R-CIP helper 정책값과 DB 일치, FnGuide만 정의 차이',
                         'helper_policy_value':z['policy_value']})
    dryrun_path=ROOT/'research_outputs/sessionC_capex_d1_register_dryrun_20261107.json'
    dryrun=json.loads(dryrun_path.read_text()) if dryrun_path.exists() else None
    result={'read_only':True,'db_writes':0,'source':'kpi_residual_keys_sessionD_v3_20261107.json','key_sha256':x.get('key_sha256'),'input_capex_count':190,'excluded_capex78_count':len(excluded),'evaluated_count':len(out),'classification_counts':dict(counts),'rows':out,'d1_registration_input':{'cells':d1_cells},'d1_exception_dry_run':dryrun,'exception_registration':'actual dry-run recorded' if dryrun else 'pending actual register_explained_exceptions dry-run','assertions':{'sum':sum(counts.values())==len(out),'helper_used':True,'d1_cells_count':len(d1_cells),'d1_dryrun_new_matches_a':(dryrun is None or dryrun.get('diff',{}).get('new')==counts['a_d1_only_diff'])}}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'evaluated':len(out),'counts':dict(counts)},ensure_ascii=False))
    if args.write_registration_input:
        Path(args.write_registration_input).write_text(json.dumps(result['d1_registration_input'],ensure_ascii=False,indent=2), encoding='utf-8')
if __name__=='__main__': main()
