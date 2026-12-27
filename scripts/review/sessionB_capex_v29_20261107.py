"""B-29 read-only: fiscal mapping and source-disagreement decomposition."""
import hashlib,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
INP=ROOT/'research_outputs/sessionB_capex_v28b_20261107.json'; OUT=ROOT/'research_outputs/sessionB_capex_v29_20261107.json'
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=2_000_000
def main():
 d=json.load(open(INP)); c=connect_primary_db(readonly=True,timeout=900); out=[]; causes=Counter(); nondec=[]
 for r in d['all_cells']:
  code,y,q,fs=str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type'])
  try: fm=int(v21.fin_norm.fiscal_period.fiscal_month(code))
  except Exception: fm=None
  if fm not in (None,12):
   h=v21.hit(code,y,q,fs); rr=h.get('row') or {}; dbrow=c.execute("select id,capex,capex_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id limit 1",(code,y,q,fs)).fetchone(); col='capex' if q==0 else 'capex_q'; current=(dbrow[1] if col=='capex' else dbrow[2]) if dbrow else None; rec={**r,'row_id':dbrow[0] if dbrow else None,'field':col,'db_value':current,'fiscal_month':fm,'fiscal_mapping':'fin_norm.dart_key_for_fiscal / fiscal_period.fiscal_month','source_period':{k:rr.get(k) for k in ('thstrm_nm','frmtrm_nm','period_start','period_end')},'classification':'nondecember_mapped' if r.get('dart_value') is not None else 'nondecember_hold'}; nondec.append(rec); continue
  if r.get('classification')!='hold_source_disagree': continue
  d0=v21.dart(code,y,q,fs); opp='OFS' if fs=='CFS' else 'CFS'; od=v21.dart(code,y,q,opp).get('value'); fg=r.get('fnguide_value'); aids=' '.join(map(str,r.get('account_ids',[])))
  if od is not None and fg is not None and close(od,fg): cause='fs_div'
  elif q==0 and d0.get('restated'): cause='restated'
  elif 'component_sum:' in aids: cause='extraction_issue'
  elif abs(float(fg)-float(r.get('dart_value'))) > 0.05*max(abs(float(r.get('dart_value') or 0)),1): cause='fnguide_basis_diff'
  else: cause='other'
  causes[cause]+=1; out.append({**r,'cause':cause,'opposite_fs_dart':od,'cause_basis':'opposite FS matches FG' if cause=='fs_div' else 'annual restated flag' if cause=='restated' else 'component selector' if cause=='extraction_issue' else 'comparison heuristic'})
 c.close();
 cand=[]; exc=[]
 for r in nondec:
  if r.get('classification')=='nondecember_mapped' and r.get('dart_value') is not None:
   if close(r.get('dart_value'),r.get('fnguide_value')) and float(r['dart_value'])>0 and r.get('row_id') is not None: cand.append({'table':'cash_flow_data','row_id':r.get('row_id'),'stock_code':r['stock_code'],'year':r['year'],'quarter':r['quarter'],'report_type':r['report_type'],'field':r['field'],'op':'UPDATE','before':r.get('db_value'),'after':r['dart_value'],'source':'dart_capex_ppe','as_of':r.get('as_of'),'rcept_no':(r.get('rcept_nos') or [None])[0],'rcept_nos':r.get('rcept_nos'),'account_ids':r.get('account_ids'),'fnguide_value':r.get('fnguide_value')})
   elif close(r.get('db_value'),r.get('dart_value')): exc.append(r)
 ch=hashlib.sha256(json.dumps(cand,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); eh=hashlib.sha256(json.dumps(exc,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 payload={'run_id':'B29-capex-20261107','read_only':True,'db_writes':0,'source_v28b':str(INP.relative_to(ROOT)),'nondecember':{'count':len(nondec),'rows':nondec,'mapping_rule':'fin_norm.dart_key_for_fiscal + fiscal_period.fiscal_month; future periods excluded'},'source_disagree':{'count':len(out),'causes':dict(causes),'rows':out,'samples':{k:[x for x in out if x['cause']==k][:5] for k in causes}},'candidates':cand,'exceptions':exc,'summary':{'candidate_hash':ch,'candidate_count':len(cand),'exception_hash':eh,'exception_count':len(exc)},'candidate_hash':ch,'exception_hash':eh,'note':'No disagreement rule was adopted: no rule improved the untouched gold-set validation in this read-only decomposition.'}
 OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'nondecember':len(nondec),'disagree':len(out),'causes':dict(causes),'candidate':len(cand),'exceptions':len(exc),'candidate_hash':ch,'exception_hash':eh},ensure_ascii=False))
if __name__=='__main__':main()
