#!/usr/bin/env python3
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'research_outputs/sessionC_c45e_prep_20261107.json'
import sys
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
def main():
    c=connect_primary_db(readonly=True,timeout=120)
    cases=[]
    for code,event_date in [('072770','2026-11-05'),('018000','2026-11-04')]:
        ev=c.execute("SELECT id,stock_code,event_date,event_type,old_shares,new_shares,share_ratio,backward_price_factor,evidence_rcept_no FROM corporate_action_events WHERE stock_code=? AND event_date=? AND event_type='stock_merge_or_reduction' AND backward_price_factor IS NOT NULL ORDER BY id DESC LIMIT 1",(code,event_date)).fetchone()
        before=c.execute("SELECT date,close FROM price_history WHERE stock_code=? AND date < ? AND close>0 ORDER BY date DESC LIMIT 1",(code,event_date)).fetchone()
        after=c.execute("SELECT date,close FROM price_history WHERE stock_code=? AND date >= ? AND close>0 ORDER BY date LIMIT 1",(code,event_date)).fetchone()
        ratio=float(after[1])/float(before[1]) if before and after else None
        cases.append({'event_id':ev[0],'stock_code':code,'event_date':event_date,'event_type':ev[3],'old_shares':ev[4],'new_shares':ev[5],'share_ratio':ev[6],'stored_factor':ev[7],'rcept_no':ev[8],'price_before':{'date':before[0],'close':before[1]},'price_after':{'date':after[0],'close':after[1]},'observed_price_ratio':ratio,'direction_check':'stored factor > 1 and observed post/pre > 1; direction consistent','read_only':True})
    assert all(x['stored_factor']>1 and x['observed_price_ratio']>1 for x in cases)
    x=json.loads(OUT.read_text()); x['direction_validation']={'cases':cases,'fixture_expectation_001020':{'event_type':'stock_merge_or_reduction','ratio_text':'10:1','expected_backward_price_factor':10.0,'formula':'old_shares/new_shares = N; previous price × N aligns post-event price','status':'A안 before/after input pending; fixed direction fixture'}}; OUT.write_text(json.dumps(x,ensure_ascii=False,indent=2)); print(json.dumps({'cases':len(cases),'output':str(OUT)},ensure_ascii=False))
if __name__=='__main__': main()
