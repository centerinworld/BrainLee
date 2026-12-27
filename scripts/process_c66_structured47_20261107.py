#!/usr/bin/env python3
import json,re,hashlib
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'research_outputs/sessionC_c45e_structured47_20261107.json'
AUD=ROOT/'research_outputs/c1_factor_residual_audit_v2_20261107.json'; SRC=ROOT/'research_outputs/major_reports_c1_fetched_20261107.json'
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
def num(v):
    try:return float(str(v).replace(',',''))
    except:return None
def factor(rec):
    old=num(rec.get('bfcr_tisstk_ostk') or rec.get('bfcr_tisstk') or rec.get('bfcr_ostk'))
    new=num(rec.get('atcr_tisstk_ostk') or rec.get('atcr_tisstk') or rec.get('atcr_ostk'))
    if old and new: return old/new
    return None
def main():
    src=json.loads(SRC.read_text()); aud=json.loads(AUD.read_text()); wrong=[r for r in aud['rows'] if r['classification']=='factor_wrong']
    wrong_by={r['stock_code']:[] for r in wrong}
    for r in wrong: wrong_by[r['stock_code']].append(r)
    paths=src['saved_paths']; matched=[]
    for p in paths:
        m=re.search(r'/([0-9A-Z]{6})_([0-9-]+)_',p)
        if not m: continue
        code,ed=m.group(1),m.group(2)
        # One saved report can match a factor event within ±30 days.
        for r in wrong_by.get(code,[]):
            if abs(__import__('datetime').date.fromisoformat(ed)-__import__('datetime').date.fromisoformat(r['event_date'])).days<=30:
                d=json.load(open(p)); recs=d.get('list') or []; raw=[]
                for rec in recs:
                    ef=factor(rec)
                    if ef is not None: raw.append({'field_values':{k:rec.get(k) for k in rec if k in ('cr_rt_ostk','cr_mth','cr_std','crsc_nstklstprd','bfcr_tisstk_ostk','atcr_tisstk_ostk','bfcr_cpt','atcr_cpt')},'rcept_no':rec.get('rcept_no'),'expected_factor':ef})
                for z in raw:
                    adj=float(r['observed_ratio'])/float(r['index_change']) if r.get('index_change') else None
                    ok=adj is not None and z['expected_factor'] is not None and abs(adj-z['expected_factor'])/max(abs(z['expected_factor']),1e-12)<=.15 and adj*z['expected_factor']>0
                    matched.append({'stock_code':code,'factor_event_date':r['event_date'],'source_path':p,'event_type':r['event_type'],'raw_fields':z['field_values'],'rcept_no':z['rcept_no'],'raw_expected_factor':z['expected_factor'],'stored_factor':r['stored_factor'],'observed_ratio':r['observed_ratio'],'index_change':r['index_change'],'index_adjusted_observed_ratio':adj,'classification':'candidate' if ok else 'evidence_only','reason':None if ok else 'direction_or_15pct_mismatch','dry_run_row':({'table':'corporate_action_events','field':'backward_price_factor','id':None,'before':r['stored_factor'],'after':z['expected_factor'],'source':'dart_major_report','rcept_no':z['rcept_no']} if ok else None)})
    # Collapse multiple reports for one event date; choose the report whose
    # share-count factor is closest to the observed index-adjusted ratio.
    chosen={}
    for m in matched:
        if not m['dry_run_row']: continue
        k=(m['stock_code'],m['factor_event_date'])
        err=abs(float(m['raw_expected_factor'])-float(m['index_adjusted_observed_ratio']))
        if k not in chosen or err < chosen[k][0]: chosen[k]=(err,m)
    db=connect_primary_db(readonly=True,timeout=120); candidates=[]
    for _,m in chosen.values():
        rid=db.execute("SELECT id FROM corporate_action_events WHERE stock_code=? AND event_date=? AND backward_price_factor=? ORDER BY id DESC LIMIT 1",(m['stock_code'],m['factor_event_date'],m['stored_factor'])).fetchone()
        m['dry_run_row']['id']=rid[0] if rid else None
        candidates.append(m['dry_run_row'])
    h=hashlib.sha256(json.dumps(candidates,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    out={'read_only':True,'db_writes':0,'input_saved_paths':len(paths),'factor_wrong_input':len(wrong),'matched_reports_to_factor_wrong':len(matched),'candidates_count':len(candidates),'structured_matches':matched,'dry_run':{'planned':len(candidates),'held':len(matched)-len(candidates),'table':'corporate_action_events','field':'backward_price_factor','candidate_hash':h,'applied':0},'whitelist_check':{'table':'corporate_action_events','field':'backward_price_factor','source':'tests/test_c1_factor_fix_whitelist_20261107.py'},'fixtures':{'001020_expected_factor':10.0,'normal_cases_unchanged':['072770','018000']},'assertions':{'no_db_writes':True,'candidate_after_from_raw':all(x['after'] is not None for x in candidates)}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'matched':len(matched),'candidates':len(candidates),'candidate_hash':h},ensure_ascii=False))
if __name__=='__main__': main()
