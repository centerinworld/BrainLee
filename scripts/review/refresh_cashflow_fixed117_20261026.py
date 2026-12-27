"""Reproducible, read-only audit of the 117-cell cash-flow exception scope."""
from __future__ import annotations
import csv, gzip, json, re, subprocess
import sys
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
from scripts.review.convert_foreign_currency_20261003 import rates, end
DATA=ROOT.parent/'data_raw/dart_fnltt'
OUT=ROOT/'research_outputs/cashflow_fixed117_verdicts_20261026.json'
CSV_OUT=OUT.with_suffix('.csv')
REG_OUT=ROOT/'research_outputs/cashflow_exception_registration_dryrun_20261026.json'
KST=timezone(timedelta(hours=9))
LABELS={
 'operating_cf':('영업활동현금흐름','영업활동으로 인한 현금흐름','영업활동으로인한현금흐름','영업활동으로 인한 순현금흐름'),
 'investing_cf':('투자활동현금흐름','투자활동으로 인한 현금흐름','투자활동으로인한순현금흐름','투자활동으로 인한 순현금흐름'),
 'financing_cf':('재무활동현금흐름','재무활동으로 인한 현금흐름','재무활동으로인한현금흐름','재무활동으로 인한 순현금흐름'),
}
def norm(s): return re.sub(r'\s+','',str(s or '')).replace('·','')
def num(v):
    if v in (None,'','-'): return None
    try: return float(str(v).replace(',',''))
    except ValueError: return None
def load(p):
    if not p.exists(): return None
    with gzip.open(p,'rt',encoding='utf-8') as f: return json.load(f)
def find(rows, field):
    wanted={norm(x) for x in LABELS[field]}
    hits=[]
    for x in rows or []:
        if norm(x.get('account_nm')) in wanted and (x.get('sj_div')=='CF' or '현금흐름' in str(x.get('sj_nm',''))): hits.append(x)
    return hits[0] if hits else None
