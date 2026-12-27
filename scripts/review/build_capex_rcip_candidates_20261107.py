"""Build B-51 R-CIP candidates from fresh raw DART reads; read-only."""
import hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_rcip_v3_20261107 as v3

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'research_outputs/sessionB_capex_rcip_candidates_20261107.json'

def evidence(code,y,q,fs):
    rs=v3.fresh_rows(code,y,q,fs)
    paths=[]; accounts=[]; rcepts=[]
    for rows in rs:
        if not isinstance(rows,list): continue
        for r in rows:
            aid=str(r.get('account_id') or '')
            nm=str(r.get('account_nm') or '')
            if r.get('sj_div')=='CF' and ('PurchaseOf' in aid or '취득' in nm or '증가' in nm):
                accounts.append({'account_id':aid,'account_nm':nm,'amount':r.get('thstrm_amount')})
            if r.get('rcept_no'): rcepts.append(str(r['rcept_no']))
    # derive raw paths from the same v3 path resolver used for fresh reads
    for qq in ({0,3} if q==4 else {q,q-1} if q in (2,3) else {q}):
        try: paths.append(str(v3.v21.path(code,y,qq,fs)))
        except Exception: pass
    return sorted(set(paths)),sorted(set(rcepts)),accounts

def main():
    scan=json.loads((ROOT/'research_outputs/sessionB_capex_rcip_v4_20261107.json').read_text())
    a=[r for r in scan['details'] if r.get('classification')=='a_confirmed']
    c=connect_primary_db(readonly=True,timeout=900)
    candidates=[];db_state={'db_value_present':0,'db_null_row':0,'row_missing':0};excluded=[]
    for r in a:
        code,y,q,fs,field=r['key'];
        if str(code).startswith('9'):
            excluded.append({'key':r['key'],'reason':'foreign_9xxxx'});continue
        row=c.execute('SELECT id,capex,capex_q FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id',(code,y,q,fs)).fetchall()
        if len(row)!=1:
            db_state['row_missing']+=1; continue
        rid,cap,capq=row[0]; before=cap if field=='capex' else capq; db_state['db_value_present' if before is not None else 'db_null_row']+=1
        after=r.get('rcip'); fg=r.get('fg')
        if after is None or fg is None or after<=0: continue
        tol=max(2_000_000.0,abs(float(fg))*.005)
        if abs(float(after)-float(fg))>tol or abs(float(after)-float(fg))>=abs(float(before)-float(fg)) if before is not None else False:
            continue
        paths,rcepts,accounts=evidence(code,y,q,fs)
        candidates.append({'table':'cash_flow_data','row_id':int(rid),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'op':'UPDATE','before':before,'after':after,'fnguide_value':fg,'rcept_no':rcepts[0] if rcepts else None,'rcept_nos':rcepts,'account_ids':accounts,'source':'dart_capex_ppe_rcip','as_of':'2026-11-07','raw_paths':paths,'period_rule': 'Q4=annual-Q3 YTD (D-6)' if q==4 else ('YTD difference' if q in (2,3) else 'Q1 direct'),'db_basis':'current cash_flow_data','evidence_assert':bool(paths and accounts)} )
    c.close()
    ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'run_id':'B51-capex-rcip-candidates-20261107','read_only':True,'db_writes':0,'source_scan':'sessionB_capex_rcip_v4_20261107.json; R-CIP values are comparison inputs only and never copied from FnGuide','a_count':len(a),'db_state':db_state,'excluded':excluded,'candidate_count':len(candidates),'candidates':candidates,'summary':{'candidate_hash':ch,'r_cip_value_changed_count':0,'tol':'max(2,000,000 KRW, 0.5%)','row_missing_handoff':db_state['row_missing']},'fx_46':{'classification':'pending independent FX-method comparison','rows':46,'row_missing_handoff':13}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'candidate_count':len(candidates),'db_state':db_state,'candidate_hash':ch},ensure_ascii=False))
if __name__=='__main__': main()
