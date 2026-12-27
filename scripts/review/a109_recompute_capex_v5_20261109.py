"""A-109: read-only v5 CapEx option matrix."""
import gzip, json, sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import fin_truth
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'
def load(p):
    try:return json.loads(gzip.open(p,'rt',encoding='utf-8').read())
    except:return None
def path(code,y,q,fs): return ROOT.parent/'data_raw'/'dart_fnltt'/str(code)/f'{y}_{q}_{fs}.json.gz'
def calc(code,y,q,fs,opts):
    if q==0:
        r=load(path(code,y,0,fs)); return None if not r else val(fin_truth.select_cf_total(r,'capex',**opts))
    if q==1:
        r=load(path(code,y,1,fs)); return None if not r else val(fin_truth.select_capex_with_cip_period(r,None,quarter=1,**opts))
    if q in (2,3):
        cur,prev=load(path(code,y,q,fs)),load(path(code,y,q-1,fs));
        return None if not cur or not prev else val(fin_truth.select_capex_with_cip_period(cur,prev,quarter=q,**opts))
    ann,q3=load(path(code,y,0,fs)),load(path(code,y,3,fs));
    return None if not ann or not q3 else val(fin_truth.select_capex_with_cip_period(ann,q3,quarter=4,**opts))
def required(code,y,q,fs):
    qs=[0] if q==0 else [1] if q==1 else [q,q-1] if q in (2,3) else [0,3]
    return [path(code,y,z,fs) for z in qs]
def val(hit): return None if hit is None else float(hit.get('thstrm_amount'))
def close(a,b): return a is not None and b is not None and abs(a-b)<=max(2_000_000,abs(b)*.005)
def main():
    inp=json.loads((OUT/'kpi_residual_keys_v5_20261108.json').read_text()); keys=[x for x in inp['rows'] if x['area']=='CapEx']
    prior=json.loads((OUT/'sessionA_unverifiable_source_inconsistent_v5_20261108.json').read_text())
    sincon={tuple(r[k] for k in ('stock_code','year','quarter','report_type','field')) for r in prior['registration_targets']}
    c=connect_primary_db(readonly=True,timeout=900); db={tuple(str(r[0]) if i==0 else r[i] for i in range(7)):None for r in []}
    dbrows={ (str(r[0]),int(r[1]),int(r[2]),str(r[3]),'capex'):(r[4],r[5]) for r in c.execute("SELECT stock_code,year,quarter,report_type,capex,fnguide_value FROM cash_flow_data LEFT JOIN financial_field_verification USING(stock_code,year,quarter,report_type) WHERE field='capex'").fetchall() }
    c.close()
    opts={'OFF':dict(allow_cip_addon=False,allow_component_id_reclassification=False,allow_capitalized_borrowing_cost=False),'ON':dict(allow_cip_addon=True,allow_component_id_reclassification=True,allow_capitalized_borrowing_cost=True)}
    counts=Counter(); rows=[]
    for k in keys:
        key=(str(k['stock_code']),int(k['year']),int(k['quarter']),str(k['report_type']),'capex'); req=required(*key[:4]); p=req[0]; raw=load(p); vals={}
        for name,o in opts.items(): vals[name]=calc(key[0],key[1],key[2],key[3],o)
        dbv,fg=dbrows.get(key,(k.get('db_value'),k.get('fnguide_value'))); cls='raw_missing' if any(not z.exists() for z in req) else None
        if cls is None and close(vals['ON'],fg): cls='rule_resolved_fill' if dbv is None else ('rule_resolved_correction' if abs(float(dbv)-vals['ON'])>1 else 'rule_resolved_db_match')
        elif cls is None and key in sincon: cls='source_inconsistent_confirmed'
        elif cls is None: cls='other_existing_hold'
        counts[cls]+=1
        rows.append({'key':list(key),'raw_paths':[str(z) for z in req],'raw_present':cls!='raw_missing','off_value':vals['OFF'],'on_value':vals['ON'],'db_value':dbv,'fnguide_value':fg,'classification':cls,'source_inconsistent_prior':key in sincon})
    assert sum(counts.values())==len(keys)==156
    prior_by={tuple(r[k] for k in ('stock_code','year','quarter','report_type','field')):r for r in prior['registration_targets']}
    reg=[prior_by[tuple(r['key'])] for r in rows if r['classification']=='source_inconsistent_confirmed' and tuple(r['key']) in prior_by]
    rh=__import__('hashlib').sha256(json.dumps(reg,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    out={'read_only':True,'db_writes':0,'basis_file':'research_outputs/kpi_residual_keys_v5_20261108.json','basis_key_sha256':inp['key_sha256'],'scope_count':len(keys),'option_definitions':opts,'classification_counts':dict(counts),'sum_assert':sum(counts.values())==156,'rows':rows,'registration':{'source_inconsistent_count':len(reg),'registration_required_after_recompute':True,'registration_targets':reg,'registration_hash':rh}}
    (OUT/'sessionA_capex_rule_on_v5_20261109.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    (OUT/'sessionA_unverifiable_source_inconsistent_v2_20261109.json').write_text(json.dumps({'read_only':True,'db_writes':0,'basis_file':out['basis_file'],'basis_key_sha256':out['basis_key_sha256'],'registration_targets':reg,'registration_hash':rh},ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'classification_counts':dict(counts),'sum_assert':True,'registration_hash':rh},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
