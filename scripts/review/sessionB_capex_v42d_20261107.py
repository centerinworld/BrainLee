"""B-42d: remove non-December issuers from v42c exception resubmission."""
import hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import fin_norm
ROOT=Path(__file__).resolve().parents[2]
def main():
    x=json.loads((ROOT/'research_outputs/sessionB_capex_v42c_20261107.json').read_text())
    keep=[];excluded=[];months={}
    for r in x['exceptions']:
        code=r['key'].split('|',1)[0]; m=fin_norm.fiscal_period.fiscal_month(code); months[code]=m
        assert m==12 or code=='093380', (code,m)
        if m==12: keep.append(r)
        else: excluded.append({'key':r['key'],'fiscal_month':m,'reason':'excluded_non_december'})
    assert len(keep)==11 and len(excluded)==4
    eh=hashlib.sha256(json.dumps(keep,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'run_id':'B42d-capex-20261107','read_only':True,'db_writes':0,'source_v42c':'sessionB_capex_v42c_20261107.json','live_key_filter':'financial_field_exception key (stock_code,year,quarter,report_type,field) was applied in v42c','fiscal_month_filter':'stock_collection_config via fiscal_period.fiscal_month; assert month==12 for retained rows','exceptions':keep,'excluded_non_december':excluded,'exception_hash':eh,'counts':{'input_v42c':len(x['exceptions']),'retained':len(keep),'excluded_non_december':len(excluded)},'db_writes':0}
    (ROOT/'research_outputs/sessionB_capex_v42d_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'retained':len(keep),'excluded':len(excluded),'exception_hash':eh},ensure_ascii=False))
if __name__=='__main__': main()
