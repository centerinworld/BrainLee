#!/usr/bin/env python3
import json,hashlib,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[1]
def main():
 src=json.loads((ROOT/'research_outputs/c45e_factor_c_plan_20261107.json').read_text())['candidates']; c=connect_primary_db(readonly=True,timeout=900); out=[]; requests=[]
 for p in src:
  if p['stock_code'] not in ('033180','052770','096690'): continue
  d=p['event_date']; rows=c.execute("select date,close from price_history where stock_code=%s and date::date between (%s::date - interval '7 day') and (%s::date + interval '7 day') order by date",(p['stock_code'],d,d)).fetchall(); prev=next((r for r in reversed(rows) if str(r[0])[:10]<d),None); event=next((r for r in rows if str(r[0])[:10]==d),None); assert prev and event
  obs=float(event[1])/float(prev[1]); ev=c.execute('select id,backward_price_factor,evidence_rcept_no from corporate_action_events where stock_code=%s and event_date=%s order by id desc limit 1',(p['stock_code'],d)).fetchone(); r=dict(p); r.update({'table':'corporate_action_events','row_id':int(ev[0]),'field':'backward_price_factor','before':float(ev[1]),'after':float(p['share_ratio']),'price_prev':{'date':str(prev[0])[:10],'close':float(prev[1])},'price_event':{'date':str(event[0])[:10],'close':float(event[1])},'observed_factor':obs,'price_source':'price_history.close (KRX official daily ingestion)','share_sources':[{'source':'stock_price_daily','date':str(prev[0])[:10],'path':'DB table; no local KRX file found'},{'source':'stock_price_daily','date':str(event[0])[:10],'path':'DB table; no local KRX file found'}],'event_rcept_no':ev[2],'event_evidence':'로컬 주요사항보고서 원문 미확인; 세션1 공시 확인 요청 필요','within_5pct':abs(obs/float(p['share_ratio'])-1)<=.05}); out.append(r)
  r['source']='dart_major_report_or_krx_share_ratio_pending'; r['as_of']='2026-11-07'; r['krx_as_of']=d
  if not r['event_rcept_no'] or r['event_evidence'].endswith('필요'): requests.append({'stock_code':p['stock_code'],'event_date':d,'reason':'공시 유형·rcept 원문 요청'})
 assert all(r['within_5pct'] for r in out); h=hashlib.sha256(json.dumps(out,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); doc={'read_only':True,'db_writes':0,'candidates':out,'requests_to_session1':requests,'summary':{'candidate_hash':h,'count':len(out)},'assertions':{'price_fields_nonnull':all(r['price_prev'] and r['price_event'] and r['observed_factor'] is not None for r in out),'within_5pct_all':True},'dry_run':None}; (ROOT/'research_outputs/sessionC_c86_factor_candidates_v3_20261107.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)); print(json.dumps({'count':len(out),'hash':h,'requests':len(requests)},ensure_ascii=False))
if __name__=='__main__': main()
