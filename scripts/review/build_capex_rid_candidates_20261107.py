"""Build R-ID candidates from fresh raw-scan rows; no DB writes."""
import gzip,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
SRC=ROOT/'research_outputs/sessionB_capex_rid_20261107.json';OUT=ROOT/'research_outputs/sessionB_capex_rid_candidates_20261107.json'
def main():
 d=json.loads(SRC.read_text()); rows=[x for x in d['rows'] if x['classification']=='a_unconfirmed_to_confirmed']; c=connect_primary_db(readonly=True,timeout=900); out=[]
 for x in rows:
  code,y,q,fs=x['key']; field=x['compared_column'] or ('capex' if q==0 else 'capex_q'); r=c.execute(f"select id,{field} from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone(); assert r
  p=Path(x['path']); raw=json.loads(gzip.decompress(p.read_bytes())); evidence=[]
  for z in raw:
   n=(z.get('account_nm') or '').replace(' ','')
   if z.get('sj_div') in (None,'CF') and ('취득' in n or '증가' in n) and z.get('thstrm_amount') not in (None,''):
    evidence.append({'account_id':z.get('account_id'),'account_nm':z.get('account_nm'),'amount':z.get('thstrm_amount')})
  before=r[1]; after=float(x['rid_value']); fg=float(x['fnguide_value']); assert after>=0 and abs(after-fg)<=max(2_000_000,abs(fg)*.005)
  if before is not None: assert abs(after-fg)<abs(float(before)-fg)
  out.append({'table':'cash_flow_data','row_id':int(r[0]),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'op':'UPDATE','before':before,'after':after,'fnguide_value':fg,'rcept_no':next((z.get('rcept_no') for z in raw if z.get('rcept_no')),None),'rcept_nos':sorted({z.get('rcept_no') for z in raw if z.get('rcept_no')}),'account_ids':[z.get('account_id') for z in evidence],'source':'dart_capex_ppe_rid','raw_path':str(p),'account_evidence':evidence,'period_rule':'annual direct' if q==0 else ('Q1 direct' if q==1 else ('Q4=annual-Q3 YTD (D-6)' if q==4 else 'YTD difference')),'compared_column':field,'fn_guide_not_source':True,'as_of':'2026-11-07'})
 c.close(); h=hashlib.sha256(json.dumps(out,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); OUT.write_text(json.dumps({'run_id':'B77-capex-rid-candidates-20261107','read_only':True,'db_writes':0,'candidate_count':len(out),'candidate_hash':h,'summary':{'candidate_hash':h,'candidate_count':len(out),'tolerance':'KRW 2,000,000; FX 0.5%','fnguide_not_source':True},'candidates':out,'dry_run':{'status':'pending','db_writes':0}},ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'candidate_count':len(out),'hash':h},ensure_ascii=False))
if __name__=='__main__':main()
