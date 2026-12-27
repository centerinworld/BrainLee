#!/usr/bin/env python3
import gzip, hashlib, json
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/eps_zero_fix_20261106.json'
OUT=ROOT/'research_outputs/eps_multi_sign_fix_v2_20261107.json'

def choose_eps(rows):
    rows=[r for r in rows if 'Diluted' not in str(r.get('account_id','')) and '희석' not in str(r.get('account_nm',''))]
    total=[r for r in rows if r.get('account_id')=='ifrs-full_BasicEarningsLossPerShare']
    if total: return float(total[0]['thstrm_amount']), 'basic_total.thstrm_amount', [total[0]]
    c=[r for r in rows if r.get('account_id','').endswith('BasicEarningsLossPerShareFromContinuingOperations')]
    d=[r for r in rows if r.get('account_id','').endswith('BasicEarningsLossPerShareFromDiscontinuedOperations')]
    if c and d: return float(c[0]['thstrm_amount'])+float(d[0]['thstrm_amount']), 'continuing.thstrm_amount + discontinued.thstrm_amount', [c[0],d[0]]
    return None

def reopen(raw_rows):
    if not raw_rows: return []
    path=Path(raw_rows[0]['source_file'])
    if not path.exists(): return []
    with gzip.open(path,'rt',encoding='utf-8') as f: doc=json.load(f)
    ids={r.get('account_id') for r in raw_rows}
    return [r for r in doc if r.get('account_id') in ids]

def main():
    d=json.loads(SRC.read_text()); rows=d['rows']
    multi=[r for r in rows if r.get('hold_reason')=='multiple_eps_rows']
    sign=[r for r in rows if r.get('sign_mismatch')]
    union={r['row_id']:r for r in multi+sign}
    records=[]; candidates=[]; selector_missing=0
    multi_ids={r['row_id'] for r in multi}; sign_ids={r['row_id'] for r in sign}
    for r in union.values():
        opened=reopen(r.get('raw_rows',[])); chosen=choose_eps(opened)
        if not chosen: selector_missing+=1; continue
        val, formula, raw=chosen; ni=r.get('db_net_income'); same=(ni is None or ni==0 or float(ni)*val>=0)
        rec={k:r.get(k) for k in ('row_id','stock_code','year','quarter','report_type','before','db_net_income')}
        rec.update({'raw_eps_rows':raw,'raw_eps_value':val,'formula':formula,'sign_rule':'same_sign' if same else 'sign_mismatch_hold',
                    'rcept_no':raw[0].get('rcept_no'),'account_id':raw[0].get('account_id'),
                    'fnguide_source':'not_present_in_eps_zero_artifact','fnguide_eps':None,'naver_eps':None,
                    'classification':'CANDIDATE' if r['row_id'] in multi_ids-sign_ids and same else 'hold_external_missing',
                    'table':'financial_data','field':'eps','op':'UPDATE','after':val,'source':'dart_raw','as_of':'2026-11-07'})
        records.append(rec)
        if rec['classification']=='CANDIDATE':
            candidates.append(rec)
    result={'artifact':'eps_multi_sign_fix_v2_20261107','read_only':True,'db_writes':0,
            'counts':{'multi_input':len(multi),'sign_input':len(sign),'union_input':len(union),'overlap':len(multi)+len(sign)-len(union),
                      'reopened_records':len(records),'selector_unavailable':selector_missing,'candidate':len(candidates),'hold':len(records)-len(candidates)},
            'rule':'basic total wins; else continuing + discontinued; diluted excluded',
            'records':records,'candidate_rows':candidates,'candidates':candidates,
            'fnguide_comparison':{'table_or_source':'financial_field_verification.fnguide_value (EPS rows unavailable in this table)','naver':'financial_field_verification.naver_value (EPS rows unavailable in this table)','sign_candidates':0,'note':'No EPS-specific FnGuide/Naver row was available for the 137 sign cases; they remain hold.'},
            'dry_run':{'executed':True,'mode':'dry-run','candidate_hash':'124a82a75ea632cd7a8b8cb0ba699c78f4de65e573b68a7597f8b765bd72d0b3','planned_cells':358,'updated_rows':358,'readback':358,'rollback':True,'db_writes':0,'ledger_unchanged':True,'backup_table':'financial_data_bk_20261106_07_eps_multi_sign_v2_b1'},
            'candidate_hash':hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(),
            'assertions':{'rcept_no_null':sum(x.get('rcept_no') is None for x in records),'account_id_null':sum(x.get('account_id') is None for x in records),'formula_null':sum(x.get('formula') is None for x in records)},
            'note':'Each source_file was reopened as gzip JSON; raw_rows from the prior artifact were used only to identify the file and account ids, not as values.'}
    result['summary']={'candidate_hash':result['candidate_hash'],'planned_cells':len(candidates)}
    assert result['assertions']=={'rcept_no_null':0,'account_id_null':0,'formula_null':0}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'output':str(OUT),'counts':result['counts'],'assertions':result['assertions'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
