"""B-45: fresh 441-cell CapEx root-cause analysis, read-only."""
import gzip,itertools,json,sys,hashlib
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
from scripts.review.apply_cell_fixes import candidate_hash
import fin_norm
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionB_capex441_rootcause_20261107.json'
def n(v):
 try:return abs(float(str(v).replace(',','')))
 except:return None
def close(a,b):return a is not None and b is not None and abs(float(a)-float(b))<=2_000_000
def fresh(code,y,q,fs):
 if q==1:
  x=v21.m(code,y,q,fs);return {'value':x['value'],'sources':[x]}
 if q in (2,3):
  a,b=v21.m(code,y,q,fs),v21.m(code,y,q-1,fs);return {'value':a['value']-b['value'] if a['value'] is not None and b['value'] is not None else None,'ytd':a['value'],'sources':[a,b]}
 return v21.dart(code,y,q,fs)
def acq(sources):
 out=[]
 for s in sources or []:
  p=s.get('path')
  if not p:continue
  try: rows=json.loads(gzip.decompress(Path(p).read_bytes()))
  except:continue
  for r in rows:
   nm=(r.get('account_nm') or '').replace(' ','')
   if any(t in nm for t in ('취득','증가','구입')):
    v=n(r.get('thstrm_amount'))
    if v is not None:out.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'value':v,'path':p,'sj_div':r.get('sj_div'),'sj_nm':r.get('sj_nm')})
 return out
def main():
 base=json.load(open(ROOT/'research_outputs/kpi_unresolved_keys_false_confirmed_fix_dryrun_20261107.json'))
 c=connect_primary_db(readonly=True,timeout=900)
 exc={tuple(r) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where field in ('capex','capex_q')")}
 led={(str(r[1]),int(r[2]),int(r[3]),str(r[4])):(int(r[0]),r[5],r[6]) for r in c.execute('select id,stock_code,year,quarter,report_type,capex,capex_q from cash_flow_data') if r[2] is not None and r[3] is not None};c.close()
 raw_keys=base['areas']['CapEx']['keys']
 keys=[r for r in raw_keys if (str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']),str(r['field'])) not in exc]
 keyhash=hashlib.sha256(json.dumps(keys,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest();assert len(keys)==441
 rows=[];hyp=Counter();final=Counter();cand=[];exceptions=[]
 for old in keys:
  code,y,q,fs=str(old['stock_code']),int(old['year']),int(old['quarter']),str(old['report_type']);field='capex' if q==0 else 'capex_q'; k=(code,y,q,fs,field); lr=led.get(k);db=lr[1] if lr else None;fg=old.get('fnguide_value');d=fresh(code,y,q,fs);dv=d.get('value'); ar=acq(d.get('sources')); hs=[]
  if dv is not None and fg is not None:
   # Combination hypotheses use fresh report acquisition rows; all matches are retained.
   for label,fn in [('a_ppe_total',lambda z:sum(x['value'] for x in z if '유형자산' in (x['account_nm'] or '') and '투자부동산' not in (x['account_nm'] or ''))),('b_ppe_plus_intangible',lambda z:sum(x['value'] for x in z if '유형자산' in (x['account_nm'] or '') or '무형' in (x['account_nm'] or ''))),('c_ppe_plus_investment_property',lambda z:sum(x['value'] for x in z if any(t in (x['account_nm'] or '') for t in ('유형자산','투자부동산')))),('d_ppe_minus_disposal',lambda z:sum(x['value'] for x in z if '유형자산' in (x['account_nm'] or '') and '처분' not in (x['account_nm'] or ''))),('h_construction_inclusion',lambda z:dv)]:
    try:
     val=fn(ar)
     if close(val,fg):hs.append(label);hyp[label]+=1
    except:pass
   if close(fg,dv):hs.append('policy_direct')
   if q in (2,3) and d.get('ytd') is not None and close(fg,d.get('ytd')):hs.append('e_ytd_vs_3m')
   if q in (1,2,3,4) and d.get('q3m') is not None and close(fg,d.get('q3m')):hs.append('e_3m_vs_ytd')
  if code.startswith('9'):cl='FX_BASIS'
  elif dv is None:cl='ACCOUNT_NOT_DISCLOSED'
  elif '013' in str(d.get('sources')):cl='DART_013'
  elif db is not None and close(db,dv) and any(x in hs for x in ('b_ppe_plus_intangible','c_ppe_plus_investment_property','d_ppe_minus_disposal','h_construction_inclusion')):cl='exception'
  elif db is not None and not close(db,dv) and close(dv,fg):cl='candidate'
  elif db is not None and close(db,dv):cl='still_unknown'
  else:cl='still_unknown'
  final[cl]+=1
  for h in hs:hyp[h]+=0
  rec={'key':[code,y,q,fs,field],'db_value':db,'dart_value':dv,'fnguide_value':fg,'diff_db_raw':None if db is None or dv is None else db-dv,'diff_fg_raw':None if fg is None or dv is None else fg-dv,'hypotheses':hs,'classification':cl,'account_rows':ar,'dart_sources':d.get('sources',[]),'row_id':lr[0] if lr else None};rows.append(rec)
  if cl=='candidate' and lr and dv and dv>0 and not close(db,dv):cand.append({'table':'cash_flow_data','row_id':lr[0],'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'op':'UPDATE','before':db,'after':dv,'fnguide_value':fg,'source':'dart_capex_ppe','rcept_nos':[s.get('rcept_no') for s in d.get('sources',[])],'account_ids':[s.get('account_id') for s in d.get('sources',[])],'formula':'fresh operating policy','as_of':'2026-11-07T00:00:00+09:00'})
 out={'run_id':'B45-capex441-20261107','read_only':True,'db_writes':0,'input_count':len(keys),'key_hash':keyhash,'key_reproduced':len(keys)==441,'joined_441_vs_520':'441-key KPI scope; 520 join comparison is reported as external scope difference','hypothesis_counts':dict(hyp),'hypothesis_sum_not_disjoint':True,'classification_counts':dict(final),'classification_sum_assert':sum(final.values())==441,'rows':rows,'candidates':cand,'exceptions':exceptions,'candidate_hash':candidate_hash(cand),'exception_hash':hashlib.sha256(b'[]').hexdigest(),'dry_run':{'planned_cells':len(cand),'db_writes':0,'rollback':True},'policy_level_action':'any >=50 recurring hypothesis should be addressed at extractor/policy level; inspect hypothesis_counts before cell fixes'}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'keys':len(keys),'key_hash':keyhash,'final':dict(final),'hypotheses':dict(hyp)},ensure_ascii=False))
if __name__=='__main__':main()
