"""B-42c: filter exception rows against the live DB key set, read-only."""
import hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review.apply_cell_fixes import candidate_hash
ROOT=Path(__file__).resolve().parents[2]
def main():
    v42=json.loads((ROOT/'research_outputs/sessionB_capex_v42_20261107.json').read_text())
    v42b=json.loads((ROOT/'research_outputs/sessionB_capex_v42b_20261107.json').read_text())
    c=connect_primary_db(readonly=True,timeout=900)
    present={tuple(r) for r in c.execute('select stock_code,year,quarter,report_type,field from financial_field_exception')}
    c.close()
    existing=[];new=[]
    for r in v42['exceptions']:
        k=(str(r['key']).split('|')[0],int(str(r['key']).split('|')[1]),int(str(r['key']).split('|')[2]),str(r['key']).split('|')[3],str(r['key']).split('|')[4])
        (existing if k in present else new).append(r)
    assert len(existing)==68, len(existing)
    assert len(new)==15, len(new)
    eh=hashlib.sha256(json.dumps(new,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    ch=candidate_hash(v42b['candidates'])
    out={'run_id':'B42c-capex-20261107','read_only':True,'db_writes':0,'source_v42':'sessionB_capex_v42_20261107.json','live_exception_key_query':'select stock_code,year,quarter,report_type,field from financial_field_exception','live_key_assert':{'input':83,'already_registered':len(existing),'new':len(new),'asserted':True},'existing_excluded':existing,'exceptions':new,'exception_hash':eh,'candidates':v42b['candidates'],'candidate_hash':ch,'candidate_hash_method':'apply_cell_fixes.candidate_hash(v42b candidates)','residual_exclusion_check':'B-40b excluded prior artifacts; this run confirms exception dedup uses live DB keys, while ledger row eligibility is queried live','dry_run':{'db_writes':0,'not_run':'exception registration requires approval'}}
    (ROOT/'research_outputs/sessionB_capex_v42c_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'already_registered':len(existing),'new':len(new),'exception_hash':eh,'candidate_hash':ch},ensure_ascii=False))
if __name__=='__main__': main()
