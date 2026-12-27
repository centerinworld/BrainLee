#!/usr/bin/env python3
import json,hashlib,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[1]
def main():
    plan=json.loads((ROOT/'research_outputs/c45e_factor_c_plan_20261107.json').read_text()); c=connect_primary_db(readonly=True,timeout=900); rows=[]
    for p in plan['candidates']:
        code,d=p['stock_code'],p['event_date']; ev=c.execute('select id,backward_price_factor,evidence_rcept_no from corporate_action_events where stock_code=%s and event_date=%s order by id desc limit 1',(code,d)).fetchone(); cur=float(ev[1]) if ev and ev[1] is not None else None
        rows.append({'table':'corporate_action_events','row_id':int(ev[0]) if ev else None,'field':'backward_price_factor','stock_code':code,'event_date':d,'event_type':p['event_type'],'before':cur,'after':float(p['share_ratio']),'source':'KRX share-count ratio / C-73 plan','as_of':'2026-11-07','rcept_no':ev[2] if ev else None,'report_rcept_nos':['not_available_in_C73_input','not_available_in_C73_input'],'shares_before':p['shares_before'],'shares_after':p['shares_after'],'share_ratio':p['share_ratio'],'price_observed_ratio':p['price_observed_ratio'],'integer_like':abs(float(p['share_ratio'])-round(float(p['share_ratio'])))<1e-5,'within_5pct':p['relative_difference']<=.05,'evidence':'정기보고서 발행주식 총수 원문 rcept는 C-73 입력에 없음; C안 KRX before/after와 가격 관측비 사용'})
    h=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); out={'read_only':True,'db_writes':0,'source':'c45e_factor_c_plan_20261107.json','candidates':rows,'summary':{'candidate_hash':h,'count':len(rows)},'apply_cell_fixes_dry_run':None,'assertions':{'count':len(rows),'within_5pct':all(r['within_5pct'] for r in rows),'no_null_row_id':all(r['row_id'] is not None for r in rows)}}; pth=ROOT/'research_outputs/sessionC_c73_factor_candidates_20261107.json'; pth.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'path':str(pth),'hash':h,'count':len(rows)},ensure_ascii=False))
if __name__=='__main__': main()
