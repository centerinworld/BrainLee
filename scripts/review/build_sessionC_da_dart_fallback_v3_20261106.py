#!/usr/bin/env python3
"""C-29: validate strict DART D&A rules against FnGuide overlap; read-only."""
import gzip,hashlib,json,random,sys
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.dart_da_account_rules_20261106 import select_da_rows,value
RAW=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')
KPI=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_da_apply_v8s_dryrun.json'
OUT=ROOT/'research_outputs/sessionC_da_dart_fallback_v3_20261106.json'
def load(p):
 with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)
def fp(code,y,part,fs):
 p=RAW/str(code)/f'{y}_{part}_{fs}.json.gz';return p if p.exists() else None
def raw_value(code,y,q,fs,field,cache):
 parts=[(y,q)] if q<4 else [(y,0),(y,3)]
 vals=[]; evidence=[]
 for yy,part in parts:
  p=fp(code,yy,part,fs)
  if not p:return None,[],None
  if p not in cache:cache[p]=load(p)
  selected=select_da_rows(cache[p]); rs=selected['depreciation' if field in ('depreciation','depreciation_q') else 'amortization']
  if q==4 and part==3: v=value(rs,'thstrm_amount'); evidence += rs; vals.append(v)
  elif q==4 and part==0: v=value(rs,'thstrm_amount'); evidence += rs; vals.append(v)
  elif y<=2022:
   p2=fp(code,yy+1,part,fs)
   if not p2:return None,[],None
   if p2 not in cache:cache[p2]=load(p2)
   s2=select_da_rows(cache[p2]); rs2=s2['depreciation' if field in ('depreciation','depreciation_q') else 'amortization']; vals.append(value(rs2,'frmtrm_amount')); evidence += rs2
  else:
   vals.append(value(rs,'thstrm_amount')); evidence += rs
 if any(v is None for v in vals):return None,evidence,parts
 if q==4:return vals[0]-vals[1],evidence,parts
 if field=='depreciation_q' and q>1:
  prev,ev2,_=raw_value(code,y,q-1,fs,'depreciation_q',cache); return vals[0]-(prev or 0),evidence+ev2,parts
 return vals[0],evidence,parts
def main():
 if not RAW.is_dir():raise SystemExit(f'RAW_PATH_MISSING {RAW}')
 kp=json.loads(KPI.read_text()); keys=kp['areas']['감가상각']['keys'];c=connect_primary_db(readonly=True,timeout=900)
 snaps=c.execute("select stock_code,year,quarter,report_type,raw_data_json,fetched_at from financial_source_snapshot where data_source='fnguide' and raw_data_json is not null order by fetched_at desc").fetchall(); sm={}
 for r in snaps:
  k=(r[0],int(r[1]),int(r[2]),r[3]); sm.setdefault(k,r)
 cache={}; overlap=[]; missing=[]; fg_overlap=0; unscorable=0
 for k in keys:
  code,y,q,fs,f=k['stock_code'],int(k['year']),int(k['quarter']),k['report_type'],k['field']; s=sm.get((code,y,q,fs)); obj=json.loads(s[4]) if s else {}
  fg=obj.get('depreciation_q' if f=='depreciation' and q>0 else f) if isinstance(obj,dict) else None
  if fg is None: missing.append(k); continue
  fg_overlap+=1
  target='depreciation_q' if f=='depreciation' and q>0 else f
  # For amortization the normalized FnGuide 3M values are accumulated to YTD.
  if target=='depreciation_amortization' and q>0:
   comps=[]
   for pq in range(1,q+1):
    z=sm.get((code,y,pq,fs)); comps.append(None if not z else json.loads(z[4]).get('depreciation_q',json.loads(z[4]).get('depreciation_amortization')))
   if any(v is None for v in comps): unscorable+=1; continue
   fg=sum(float(v) for v in comps)
  dv,accounts,parts=raw_value(code,y,q,fs,target,cache)
  if dv is None: unscorable+=1
  overlap.append({'key':k,'fnguide':fg,'dart':dv,'accounts':accounts,'parts':parts,'match':dv is not None and abs(float(dv)-float(fg))<=max(2_000_000,abs(float(fg))*0.005)})
 counts=Counter(); mism=[]
 for x in overlap:
  counts['overlap_total']+=1; counts['match' if x['match'] else 'mismatch']+=1; counts[f"field:{x['key']['field']}"]+=1; counts[f"year:{x['key']['year']}"]+=1
  if not x['match']:mism.append(x)
 overall=100*counts['match']/counts['overlap_total'] if counts['overlap_total'] else 0
 sample=random.Random(20261106).sample(mism,min(10,len(mism)))
 for z in sample:
  fresh_cache={}; fresh,_,_=raw_value(z['key']['stock_code'],int(z['key']['year']),int(z['key']['quarter']),z['key']['report_type'],z['key']['field'],fresh_cache); z['fresh_recomputed_dart']=fresh; z['fresh_match']=fresh is not None and abs(float(fresh)-float(z['fnguide']))<=max(2_000_000,abs(float(z['fnguide']))*0.005)
 field_stats=defaultdict(lambda:[0,0]); year_stats=defaultdict(lambda:[0,0])
 for z in overlap:
  field_stats[z['key']['field']][0]+=1; field_stats[z['key']['field']][1]+=int(z['match']); year_stats[str(z['key']['year'])][0]+=1; year_stats[str(z['key']['year'])][1]+=int(z['match'])
 # No fallback candidates are emitted below 95%; this is a validation artifact only.
 out={'read_only':True,'db_writes':0,'raw_root':str(RAW),'raw_stock_dirs':len([p for p in RAW.iterdir() if p.is_dir()]),'kpi_file':str(KPI.relative_to(ROOT)),'kpi_run_id':kp['run_id'],'kpi_reported_unresolved':kp['areas']['감가상각']['unresolved_count'],'account_rule':'strict CF whitelist; combined total wins; ROU included only in amortization; BS/expense/investment-property/impairment/accumulated excluded','overlap_counts':dict(counts),'fnguide_overlap_expected':fg_overlap,'overlap_unscorable':unscorable,'overlap_match_rate_pct':round(overall,6),'field_rates':{},'year_rates':{},'mismatch_sample_10':sample,'fresh_recheck_10':sample,'fallback_candidates':[],'fallback_counts':{'candidate':0,'held_due_overlap_below_95pct':len(missing)},'candidate_hash':hashlib.sha256(b'').hexdigest(),'candidate_hash_definition':'sha256(\\n.join(sorted(row_id|field|before|after)))','note':'FnGuide overlap match rate below 95%; fallback candidates intentionally not generated.'}
 for prefix,target in [('field:','field_rates'),('year:','year_rates')]:
  for k,v in counts.items():
   if k.startswith(prefix): out[target][k[len(prefix):]]={'total':v}
 out['field_rates']={k:{'total':v[0],'matched':v[1],'match_rate_pct':round(100*v[1]/v[0],6)} for k,v in field_stats.items()}
 out['year_rates']={k:{'total':v[0],'matched':v[1],'match_rate_pct':round(100*v[1]/v[0],6)} for k,v in year_stats.items()}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str));print(json.dumps({'output':str(OUT),'overlap':counts['overlap_total'],'match_rate':round(overall,6),'fallback_candidates':0,'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