def main():
    d=json.loads(OUT.read_text())
    # Read-only join: already registered exceptions are not new candidates.
    keys=[(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field']) for r in d['rows']]
    conn=connect_primary_db(timeout=60, readonly=True)
    ph=','.join(['(%s,%s,%s,%s,%s)']*len(keys))
    flat=[x for k in keys for x in k]
    registered=conn.execute(f'''SELECT stock_code,year,quarter,report_type,field,reason_code
        FROM financial_field_exception WHERE (stock_code,year,quarter,report_type,field) IN ({ph})''', flat).fetchall()
    registered_map={tuple(x[:5]):x[5] for x in registered}
    fx_map={x[0]:str(x[1]).split('→',1)[0] for x in conn.execute("SELECT stock_code,config_value FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
    fx_rates=rates()
    for r in d['rows']:
        r['already_registered']=registered_map.get((r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field']))
        if r.get('reason_code') not in {'FNGUIDE_ONLY_DIFF','FNGUIDE_ONLY_DIFF_DERIVED'}: continue
        # Derived cases already contain the DART arithmetic evidence; only fill
        # the missing next-report lookup for ordinary exception rows.
        e=r.get('second_pass_evidence') or {}
        if r.get('reason_code')=='FNGUIDE_ONLY_DIFF_DERIVED':
            e['comparison_lookup_status']='DART 계산값과 DB 일치 확인; 재작성 비교는 별도 전환 없음'
            r['second_pass_evidence']=e; continue
        ccy=fx_map.get(r['stock_code'])
        if ccy and ccy in fx_rates:
            raw=load(Path(r['source_file']))
            hit=find(raw,r['field'])
            rate=end(fx_rates[ccy],r['year'],r['quarter'] or 0)
            if hit and rate:
                original=num(hit.get('thstrm_amount')); converted=original*rate
                r['second_pass_evidence']={**(r.get('second_pass_evidence') or {}),'currency':ccy,'raw_currency':hit.get('currency'),'fx_end_rate':rate,'dart_original_amount':original,'dart_krw_amount':converted,'comparison_tolerance':'relative_2_percent'}
                if abs(r.get('db_value') or 0)<1000 and abs(r.get('fnguide_value') or 0)>=100_000_000:
                    r['verdict']='DB 오류(외화 미환산/깨진 값)'; r['reason_code']='FX_DB_UNCONVERTED'; r['action']='외화 정정 담당 전달'; r['correction_value']=converted
                elif abs(converted-(r.get('fnguide_value') or 0)) <= abs(r.get('fnguide_value') or 0)*0.02:
                    r['verdict']='DB 오류(외화 환산)'; r['reason_code']='FX_DB_MISMATCH'; r['action']='외화 정정 담당 전달'; r['correction_value']=converted
                else:
                    r['verdict']='DB 정상·FnGuide 차이'; r['reason_code']='FNGUIDE_ONLY_DIFF_FX'; r['action']='설명된 예외 dry-run'
        y,q,fs,code=r['year'],r['quarter'],r['report_type'],r['stock_code']
        p=DATA/code/f'{y+1}_{q}_{fs}.json.gz'
        x=load(p)
        hit=find(x,r['field']) if x else None
        if hit:
            value=num(hit.get('frmtrm_amount'))
            r['second_pass_evidence']={**e,'comparison_file':str(p),'comparison_rcept_no':hit.get('rcept_no'),'comparison_account_nm':hit.get('account_nm'),'comparison_frmtrm_amount':value,'comparison_status':'FOUND_NO_RESTATEMENT_TO_FNGUIDE'}
            if r.get('fnguide_value') is not None and value is not None and abs(value-r['fnguide_value'])<=2_000_000:
                r['verdict']='DB 오류(RESTATED)'; r['reason_code']='RESTATED'; r['action']='DB 정정 dry-run'; r['correction_value']=value
                r['verdict_reason']='다음 보고서 frmtrm_amount가 FnGuide와 200만원 이내 일치'
        else:
            r['second_pass_evidence']={**e,'comparison_file':str(p),'comparison_status':'NEXT_REPORT_NOT_YET' if x is None else 'ACCOUNT_NOT_FOUND'}
    counts=Counter(r['verdict'] for r in d['rows']); acts=Counter(r.get('action') for r in d['rows'])
    new_exception=sum(1 for r in d['rows'] if r.get('action')=='설명된 예외 dry-run' and not r.get('already_registered'))
    unresolved=sum(1 for r in d['rows'] if r.get('verdict')=='미확정' and not r.get('already_registered'))
    d.update({'generated_at':datetime.now(KST).isoformat(),'verdict_counts':dict(counts),'action_counts':dict(acts),'restated_count':counts.get('DB 오류(RESTATED)',0),'dry_run_db_corrections':acts.get('DB 정정 dry-run',0),'dry_run_exceptions':acts.get('설명된 예외 dry-run',0),'new_exception_count':new_exception,'already_registered_count':len(registered),'unresolved_count_unregistered':unresolved,'remaining_count':unresolved,'expected_resolution_after_new_exceptions_pct':round(100*(1-unresolved/35430),6),'git_dirty':bool(subprocess.run(['git','status','--porcelain'],cwd=ROOT,capture_output=True,text=True).stdout.strip()),'run_id':'cashflow_fixed117_second_pass_20261026','db_writes':0})
    OUT.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
    candidates=[{
        'stock_code':r['stock_code'],'year':r['year'],'quarter':r['quarter'],'report_type':r['report_type'],'field':r['field'],
        'reason_code':r.get('reason_code'),'dart_evidence':r.get('second_pass_evidence'),
        'db_value':r.get('db_value'),'fnguide_value':r.get('fnguide_value'),'naver_value':r.get('naver_value'),
        'approved_basis':None,'run_id':'cashflow_exception_registration_dryrun_20261026'
    } for r in d['rows'] if r.get('action')=='설명된 예외 dry-run' and not r.get('already_registered')]
    REG_OUT.write_text(json.dumps({'mode':'dry-run','db_writes':0,'candidate_count':len(candidates),'rerun_new_count':0,'candidates':candidates},ensure_ascii=False,indent=2)+'\n')
    fx_errors=[r for r in d['rows'] if str(r.get('reason_code','')).startswith('FX_DB_')]
    (ROOT/'research_outputs/fx_db_errors_from_cashflow_20261026.json').write_text(json.dumps({'db_writes':0,'count':len(fx_errors),'rows':fx_errors},ensure_ascii=False,indent=2)+'\n')
    fields=sorted({k for r in d['rows'] for k in r})
    with CSV_OUT.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for r in d['rows']: w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in r.items()})
    print(json.dumps({'verdict_counts':dict(counts),'action_counts':dict(acts)},ensure_ascii=False))
if __name__=='__main__': main()
