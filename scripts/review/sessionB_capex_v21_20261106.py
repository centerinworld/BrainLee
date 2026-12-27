"""B-21 CapEx: fiscal-period and post-year restatement policy dry-run."""
from __future__ import annotations
import gzip,hashlib,json,random,sys
from collections import Counter,defaultdict
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm,fin_truth
KEY=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json';OUT=ROOT/'research_outputs/sessionB_capex_v21_20261106.json'
def n(v):
 try:return None if v in (None,'','-') else float(str(v).replace(',',''))
 except:return None
def close(a,b):return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def path(code,y,q,fs):
 by,bq=fin_norm.dart_key_for_fiscal(str(code),int(y),0 if q in (0,4) else q);return fin_norm.RAW_DART/str(code)/f'{by}_{bq}_{fs}.json.gz'
def hit(code,y,q,fs,amount_col='thstrm_amount'):
 p=path(code,y,q,fs)
 if not p.exists():return {'path':str(p),'row':None,'reason':'RAW_FILE_MISSING'}
 try: rows=json.loads(gzip.decompress(p.read_bytes()))
 except Exception as e:return {'path':str(p),'row':None,'reason':'RAW_PARSE_ERROR:'+type(e).__name__}
 h=fin_truth.select_cf_total(rows,'capex',amount_col=amount_col);return {'path':str(p),'row':h,'reason':None if h else 'CAPEX_ACCOUNT_NOT_FOUND'}
def m(code,y,q,fs,col='thstrm_amount'):
 x=hit(code,y,q,fs,col);r=x['row'];return {'path':x['path'],'reason':x['reason'],'account_id':r.get('account_id') if r else None,'rcept_no':r.get('rcept_no') if r else None,'report_code':r.get('reprt_code') or r.get('report_code') if r else None,'value':n(r.get(col)) if r else None}
def fiscal_period(code,y,q):
 q=4 if q in (0,4) else q; end_ym=fin_norm.fiscal_period.period_end(code,y,q);ey,em=map(int,end_ym.split('-'));end=date(ey,em,28)+timedelta(days=4);end=end.replace(day=1)-timedelta(days=1)
 fy_end=fin_norm.fiscal_period.period_end(code,y,4);fy,fm=map(int,fy_end.split('-'))
 if q==4:
  start=date(fy,1,1) if fm==12 else date(fy-1,fm+1,1)
 elif q==1:
  start=date(fy,1,1) if fm==12 else date(fy-1,fm+1,1)
 else:
  prev=fin_norm.fiscal_period.period_end(code,y,q-1);py,pm=map(int,prev.split('-'));start=date(py,pm,1)+timedelta(days=32);start=start.replace(day=1)
 return start.isoformat(),end.isoformat()
def dart(code,y,q,fs):
 if q==0:
  cur=m(code,y,0,fs);base=cur;restated=False
  if y in (2023,2024):
   nxt=m(code,y+1,0,fs,'frmtrm_amount');
   if nxt['value'] is not None:base=nxt;restated=cur['value'] is not None and cur['value']!=nxt['value']
  return {'value':base['value'],'annual_thstrm':cur['value'],'annual_basis':'restated_frmtrm' if restated or y in (2023,2024) and base is not cur else 'thstrm','restated':restated,'sources':[cur,base]}
 if q==4:
  annual=dart(code,y,0,fs);q3=m(code,y,3,fs);return {'value':annual['value']-q3['value'] if annual['value'] is not None and q3['value'] is not None else None,'ytd':annual['value'],'q3m':annual['value']-q3['value'] if annual['value'] is not None and q3['value'] is not None else None,'sources':annual['sources']+[q3]}
 cur=m(code,y,q,fs);prev=m(code,y,q-1,fs);raw=hit(code,y,q,fs);r=raw['row'];direct=n(r.get('thstrm_q_amount')) if r else None
 return {'value':direct if direct is not None else (cur['value']-prev['value'] if cur['value'] is not None and prev['value'] is not None else None),'ytd':cur['value'],'q3m':direct if direct is not None else (cur['value']-prev['value'] if cur['value'] is not None and prev['value'] is not None else None),'sources':[cur,prev]}
def quota():
 try:
  p=json.loads((ROOT/'.api_quota_state.json').read_text());return p.get('DART',{})
 except Exception as e:return {'error':type(e).__name__+':'+str(e)}
