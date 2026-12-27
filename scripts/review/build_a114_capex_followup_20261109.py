"""A-114 read-only CapEx evidence and six-cell fix plan."""
import json,hashlib,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'research_outputs'
KEEP={('005860',2023,0,'CFS','capex'),('010960',2023,0,'CFS','capex'),('020400',2025,0,'OFS','capex'),('065650',2023,0,'OFS','capex'),('049630',2025,4,'CFS','capex'),('068290',2025,0,'OFS','capex')}
def main():
 d=json.load(open(OUT/'sessionA_source_inconsistent_reaudit_20261109.json')); rows=[]; cand=[]
 for r in d['rows']:
  k=tuple(r['key'])
  if k==('049630',2025,3,'CFS','capex'):
   q3={'key':r['key'],'classification':'SOURCE_INCONSISTENT','reason':'반기 누계보다 3분기 누계가 감소','periods':r['periods'],'calculation':r['calculation'],'db':r['db'],'fnguide':r['fnguide']};
   (OUT/'sessionA_049630_q3_source_inconsistent_20261109.json').write_text(json.dumps({'read_only':True,'db_writes':0,'row':q3,'correction_filing_check':{'endpoint':'DART list.json','result':'재확인 필요'}},ensure_ascii=False,indent=2)+'\n')
  if k not in KEEP: continue
  rows.append(r); db=r['db']; q=int(r['key'][2]); field='capex' if q==0 else 'capex_q'; before=db['capex'] if q==0 else db['capex_q']; after=r['calculation']['value']; evidence={'raw_periods':r['periods'],'operating_options':'R-CIP/R-ID/R-CAPINT ON','account_rows':[z for p in r['periods'].values() for z in p['rows']],'fnguide_value':r['fnguide']['value'] if r['fnguide'] else None,'fnguide_diff':None if not r['fnguide'] else abs(float(after)-float(r['fnguide']['value']))}
  cand.append({'row_id':db['row_id'],'table':'cash_flow_data','field':field,'op':'UPDATE','stock_code':r['key'][0],'year':r['key'][1],'quarter':q,'report_type':r['key'][3],'before':before,'after':after,'source':'dart_raw_capex_operating_options_20261109','as_of':'2026-11-09','rcept_no':next((z['rcept_no'] for p in r['periods'].values() for z in p['rows'] if z.get('rcept_no')),None),'evidence':evidence,'fnguide_classification':'confirmable' if evidence['fnguide_diff'] is not None and evidence['fnguide_diff']<=max(2_000_000,abs(float(evidence['fnguide_value']))*.005) else 'FNGUIDE_DEFINITION_DIFFERENCE'})
 h=hashlib.sha256(json.dumps(cand,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 doc={'read_only':True,'db_writes':0,'candidates':cand,'summary':{'candidate_hash':h,'candidate_count':len(cand)},'candidate_hash':h,'source_inconsistent_q3':'research_outputs/sessionA_049630_q3_source_inconsistent_20261109.json'}
 (OUT/'sessionA_capex_annual_fix_20261109.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'candidate_count':len(cand),'candidate_hash':h,'fnguide_classification':{x['fnguide_classification']:sum(y['fnguide_classification']==x['fnguide_classification'] for y in cand) for x in cand}},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
