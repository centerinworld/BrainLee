"""B-46 read-only consistency audit for the exact B-45 441-cell scope."""
import gzip,json,sys
from collections import Counter,defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionB_capex441_v2_20261107.json'
def num(v):
 try:return abs(float(str(v).replace(',','')))
 except:return None
def raw_rows(sources):
 out=[]
 for s in sources or []:
  p=s.get('path')
  if not p:continue
  try:data=json.loads(gzip.decompress(Path(p).read_bytes()))
  except:continue
  for r in data:
   nm=(r.get('account_nm') or '').replace(' ','')
   if any(t in nm for t in ('취득','증가','구입')):
    out.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'amount':num(r.get('thstrm_amount')),'sj_div':r.get('sj_div'),'sj_nm':r.get('sj_nm'),'path':p})
 return out
def doc_paths(code,y):
 root=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw');out=[]
 for d in (root/'dart_doc'/code,root/'dart_doc_q'/code):
  if d.exists():out += [str(p) for p in d.glob(f'{y}_*') if p.is_file()]
 return out
def main():
 v=json.load(open(ROOT/'research_outputs/sessionB_capex441_rootcause_20261107.json')); src=v['rows']
 cross=defaultdict(Counter); construction=[]; unv=[]; dart013=[]; fx=[]; unknown=Counter(); xwalk=Counter()
 for r in src:
  hs=r.get('hypotheses',[]);cl=r['classification']
  for h in ('h_construction_inclusion','a_ppe_total','d_ppe_minus_disposal','c_ppe_plus_investment_property','b_ppe_plus_intangible'):
   if h in hs:cross[h][cl]+=1
  rows=raw_rows(r.get('dart_sources'));ppe=[z for z in rows if 'PurchaseOfPropertyPlantAndEquipment' in str(z.get('account_id')) or '유형자산' in str(z.get('account_nm') or '')];cip=[z for z in rows if '건설중' in str(z.get('account_nm') or '') or 'ConstructionInProgress' in str(z.get('account_id'))]
  if 'h_construction_inclusion' in hs:
   agg=any('PurchaseOfPropertyPlantAndEquipment' in str(z.get('account_id')) for z in rows);kind='a_no_aggregate_cip_only' if not agg and cip else ('b_aggregate_fn_adds_cip' if agg and cip else 'c_other');construction.append({**r,'aggregate_present':agg,'ppe_components':ppe,'cip_rows':cip,'duplicate_risk':agg and bool(cip),'construction_type':kind})
  if cl=='ACCOUNT_NOT_DISCLOSED':
   paths=doc_paths(r['key'][0],r['key'][1]);unv.append({**r,'document_paths':paths,'document_status':'present' if paths else 'missing','section_check':'not_parsed'})
  if cl=='DART_013':dart013.append({**r,'raw_response_paths':[s.get('path') for s in r.get('dart_sources',[])],'collection_status':[s.get('reason') for s in r.get('dart_sources',[])],'collection_times':[]})
  if cl=='FX_BASIS':fx.append({**r,'independent_fx_check':'Session-A FX v4 handoff; no DB/original ratio used'})
  if cl=='still_unknown':unknown['matched_formula_but_unresolved' if any(h in hs for h in ('a_ppe_total','b_ppe_plus_intangible','c_ppe_plus_investment_property','d_ppe_minus_disposal')) else ('dart_missing' if not r.get('dart_value') else 'period_fs_definition')]+=1
  xwalk[(r.get('classification'),cl)]+=1
 out={'run_id':'B46-capex441-v2-20261107','read_only':True,'db_writes':0,'scope':{'source':'sessionB_capex441_rootcause_20261107.json','cells':len(src),'asserted_441':len(src)==441},'hypothesis_by_conclusion':{h:dict(v) for h,v in cross.items()},'crosswalk':{f'{a}->{b}':n for (a,b),n in xwalk.items()},'construction_168':{'count':len(construction),'types':dict(Counter(r['construction_type'] for r in construction)),'rows':construction,'dry_run':{'candidates':0,'db_writes':0}},'account_not_disclosed_112':{'count':len(unv),'rows':unv,'document_missing':sum(not r['document_paths'] for r in unv),'document_present':sum(bool(r['document_paths']) for r in unv)},'dart_013_128':{'count':len(dart013),'rows':dart013},'fx_basis_59':{'count':len(fx),'rows':fx,'status':'handoff to Session 1 v4'},'still_unknown_142':{'count':sum(unknown.values()),'top_causes':dict(unknown),'rows':[r for r in src if r['classification']=='still_unknown']},'tests':{'command':'venv/bin/python -m pytest -q tests/test_fin_truth.py tests/test_fin_truth_scope_fix.py','db_writes':0}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
