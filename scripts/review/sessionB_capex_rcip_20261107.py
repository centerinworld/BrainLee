"""B-47 read-only R-CIP analysis and DART_013 correction."""
import gzip,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'research_outputs/sessionB_capex_rcip_20261107.json'
def num(v):
    try:return abs(float(str(v).replace(',','')))
    except:return None
def close(a,b):return a is not None and b is not None and abs(float(a)-float(b))<=2_000_000
def fresh(code,y,q,fs):
    if q==1:
        x=v21.m(code,y,q,fs);return {'value':x['value'],'sources':[x]}
    if q in (2,3):
        a,b=v21.m(code,y,q,fs),v21.m(code,y,q-1,fs);return {'value':a['value']-b['value'] if a['value'] is not None and b['value'] is not None else None,'sources':[a,b]}
    return v21.dart(code,y,q,fs)
def cip_amounts(sources):
    vals=[]
    for s in sources or []:
        p=s.get('path');total=0
        if not p:vals.append(None);continue
        try:rows=json.loads(gzip.decompress(Path(p).read_bytes()))
        except:vals.append(None);continue
        for r in rows:
            nm=(r.get('account_nm') or '').replace(' ','');aid=str(r.get('account_id') or '')
            if r.get('sj_div')=='CF' and ('PurchaseOfConstructionInProgress' in aid or '건설중인자산의취득' in nm or '건설중인자산의증가' in nm) and '처분' not in nm:
                total += num(r.get('thstrm_amount')) or 0
        vals.append(total)
    return vals
def rc_value(code,y,q,fs):
    try:d=fresh(code,y,q,fs)
    except Exception as e:return {'value':None,'sources':[{'reason':'RAW_PARSE_OR_SHAPE:'+type(e).__name__}]},None,[]
    vals=cip_amounts(d.get('sources'));add=None
    if q==1:add=vals[0] if vals else None
    elif q in (2,3) and len(vals)>=2 and vals[0] is not None and vals[1] is not None:add=vals[0]-vals[1]
    elif q==4 and len(vals)>=3 and vals[0] is not None and vals[-1] is not None:add=vals[0]-vals[-1]
    return d,None if d.get('value') is None or add is None else d['value']+add,vals
def main():
    v=json.load(open(ROOT/'research_outputs/sessionB_capex441_rootcause_20261107.json'));assert v['input_count']==441
    c=connect_primary_db(readonly=True,timeout=900);fixed={tuple(r) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_baseline where baseline_id='B20261009' and field='capex'").fetchall()};ex={tuple(r) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where field in ('capex','capex_q')").fetchall()};allk=c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,status from financial_field_verification where field='capex'").fetchall();c.close()
    def one(code,y,q,fs,db,fg,scope):
        d,rv,vals=rc_value(str(code),int(y),int(q),str(fs));raw=d.get('value');is013=any('013' in str(s.get('reason','')) for s in d.get('sources',[]));cl='DART_013' if is013 and raw is None else ('resolved' if close(db,fg) else 'candidate_if_rcip' if rv is not None and close(rv,fg) and db!=rv else 'still_unresolved');return {'key':[str(code),int(y),int(q),str(fs),'capex'],'scope':scope,'db':db,'fg':fg,'raw':raw,'rcip_value':rv,'cip_source_values':vals,'classification':cl,'sources':d.get('sources',[])}
    rows441=[one(r['key'][0],r['key'][1],r['key'][2],r['key'][3],r['db_value'],r['fnguide_value'],'441') for r in v['rows']];full=[];confirmed_changes=[]
    for r in allk:
        key=(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4]))
        if key not in fixed and key not in ex:full.append(one(r[0],r[1],r[2],r[3],r[5],r[6],'full'))
        elif key in fixed and str(r[7]).startswith('확정'):
            z=one(r[0],r[1],r[2],r[3],r[5],r[6],'confirmed');
            if z['raw']!=z['rcip_value']: confirmed_changes.append(z)
    rc=Counter(x['classification'] for x in rows441);fc=Counter(x['classification'] for x in full)
    out={'run_id':'B47-capex-rcip-20261107','read_only':True,'db_writes':0,'cip_whitelist_candidate':['PurchaseOfConstructionInProgress','건설중인자산의 취득','건설중인자산의 증가'],'scope_441':{'count':len(rows441),'counts':dict(rc),'rows':rows441,'assert_sum':sum(rc.values())==441},'full_ledger_residual':{'count':len(full),'counts':dict(fc),'d_value_changes':sum(1 for x in full if x['raw']!=x['rcip_value']),'rows':full},'confirmed_regressions':{'count':len(confirmed_changes),'rows':confirmed_changes},'dry_run':{'planned_cells':sum(1 for x in rows441 if x['classification']=='candidate_if_rcip'),'db_writes':0,'rollback':True}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
