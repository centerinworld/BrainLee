"""B-70: classify Session D v3's 190 CapEx residuals; read-only."""
import hashlib,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_rcip_v3_20261107 import base_and_rcip, close
from scripts.review.build_capex_rcip_candidates_20261107 import evidence
KEY=ROOT/'research_outputs/kpi_residual_keys_sessionD_v3_20261107.json'; OUT=ROOT/'research_outputs/sessionB_capex_residual190_20261107.json'
def main():
 d=json.loads(KEY.read_text()); rows=[x for x in d['rows'] if x.get('area')=='CapEx']; assert len(rows)==190 and d['key_sha256'].startswith('cf12ff5d5ec0')
 c=connect_primary_db(readonly=True,timeout=900); details=[]; candidates=[]; counts=Counter(); missing=[]; d1=[]
 for k in rows:
  code,y,q,fs=str(k['stock_code']),int(k['year']),int(k['quarter']),str(k['report_type']); field='capex' if q==0 else 'capex_q'; dbrows=c.execute(f'select id,{field},data_source from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc',(code,y,q,fs)).fetchall()
  if not dbrows: counts['row_missing']+=1; missing.append({'key':[code,y,q,fs,field],'reason':'row_missing'}); continue
  rid,before,source=dbrows[0]; base,after,kind=base_and_rcip(code,y,q,fs); fg=k.get('fnguide_value')
  if after is None:
   reason='raw_or_account_missing' if kind in ('raw_missing','q4_missing','prior_missing','account_missing') else 'calculation_unavailable'; counts[reason]+=1; missing.append({'key':[code,y,q,fs,field],'reason':reason,'kind':kind,'raw_paths':[]}); continue
  if before is not None and abs(float(before)-float(after))<=2_000_000:
   counts['db_equals_dart']+=1; d1.append({'key':[code,y,q,fs,field],'row_id':rid,'db_value':before,'dart_value':after,'fnguide_value':fg,'kind':kind}); continue
  if fg is not None and close(after,fg) and (before is None or abs(float(after)-float(fg))<abs(float(before)-float(fg))):
   paths,rcepts,accounts=evidence(code,y,q,fs); assert paths and accounts
   candidates.append({'table':'cash_flow_data','row_id':int(rid),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'op':'UPDATE','before':before,'after':after,'fnguide_value':fg,'rcept_no':rcepts[0] if rcepts else None,'rcept_nos':rcepts,'account_ids':accounts,'source':'dart_capex_ppe_rcip','as_of':'2026-11-07','raw_paths':paths,'period_rule':'annual direct' if q==0 else ('Q4=annual-Q3 YTD (D-6)' if q==4 else ('YTD difference' if q in (2,3) else 'Q1 direct')),'db_basis':f'cash_flow_data.{field}','data_source':source}); counts['candidate']+=1
  else: counts['source_or_period_disagree']+=1; details.append({'key':[code,y,q,fs,field],'row_id':rid,'classification':'source_or_period_disagree','db_value':before,'dart_value':after,'fnguide_value':fg,'kind':kind,'data_source':source})
 c.close(); h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); total=sum(counts.values())
 out={'run_id':'B70-capex-residual190-20261107','read_only':True,'db_writes':0,'input':str(KEY),'input_key_sha256':d['key_sha256'],'input_count':190,'classification_counts':dict(counts),'classification_sum_assert':total==190,'candidates':candidates,'candidate_hash':h,'summary':{'candidate_hash':h,'candidate_count':len(candidates),'tolerance':'KRW 2,000,000; FX 0.5%','fnguide_not_source':True},'d1_handoff':d1,'missing_or_unavailable':missing,'other_details':details,'expected_remaining':190-len(candidates),'dry_run':{'status':'pending','db_writes':0}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'input':190,'counts':dict(counts),'candidates':len(candidates),'remaining':190-len(candidates),'hash':h},ensure_ascii=False))
if __name__=='__main__':main()
