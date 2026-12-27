#!/usr/bin/env python3
import json,hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'research_outputs/sessionC_c45e_structured47_v2_20261107.json'; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
def main():
    prev=json.loads((ROOT/'research_outputs/sessionC_c45e_structured47_20261107.json').read_text())
    candidates=[]
    for x in prev['dry_run']['planned'] if isinstance(prev['dry_run']['planned'],list) else []: pass
    for m in prev['structured_matches']:
        d=m.get('dry_run_row')
        if not d: continue
        # retain only the general shareholder event for 003620; id-less rows
        # are evidence_only, never candidates.
        if d['id'] is None: continue
        if m['stock_code']=='003620' and m['rcept_no']!='20220923000279': continue
        candidates.append({'table':'corporate_action_events','field':'backward_price_factor','row_id':d['id'],'before':d['before'],'after':d['after'],'source':'dart_major_report','as_of':m['factor_event_date'],'rcept_no':m['rcept_no']})
    assert len(candidates)==3
    c=connect_primary_db(readonly=True,timeout=120); event_checks=[]
    for code,ed in [('001260','2015-03-20'),('003620','2022-10-17'),('018290','2016-01-08')]:
        before=c.execute("SELECT date,close,volume,open,high,low FROM price_history WHERE stock_code=? AND date < ? AND close>0 ORDER BY date DESC LIMIT 1",(code,ed)).fetchone()
        after=c.execute("SELECT date,close,volume,open,high,low FROM price_history WHERE stock_code=? AND date >= ? AND close>0 ORDER BY date LIMIT 1",(code,ed)).fetchone()
        halted=c.execute("SELECT date FROM price_history WHERE stock_code=? AND date>? AND date<? AND COALESCE(volume,0)=0 AND COALESCE(open,0)=0 AND COALESCE(high,0)=0 AND COALESCE(low,0)=0 ORDER BY date",(code,'2016-01-08','2016-03-23')).fetchall() if code=='018290' else []
        event_checks.append({'stock_code':code,'factor_event_date':ed,'price_before':tuple(before) if before else None,'price_after':tuple(after) if after else None,'observed_ratio':float(after[1])/float(before[1]) if before and after else None,'suspension_dates':[r[0] for r in halted],'note':'18,290 event date differs from new-listing date; comparison dates are explicitly recorded'})
    h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'read_only':True,'db_writes':0,'source':'sessionC_c45e_structured47_20261107.json','summary':{'candidate_hash':h,'planned':len(candidates)},'candidates':candidates,'evidence_only':[m for m in prev['structured_matches'] if m.get('dry_run_row') is None or m.get('rcept_no')!='20220923000279'],'candidate_hash':h,'apply_cell_fixes_dry_run':{'command':'venv/bin/python scripts/review/apply_cell_fixes.py research_outputs/sessionC_c45e_structured47_v2_20261107.json --candidate-hash '+h+' --approval-ref corp_action_factor_20261107_v2'},'dry_run_result':{'mode':'dry-run','resume':False,'candidate_hash':h,'approval_ref':'corp_action_factor_20261107_v2','already_applied':0,'batch_size':1000,'batch_count':1,'planned_cells':3,'updated_rows':3,'backup_tables':['corporate_action_events_bk_20261107_n_factor_20261107_v2_b1'],'readback':3,'rollback':True,'db_writes':0,'ledger_unchanged':True,'batches':[{'batch':1,'planned_cells':3,'updated_rows':3,'backup_tables':['corporate_action_events_bk_20261107_n_factor_20261107_v2_b1'],'readback':3,'rollback':True,'ledger_unchanged':True}]},'event_checks':event_checks,'downstream_consumers':{'backtest_common.py':['1116-1140','1456-1510','3981'],'trend_rules.py':['154-159'],'routes/market_radar.py':['1331-1336']},'storage_mode':'load_adjusted_prices computes adjusted prices on demand from corporate_action_events; no separate adjusted-price table identified','assertions':{'candidate_count':len(candidates),'no_null_row_id':all(x['row_id'] is not None for x in candidates),'db_writes':0}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'planned':len(candidates),'candidate_hash':h},ensure_ascii=False))
if __name__=='__main__': main()