def main():
 keys=json.loads(KEY.read_text())['areas']['CapEx']['keys'];conn=connect_primary_db(readonly=True,timeout=900);fg={};led=defaultdict(list)
 for r in conn.execute("select stock_code,year,quarter,report_type,capex,fetched_at from financial_source_snapshot where data_source='fnguide' and fetched_at is not null order by fetched_at desc"):fg.setdefault((str(r[0]),int(r[1]),int(r[2]),str(r[3])),{'value':n(r[4]),'fetched_at':str(r[5])})
 for r in conn.execute('select id,stock_code,year,quarter,report_type,capex,capex_q from cash_flow_data'):
  if r[2] is not None and r[3] is not None and r[4] is not None:led[(str(r[1]),int(r[2]),int(r[3]),str(r[4]))].append(r)
 conn.close();cells=[];cnt=Counter();exc=[];cand=[]
 for x in keys:
  code=str(x['stock_code']);y=int(x['year']);q=int(x['quarter']);fs=str(x['report_type']);k=(code,y,q,fs);d=dart(code,y,q,fs);row=(led.get(k) or [None])[0];dbcap=n(row[5]) if row else None;dbq=n(row[6]) if row else None;col='capex' if q==0 else 'capex_q';db=dbcap if col=='capex' else dbq;fgx=fg.get(k);fval=fgx['value'] if fgx else None;fresh=fgx is not None and fgx.get('fetched_at','')>='2026-10-07'
  ps,pe=fiscal_period(code,y,q);src=d['sources'];present=all(s.get('reason') is None for s in src);future=pe>date.today().isoformat();basis='annual' if q==0 else ('3m_d6' if q==4 else '3m');dv=d['value']
  bucket='fiscal_year_unverified' if future else ('dart_raw_missing' if not present and all(s.get('reason')=='RAW_FILE_MISSING' for s in src) else ('dart_value_missing' if dv is None else ('db_matches_dart' if close(db,dv) else ('candidate' if fresh and close(fval,dv) else ('candidate_dart_only' if not fresh or fval is None else 'other')))))
  cnt[bucket]+=1;rec={'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':'capex','row_id':int(row[0]) if row else None,'db_capex':dbcap,'db_capex_q':dbq,'kpi_compared_column':col,'db_value_compared':db,'db_basis':basis,'dart_value':dv,'dart_ytd_or_annual':d.get('ytd',d.get('value')),'dart_3m':d.get('q3m'),'dart_basis':basis,'annual_basis':d.get('annual_basis'),'restated_changed':d.get('restated',False),'raw_paths':[s.get('path') for s in src],'rcept_nos':[s.get('rcept_no') for s in src],'report_codes':[s.get('report_code') for s in src],'account_ids':[s.get('account_id') for s in src],'account_id':src[0].get('account_id'),'period_start':ps,'period_end':pe,'q_start':ps if q else None,'q_end':pe if q else None,'fnguide_value':fval,'fetched_at':fgx.get('fetched_at') if fgx else None,'classification':bucket}
  if bucket=='db_matches_dart' and not code.startswith('9'):rec['exception_reason_code']='FNGUIDE_ONLY_DIFF';exc.append(rec)
  if bucket in ('candidate','candidate_dart_only') and not code.startswith('9'):
   rec.update({'field':col,'op':'null_fill' if db is None else 'value_fill','before':db,'after':dv,'source':'dart_capex_ppe','as_of':datetime.now(timezone.utc).isoformat()});cand.append(rec)
  cells.append(rec)
 assert sum(cnt.values())==len(keys)
 sample=[x for x in cells if (x['stock_code'],x['year'],x['quarter']) in {('001720',2026,0),('006910',2024,0),('005860',2024,0)}];rest=[x for x in cells if x not in sample];sample+=random.Random(20261106).sample(rest,min(10-len(sample),len(rest)))
 eh=hashlib.sha256(json.dumps(exc,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest();ch=hashlib.sha256(json.dumps(cand,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest();out={'run_id':'B21-capex-20261106','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'actual_key_count':len(keys),'requested_key_count':988,'key_count_mismatch':988-len(keys),'counts':dict(cnt),'all_cells':cells,'verification_sample_10':sample,'exceptions':exc,'exception_hash':eh,'candidates':cand,'candidate_hash':ch,'limiter':quota(),'kpi_compared_rule':'build_field_verification_20261003.py:300-304; q0 capex, q1-q4 capex_q','policy':'2023-2024 annual frmtrm from next-year report; 2025 annual thstrm; Q4 D-6; Q1-Q3 initial thstrm'}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'counts':dict(cnt),'sample':len(sample),'exceptions':len(exc),'candidates':len(cand),'exception_hash':eh,'candidate_hash':ch},ensure_ascii=False))
if __name__=='__main__':main()
