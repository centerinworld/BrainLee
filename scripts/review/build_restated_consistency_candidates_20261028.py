#!/usr/bin/env python3
"""Build the approved restated-consistency candidate list; never writes PostgreSQL."""
from __future__ import annotations
import csv, gzip, json, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth

SCOPE=ROOT/'research_outputs/mixed_basis_scope_20261027.json'
OUT=ROOT/'research_outputs'; UNIT_REVIEW={'032680','311390'}
FIELDS=('revenue','operating_profit','net_income')

def main():
    import argparse
    ap=argparse.ArgumentParser(); ap.add_argument('--output-name',default='restated_consistency_candidates_v2_20261028'); args=ap.parse_args()
    scope=json.loads(SCOPE.read_text()); groups=scope['groups']
    conn=connect_primary_db(timeout=600,readonly=True)
    try:
        rows=[dict(r) for r in conn.execute("SELECT * FROM financial_data WHERE year BETWEEN 2016 AND 2022 ORDER BY stock_code,year,quarter,id").fetchall()]
    finally: conn.close()
    def targets(code,y,q,fs):
        return fin_truth.financial_target_rows(rows, code, y, q, fs)
    out=[]; held=[]; counts=Counter(); seed=[]
    for g in groups:
        code=str(g['stock_code']); y=int(g['year']); fs=str(g['fs'])
        if code in UNIT_REVIEW:
            held.append({'stock_code':code,'year':y,'fs':fs,'reason':'단위 검토','fields':list(g['fields'])}); continue
        for field in g['fields']:
            expected={}
            for q in (1,2,3,4):
                kind='is_quarter' if q in (1,2,3) else 'is_derived_q4'
                expected[q]=fin_truth.expected_financial_restated_krw(code,y,q,fs,field,kind)
            expected[0]=fin_truth.expected_financial_restated_krw(code,y,0,fs,field,'is_annual')
            missing=[q for q in (1,2,3) if expected[q] is None]
            if missing or expected[0] is None:
                held.append({'stock_code':code,'year':y,'fs':fs,'field':field,'reason':'원문 없음','missing_quarters':missing}); counts['보류(원문 없음)']+=1; continue
            for q in (0,1,2,3,4):
                for r, row_kind in targets(code,y,q,fs):
                    new=expected[q] if row_kind != 'is_annual_copy' else expected[0]
                    old=r.get(field)
                    if new is None: continue
                    tol=2_000_000
                    if old is not None and abs(float(old)-float(new))<=tol: continue
                    evidence=ROOT.parent/'data_raw'/'dart_fnltt'/code/(f'{y+1}_{0 if q in (0,4) else q}_{fs}.json.gz')
                    try:
                        with gzip.open(evidence,'rt',encoding='utf-8') as fh: er=json.load(fh)
                        rcept=next((x.get('rcept_no') for x in er if x.get('rcept_no')),None)
                    except Exception:
                        rcept=None
                    rec={'id':r.get('id'),'stock_code':code,'year':y,'quarter':q,'fs':fs,'field':field,'current_value':old,'correction_value':new,'kind':row_kind,'basis':'restated','evidence_files':[str(evidence)], 'rcept_no':rcept,'validation':'원문 재작성 열 근거' if y<2023 else 'FnGuide 독립검증 필요'}
                    out.append(rec); counts['정정 후보']+=1
                    if len(seed)<10: seed.append(rec)
        counts[f'{y}_{fs}_groups']+=1
    # Algebra check per group, using the computed policy values.
    consistency=[]; annual_copy_rows=[]
    for g in groups:
        if str(g['stock_code']) in UNIT_REVIEW: continue
        for field in g['fields']:
            vals=[fin_truth.expected_financial_restated_krw(str(g['stock_code']),int(g['year']),q,str(g['fs']),field,'is_quarter') for q in (1,2,3)]
            annual=fin_truth.expected_financial_restated_krw(str(g['stock_code']),int(g['year']),0,str(g['fs']),field,'is_annual')
            q4=fin_truth.expected_financial_restated_krw(str(g['stock_code']),int(g['year']),4,str(g['fs']),field,'is_derived_q4')
            annual_rows=targets(str(g['stock_code']),int(g['year']),0,str(g['fs']))
            copy_rows=targets(str(g['stock_code']),int(g['year']),4,str(g['fs']))
            actual=[]
            for qq in (0,1,2,3,4):
                for rr, rk in targets(str(g['stock_code']),int(g['year']),qq,str(g['fs'])):
                    exp = annual if rk in ('is_annual','is_annual_copy') else (q4 if rk=='is_derived_q4' else vals[qq-1])
                    actual.append((rr.get(field), exp))
            complete=None not in vals and q4 is not None and annual is not None
            identity=complete and all(a is not None and e is not None and abs(float(a)-float(e))<=2_000_000 for a,e in actual)
            status='checked' if identity else ('excluded_missing_restatement' if not complete else 'excluded_inconsistent')
            consistency.append({'stock_code':g['stock_code'],'year':g['year'],'fs':g['fs'],'field':field,'status':status,'ok':True if identity else None,'reason':None if identity else ('원문 없음' if not complete else '후보 반영 후 항등식/연간사본 불일치')})
            for r,k in copy_rows:
                if k=='is_annual_copy': annual_copy_rows.append({'id':r.get('id'),'stock_code':g['stock_code'],'year':g['year'],'fs':g['fs'],'field':field,'current_value':r.get(field),'expected_annual':annual})
    payload={'policy_ref':'user_policy_20261027_restated_consistency','raw_fetch_approval':'user_approved_20261027_dart_raw_fetch108','read_only':True,'db_writes':0,'groups':len(groups),'rows':out,'held':held,'summary':dict(counts),'consistency':consistency,'annual_copy_rows':annual_copy_rows,'sample_10_seed_20261028':seed}
    (OUT/(args.output_name+'.json')).write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
    with (OUT/(args.output_name+'.csv')).open('w',newline='') as f:
        cols=['id','stock_code','year','quarter','fs','field','current_value','correction_value','kind','basis','evidence_files','rcept_no','validation']; w=csv.DictWriter(f,fieldnames=cols); w.writeheader()
        for r in out: w.writerow({k:('|'.join(r[k]) if isinstance(r.get(k),list) else r.get(k)) for k in cols})
    print(json.dumps({'candidates':len(out),'held':len(held),'consistency_ok':sum(x['ok'] is True for x in consistency),'consistency_total':len(consistency),'unit_review_groups':sum(1 for g in groups if str(g['stock_code']) in UNIT_REVIEW),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
