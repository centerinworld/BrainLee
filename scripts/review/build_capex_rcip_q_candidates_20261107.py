"""B-64: build quarterly R-CIP candidates from Session D's 374-key scope."""
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_rcip_v3_20261107 import base_and_rcip, close
from scripts.review.build_capex_rcip_candidates_20261107 import evidence
OUT=ROOT/'research_outputs/sessionB_capex_rcip_q_candidates_20261107.json'
KEY=ROOT/'research_outputs/kpi_residual_keys_sessionD_v2_20261107.json'
def main():
 d=json.loads(KEY.read_text()); keys=[x for x in d['rows'] if x.get('area')=='CapEx']; assert len(keys)==374
 c=connect_primary_db(readonly=True,timeout=900); candidates=[]; holds=[]; overlap=[]
 for k in keys:
  code,y,q,fs=str(k['stock_code']),int(k['year']),int(k['quarter']),str(k['report_type'])
  if q not in (1,2,3,4): holds.append({'key':[code,y,q,fs,'capex_q'],'reason':'not_quarter'}); continue
  base,after,kind=base_and_rcip(code,y,q,fs); fg=k.get('fnguide_value')
  row=c.execute('select id,capex,capex_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1',(code,y,q,fs)).fetchone()
  target_field='capex_q' if q else 'capex'
  if row is None: holds.append({'key':[code,y,q,fs,target_field],'reason':'row_missing','rcip':after}); continue
  rid,cap,capq=row
  if c.execute("select 1 from data_fix_log where table_name='cash_flow_data' and scope like %s and source like '%capex_rcip_20261107_v2%' limit 1",(f'cash_flow_data/{rid}/%',)).fetchone(): overlap.append([code,y,q,fs,target_field]); continue
  before=cap if not q else capq
  if after is None or fg is None or after<=0 or not close(after,fg) or (before is not None and abs(after-fg)>=abs(before-fg)): holds.append({'key':[code,y,q,fs,target_field],'reason':'gate_failed','rcip':after,'fg':fg}); continue
  paths,rcepts,accounts=evidence(code,y,q,fs)
  candidates.append({'table':'cash_flow_data','row_id':int(rid),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':target_field,'op':'UPDATE','before':before,'after':after,'fnguide_value':fg,'rcept_no':rcepts[0] if rcepts else None,'rcept_nos':rcepts,'account_ids':accounts,'source':'dart_capex_ppe_rcip_quarterly','as_of':'2026-11-07','raw_paths':paths,'period_rule':'Q4=annual-Q3 YTD (D-6)' if q==4 else ('YTD difference' if q in (2,3) else 'Q1 direct'),'db_basis':f'cash_flow_data.{target_field}','candidate_basis':'fresh R-CIP value; FnGuide validation only'})
 c.close(); h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 out={'run_id':'B64-capex-rcip-q-20261107','read_only':True,'db_writes':0,'input':str(KEY),'input_capex_q_count':len(keys),'candidates':candidates,'holds':holds,'overlap_with_b62':overlap,'summary':{'candidate_hash':h,'candidate_count':len(candidates),'expected_remaining':374-len(candidates),'tolerance':'KRW 2,000,000; FX 0.5%','fnguide_not_source':True},'assertions':{'input_374':len(keys)==374,'overlap_checked':True}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'input':374,'candidates':len(candidates),'holds':len(holds),'overlap':len(overlap),'candidate_hash':h},ensure_ascii=False))
if __name__=='__main__': main()
