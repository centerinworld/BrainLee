#!/usr/bin/env python3
import csv,gzip,json,subprocess,sys
from collections import Counter
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; RAW=ROOT.parent/'data_raw'/'dart_fnltt'; sys.path.insert(0,str(ROOT)); sys.path.insert(0,str(ROOT/'scripts/review'))
from db_compat import connect_primary_db
from convert_foreign_currency_20261003 import rates,end
BASE={'operating_cf':'CashFlowsFromUsedInOperatingActivities','investing_cf':'CashFlowsFromUsedInInvestingActivities','financing_cf':'CashFlowsFromUsedInFinancingActivities'}
def getraw(code,y,q,fs,base):
 p=RAW/code/f'{y}_{q}_{fs}.json.gz'
 if not p.exists(): return {'missing_file':str(p)}
 rows=json.loads(gzip.decompress(p.read_bytes()))
 for want in (base+'ContinuingOperations',base):
  for x in rows:
   if x.get('account_id')=='ifrs-full_'+want and x.get('thstrm_amount') not in ('',None): return {'raw':float(x['thstrm_amount']),'currency':x.get('currency'),'account_id':x.get('account_id'),'file':str(p)}
 return {'missing_account':True,'account_list':[{'account_id':x.get('account_id'),'account_nm':x.get('account_nm')} for x in rows if x.get('account_id')], 'file':str(p)}
def main():
 conn=connect_primary_db(timeout=120,readonly=True); fx=rates(); old=json.load(open(ROOT/'research_outputs/fx_cashflow_batch_dryrun_20261026.json'))['plan']; ids=sorted({int(x['id']) for x in old}); rows=[]
 for i in ids:
  r=conn.execute('select * from cash_flow_data where id=?',(i,)).fetchone();
  if r is None: continue
  d=dict(r._mapping) if hasattr(r,'_mapping') else dict(zip(r.keys(),r)); rows.append(d)
 dup=Counter((str(r['stock_code']),int(r['year']),r['report_type']) for r in rows if bool(r.get('is_annual')) or r.get('quarter') in (0,None,4))
 out=[]; targets=[]
 for r in rows:
  q=int(r.get('quarter') or 0); annual=bool(r.get('is_annual')) or q==0; kind='annual' if annual else ('derived_q4' if r.get('value_type')=='derived_q4' else ('cumulative' if r.get('value_type')=='cumulative' else str(r.get('value_type')))); duplicate=dup[(str(r['stock_code']),int(r['year']),r['report_type'])]>1 and annual
  for field,base in BASE.items():
   cur=getraw(str(r['stock_code']),int(r['year']),0 if annual or q==4 else q,r['report_type'] or 'CFS',base)
   prev=getraw(str(r['stock_code']),int(r['year']),3,r['report_type'] or 'CFS',base) if (kind=='derived_q4' or q==4) else (getraw(str(r['stock_code']),int(r['year']),q-1,r['report_type'] or 'CFS',base) if q in (2,3) else None)
   if 'raw' not in cur or cur.get('currency') in (None,'KRW') or cur.get('currency') not in fx: result={'status':'계산 불가','missing':cur}
   else:
    curc=cur['currency']; key='JPY100' if curc=='JPY' else curc; div=100 if curc=='JPY' else 1; ec=end(fx[key],int(r['year']),4 if annual or q==4 else q); ep=end(fx[key],int(r['year']),3) if prev and 'raw' in prev else None; annual_krw=cur['raw']*ec/div
    expected=annual_krw if annual else (annual_krw-(prev['raw']*ep/div) if kind=='derived_q4' and ep else (cur['raw']*ec/div if kind=='cumulative' else None)); db=r.get(field); diff=None if db is None or expected is None else float(db)-expected; result={'status':'중복 행' if duplicate else ('일치' if diff is not None and abs(diff)<=2000000 else ('미환산' if abs(float(db or 0)-cur['raw'])<1 else '기타 불일치')),'currency':curc,'raw_cumulative':cur['raw'],'expected':expected,'db_value':db,'diff':diff,'raw_file':cur.get('file'),'rate_current':ec,'rate_previous':ep}
   item={'id':r['id'],'stock_code':r['stock_code'],'year':r['year'],'quarter':r['quarter'],'report_type':r['report_type'],'is_annual':r['is_annual'],'value_type':r['value_type'],'row_kind':kind,'duplicate_annual':duplicate,'field':field,**result}; out.append(item)
   if item.get('status') in ('미환산','기타 불일치') and not duplicate and item.get('expected') is not None: targets.append(item)
 meta={'executed_at':datetime.now().astimezone().isoformat(timespec='seconds'),'git_commit':subprocess.check_output(['git','rev-parse','--short=7','HEAD'],cwd=ROOT,text=True).strip(),'git_dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()),'db_write':False,'source_plan_rows':len(rows),'cell_count':len(out),'duplicate_annual_rows':sum(v for v in dup.values() if v>1)}
 obj={'metadata':meta,'summary':{'row_kind':Counter(x['row_kind'] for x in out),'status':Counter(x['status'] for x in out),'targets':len(targets),'years':Counter(str(x['year']) for x in targets)},'rows':out,'targets':targets}
 (ROOT/'research_outputs/fx_cashflow_batch_reclassified_20261026.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=dict)); print(json.dumps({'metadata':meta,'summary':obj['summary']},ensure_ascii=False,default=dict))
if __name__=='__main__': main()
