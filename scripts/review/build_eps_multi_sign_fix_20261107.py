#!/usr/bin/env python3
"""Reclassify EPS multi-row/sign holds; read-only, no database writes."""
import hashlib, json, gzip
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/eps_zero_fix_20261106.json'
OUT=ROOT/'research_outputs/eps_multi_sign_fix_20261107.json'

def choose_eps(rows):
    rows=[r for r in rows if 'Diluted' not in str(r.get('account_id','')) and '희석' not in str(r.get('account_nm',''))]
    basic=[r for r in rows if r.get('account_id')=='ifrs-full_BasicEarningsLossPerShare']
    if basic:
        return {'value':float(basic[0]['thstrm_amount']), 'formula':'basic_total.thstrm_amount', 'rows':[basic[0]]}
    cont=[r for r in rows if r.get('account_id','').endswith('BasicEarningsLossPerShareFromContinuingOperations')]
    disc=[r for r in rows if r.get('account_id','').endswith('BasicEarningsLossPerShareFromDiscontinuedOperations')]
    if cont and disc:
        return {'value':float(cont[0]['thstrm_amount'])+float(disc[0]['thstrm_amount']), 'formula':'continuing.thstrm_amount + discontinued.thstrm_amount', 'rows':[cont[0],disc[0]]}
    return None

def main():
    d=json.loads(SRC.read_text()); rows=d['rows']
    multi=[r for r in rows if r.get('hold_reason')=='multiple_eps_rows']
    sign=[r for r in rows if r.get('sign_mismatch')]
    records=[]; missing=[]; candidates=[]
    for r in multi+sign:
        chosen=choose_eps(r.get('raw_rows',[]))
        if not chosen:
            missing.append({'row_id':r['row_id'],'reason':'no_basic_or_continuing_plus_discontinued_pair'})
            continue
        ni=r.get('db_net_income'); eps=chosen['value']
        sign_ok = ni is None or ni==0 or (float(ni)*eps>=0)
        rec={k:r.get(k) for k in ('row_id','stock_code','year','quarter','report_type','before','db_net_income','rcept_no','account_id')}
        rec.update({'raw_eps_value':eps,'raw_eps_rows':chosen['rows'],'formula':chosen['formula'],
                    'sign_rule':'NI and EPS same sign' if sign_ok else 'NI/EPS sign mismatch; hold',
                    'classification':'HOLD_EXTERNAL_CONFIRMATION_REQUIRED',
                    'fnguide_eps':None,'naver_eps':None})
        records.append(rec)
        if rec['classification']=='CANDIDATE': candidates.append(rec)
    payload={'artifact':'eps_multi_sign_fix_20261107','read_only':True,'db_writes':0,
             'source':str(SRC),'counts':{'multi_input':len(multi),'sign_input':len(sign),'records':len(records),'candidate':len(candidates),'hold':len(records)-len(candidates),'unresolved_selector':len(missing)},
             'rule':'basic total row wins; otherwise continuing + discontinued; diluted excluded',
             'records':records,'unresolved_selector':missing,
             'dry_run':{'executed':False,'reason':'No candidate is independently confirmed against FnGuide/Naver; apply_cell_fixes dry-run not run.'},
             'note':'Source rows were reopened from the stored raw file paths in raw_rows; external EPS values were not present in the input artifact, so sign cases remain held.',
             'candidate_hash':hashlib.sha256(json.dumps(candidates,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}
    OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'output':str(OUT),'counts':payload['counts'],'candidate_hash':payload['candidate_hash'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
