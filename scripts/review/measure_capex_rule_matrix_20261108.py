import gzip,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
import fin_truth
from scripts.review import sessionB_capex_v21_20261106 as v21
ROOT=Path(__file__).resolve().parents[2]

def load(p):
    try:return json.loads(gzip.decompress(Path(p).read_bytes()))
    except:return None
def rows(code,y,q,fs):
    if q==0:return [load(v21.path(code,y,0,fs))]
    if q==1:return [load(v21.path(code,y,1,fs))]
    if q in (2,3):return [load(v21.path(code,y,q,fs)),load(v21.path(code,y,q-1,fs))]
    return [load(v21.path(code,y,0,fs)),load(v21.path(code,y,3,fs))]
def calc(code,y,q,fs,opts):
    rs=[x for x in rows(code,y,q,fs) if isinstance(x,list)]
    if not rs:return None
    if q==0:return fin_truth.select_cf_total(rs[0],'capex',**opts)
    if q==1:return fin_truth.select_capex_with_cip_period(rs[0],None,quarter=1,**opts)
    if len(rs)<2:return None
    return fin_truth.select_capex_with_cip_period(rs[0],rs[1],quarter=q,**opts)
def close(a,b):return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def main():
    c=connect_primary_db(readonly=True,timeout=900)
    rows_db=c.execute("select stock_code,year,quarter,report_type,db_value,fnguide_value,status from financial_field_verification where field='capex'").fetchall();c.close()
    configs={
      'R-ID':dict(allow_cip_addon=False,allow_component_id_reclassification=True,allow_capitalized_borrowing_cost=False),
      'R-CAPINT':dict(allow_cip_addon=False,allow_component_id_reclassification=False,allow_capitalized_borrowing_cost=True),
      'R-CIP-narrow':dict(allow_cip_addon=True,allow_component_id_reclassification=False,allow_capitalized_borrowing_cost=False),
      'all':dict(allow_cip_addon=True,allow_component_id_reclassification=True,allow_capitalized_borrowing_cost=True),
    }
    out={'read_only':True,'db_writes':0,'none_is_invariant':True,'configs':{},'regression_samples':{}}
    for name,opts in configs.items():
        cnt=Counter(); samples=[]
        for code,y,q,fs,db,fg,status in rows_db:
            old_ok=str(status or '').startswith('확정'); hit=calc(str(code),int(y),int(q),str(fs),opts); val=None if hit is None else float(hit.get('thstrm_amount'))
            if old_ok and val is None: cls='c_confirmed_maintained_none'
            elif old_ok and not close(val,fg): cls='d_regression'
            elif (not old_ok) and close(val,fg): cls='a_confirmed'
            elif old_ok: cls='c_confirmed_maintained'
            else: cls='b_unresolved'
            cnt[cls]+=1
            if cls=='d_regression' and len(samples)<10:
                samples.append({'key':[str(code),int(y),int(q),str(fs)],'db':db,'fnguide':fg,'calculated':val,'raw_paths':[str(v21.path(str(code),int(y),int(q),str(fs)))]})
        out['configs'][name]=dict(cnt);out['regression_samples'][name]=samples
    (ROOT/'research_outputs/sessionB_capex_rule_matrix_20261108.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(out['configs'],ensure_ascii=False))
if __name__=='__main__':main()
