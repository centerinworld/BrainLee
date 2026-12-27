"""B-32b: same-gold-set legacy/new CapEx extractor comparison, read-only."""
import json, random, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
import fin_truth
from scripts.review.sessionB_capex_extractor_calibration_20261106 import harness_dart, close
OUT=ROOT/'research_outputs/sessionB_capex_v32b_20261107.json'

def legacy_select(rows, field, amount_col='thstrm_amount'):
    if field != 'capex': return fin_truth.select_cf_total(rows,field,amount_col)
    ids=('ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivitiesContinuingOperations','ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities')
    for aid in ids:
        for r in rows:
            if r.get('account_id')==aid and r.get(amount_col) not in (None,''):
                z=dict(r); z[amount_col]=abs(float(str(r[amount_col]).replace(',',''))); return z
    for r in rows:
        n=(r.get('account_nm') or '').replace(' ','')
        if n=='유형자산의취득' and r.get(amount_col) not in (None,''):
            z=dict(r); z[amount_col]=abs(float(str(r[amount_col]).replace(',',''))); return z
    return None

def measure(gold, selector):
    old=fin_truth.select_cf_total
    fin_truth.select_cf_total=selector
    try:
        out=[]
        for x in gold:
            d=harness_dart(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']))
            out.append({**x,'raw':d.get('value'),'match':close(d.get('value'),x['db_value']) and close(d.get('value'),x['fnguide_value']),'sources':d.get('sources',[])})
        return out
    finally: fin_truth.select_cf_total=old

def main():
    c=connect_primary_db(readonly=True,timeout=900)
    gold=[dict(r) for r in c.execute("select stock_code,year,quarter,report_type,db_value,fnguide_value from financial_field_verification where field='capex' and status='확정(2소스)'").fetchall()]; c.close()
    random.Random(20261106).shuffle(gold); half=len(gold)//2
    legacy=measure(gold,legacy_select); new=measure(gold,fin_truth.select_cf_total)
    def stats(rows):
        def bucket(items):
            n=len(items); m=sum(r['match'] for r in items)
            return {'n':n,'match':m,'rate_pct':round(100*m/n,4) if n else 0}
        return {'n':len(rows),'match':sum(r['match'] for r in rows),'rate_pct':round(100*sum(r['match'] for r in rows)/len(rows),4),'by_year':{str(y):bucket([r for r in rows if r['year']==y]) for y in sorted({r['year'] for r in rows})},'by_quarter':{str(q):bucket([r for r in rows if r['quarter']==q]) for q in sorted({r['quarter'] for r in rows})},'by_fs':{fs:bucket([r for r in rows if r['report_type']==fs]) for fs in ('CFS','OFS')}}
    changes=[]; regress=[]; improve=[]
    for a,b in zip(legacy,new):
        if a['match']!=b['match']:
            z={'stock_code':a['stock_code'],'year':a['year'],'quarter':a['quarter'],'report_type':a['report_type'],'db':a['db_value'],'fg':a['fnguide_value'],'legacy':a['raw'],'new':b['raw'],'sources':b['sources']}; changes.append(z); (regress if a['match'] else improve).append(z)
    val0=legacy[half:]; val1=new[half:]; tr0=legacy[:half]; tr1=new[:half]
    acceptance=stats(val1)['rate_pct']>=stats(val0)['rate_pct'] and abs(stats(tr1)['rate_pct']-stats(val1)['rate_pct'])<=1 and len(regress)<=len(improve)*.1
    candidates=[]; exceptions=[]
    if acceptance:
        for r in json.load(open(ROOT/'research_outputs/sessionB_capex_v31_20261107.json'))['rows']:
            if r.get('classification')!='hold_source_disagree': continue
            dv=r.get('dart_value'); db=r.get('db_value'); fg=r.get('fnguide_value'); code=str(r.get('stock_code'))
            if code.startswith('9') or dv is None or fg is None or float(dv)<=0 or db==dv or abs(float(dv)-float(fg))>2_000_000: continue
            candidates.append({'table':'cash_flow_data','row_id':r.get('row_id'),'field':r.get('field'),'op':'UPDATE','before':db,'after':dv,'fnguide_value':fg,'rcept_nos':r.get('rcept_nos'),'account_ids':r.get('account_ids'),'source':'dart_capex_ppe','as_of':r.get('as_of')})
            
    out={'run_id':'B32b-capex-20261107','read_only':True,'db_writes':0,'seed':20261106,'gold_count':len(gold),'raw_available':sum(r['raw'] is not None for r in new),'legacy':stats(legacy),'new':stats(new),'legacy_train':stats(tr0),'new_train':stats(tr1),'legacy_validation':stats(val0),'new_validation':stats(val1),'validation_change_pp':round(stats(val1)['rate_pct']-stats(val0)['rate_pct'],4),'train_validation_gap_new_pp':round(stats(tr1)['rate_pct']-stats(val1)['rate_pct'],4),'regression_count':len(regress),'improvement_count':len(improve),'regression_samples':regress[:10],'regression_account_lists':[r.get('sources',[]) for r in regress[:10]],'v31_reclassification':'accepted by same-set gates' if acceptance else 'blocked','candidates':candidates,'exceptions':exceptions,'dry_run':{'planned_cells':len(candidates),'db_writes':0,'rollback':True,'not_executed':'apply_cell_fixes approval input not executed in this read-only turn'},'acceptance':acceptance}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({k:out[k] for k in ('gold_count','legacy_validation','new_validation','regression_count','improvement_count','acceptance')},ensure_ascii=False))
if __name__=='__main__': main()
