#!/usr/bin/env python3
"""Read-only direct-DART audit of OFS Q4 and annual income-statement cells."""
import gzip, json, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm, fiscal_period

FIELDS=('revenue','operating_profit','net_income'); IDS={'revenue':('ifrs-full_Revenue','ifrs_Revenue'),'operating_profit':('ifrs-full_OperatingIncomeLoss','ifrs_OperatingIncomeLoss'),'net_income':('ifrs-full_ProfitLoss','ifrs_ProfitLoss')}
TOL=2_000_000.0
def path(code,y,q,fs):
    by,bq=fin_norm.dart_key_for_fiscal(str(code),int(y),int(q)); return ROOT.parent/'data_raw'/'dart_fnltt'/str(code)/f'{by}_{bq}_{fs}.json.gz'
def load(p):
    if not p.exists(): return []
    with gzip.open(p,'rt',encoding='utf-8') as f: return json.load(f)
def pick(doc,field):
    hits=[r for r in doc if r.get('account_id') in IDS[field] and r.get('sj_div') in ('IS','CIS')]
    return hits[0] if hits else None
def num(x):
    try: return float(str(x).replace(',',''))
    except: return None
def annual_evidence(code,y,f):
    curp=path(code,y,0,'OFS'); cur=pick(load(curp),f); nxtp=path(code,y+1,0,'OFS'); nxt=pick(load(nxtp),f)
    # 2023+ and 2016-2022 both use next-year frmtrm when available.
    src=nxt if nxt and num(nxt.get('frmtrm_amount')) is not None else cur
    col='frmtrm_amount' if src is nxt else 'thstrm_amount'
    return (num(src.get(col)) if src else None, src, str(nxtp if src is nxt else curp), col, cur, nxt)
def main():
    c=connect_primary_db(readonly=True,timeout=900); rows=[]; candidates=[]; stats=Counter(); fg={}
    for x in c.execute("SELECT stock_code,year,quarter,report_type,field,db_value,fnguide_value,naver_value,status FROM financial_field_verification WHERE field IN ('revenue','operating_profit','net_income')").fetchall(): fg[(str(x[0]),int(x[1]),int(x[2]),str(x[3]),str(x[4]))]=x[5:]
    q4=c.execute("SELECT id,stock_code,year,revenue,operating_profit,net_income FROM financial_data WHERE report_type='OFS' AND quarter=4 AND is_annual=false ORDER BY stock_code,year,id").fetchall()
    for rid,code,y,*vals in q4:
        code=str(code); y=int(y)
        if code.startswith('9') or y>2026 or fiscal_period.fiscal_month(code)!=12: continue
        annual=c.execute("SELECT id,revenue,operating_profit,net_income FROM financial_data WHERE stock_code=%s AND year=%s AND report_type='OFS' AND quarter=0 AND is_annual=true ORDER BY id DESC LIMIT 1",(code,y)).fetchone()
        q3docs=load(path(code,y,3,'OFS')); q3={f:pick(q3docs,f) for f in FIELDS}
        for f,q4v in zip(FIELDS,vals):
            av,ar,ap,acol,cur,nxt=annual_evidence(code,y,f); q3v=num(q3[f].get('thstrm_add_amount')) if q3[f] else None
            expected=None if av is None or q3v is None else av-q3v; annual_db=annual[1+FIELDS.index(f)] if annual else None
            cat='UNAVAILABLE'
            if expected is not None and q4v is not None and abs(float(q4v)-expected)<=TOL and annual_db is not None and abs(float(annual_db)-av)<=TOL: cat='MATCH'
            elif expected is not None:
                q4_ok=q4v is not None and abs(float(q4v)-expected)<=TOL; an_ok=annual_db is not None and abs(float(annual_db)-av)<=TOL
                cat='ANNUAL_OK_Q4_ERROR' if an_ok and not q4_ok else 'Q4_OK_ANNUAL_ERROR' if q4_ok and not an_ok else 'BOTH_MISMATCH'
            stats[cat]+=1
            if cat!='MATCH':
                g=fg.get((code,y,4,'OFS',f),(None,None,None,None)); fgval=g[1]
                cand_q4=(expected is not None and fgval is not None and abs(float(expected)-float(fgval))<=TOL and q4v is not None and abs(float(q4v)-float(expected))>TOL)
                cand_an=(av is not None and fgval is not None and abs(float(av)-float(fgval))<=TOL and annual_db is not None and abs(float(annual_db)-float(av))>TOL)
                rows.append({'table':'financial_data','q4_row_id':rid,'annual_row_id':annual[0] if annual else None,'stock_code':code,'year':y,'field':f,'q4_db':q4v,'annual_db':annual_db,'annual_thstrm':num(cur.get('thstrm_amount')) if cur else None,'annual_frmtrm':num(cur.get('frmtrm_amount')) if cur else None,'annual_policy':av,'q3_thstrm_add':q3v,'q4_policy':expected,'annual_source_file':ap,'annual_column':acol,'annual_rcept_no':ar.get('rcept_no') if ar else None,'q3_source_file':str(path(code,y,3,'OFS')),'q3_rcept_no':q3[f].get('rcept_no') if q3[f] else None,'fnguide_value':fgval,'naver_value':g[2],'kpi_status':g[3],'category':cat,'candidate':cand_q4 or cand_an})
                if cand_q4:
                    candidates.append({'row_id':int(rid),'table':'financial_data','field':f,'op':'UPDATE','before':q4v,'after':expected,'source':'dart_raw; q4_d6','as_of':'2026-11-07','rcept_no':q3[f].get('rcept_no'),'account_id':q3[f].get('account_id'),'formula':'annual_policy - Q3 thstrm_add_amount'})
                if cand_an and annual:
                    candidates.append({'row_id':int(annual[0]),'table':'financial_data','field':f,'op':'UPDATE','before':annual_db,'after':av,'source':'dart_raw; annual_policy','as_of':'2026-11-07','rcept_no':ar.get('rcept_no'),'account_id':ar.get('account_id'),'formula':acol})
    import hashlib
    ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'artifact':'ofs_q4_annual_audit_20261107','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'rule':'Q4=annual policy value - Q3 thstrm_add_amount; annual=next-year frmtrm else thstrm','tolerance':TOL,'status_counts':dict(stats),'mismatch_rows':rows,'candidates':candidates,'summary':{'candidate_hash':ch,'planned_cells':len(candidates)},'candidate_count':len(candidates),'dry_run':{'executed':False,'reason':'Candidate list created; apply dry-run follows.'}}
    p=ROOT/'research_outputs/ofs_q4_annual_audit_20261107.json'; p.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n'); print(json.dumps({'output':str(p),'status_counts':dict(stats),'mismatch_rows':len(rows),'candidate_count':0,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
