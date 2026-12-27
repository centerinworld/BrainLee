"""Direct DART raw-file evidence pass. Read-only; no fin_norm values."""
import gzip,json,sys,hashlib
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

INP=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json'
OUT=ROOT/'research_outputs/sessionA_isbs_v5_20261106.json'
QUEUE=ROOT/'research_outputs/dart_fetch_queue_isbs_20261107.json'
RAW=ROOT.parent/'data_raw'/'dart_fnltt'
ACCTS={'revenue':['ifrs-full_Revenue'],'operating_profit':['dart_OperatingIncomeLoss','ifrs-full_OperatingIncomeLoss'],
 'net_income':['ifrs-full_ProfitLossAttributableToOwnersOfParent','ifrs-full_ProfitLoss'],
 'total_assets':['ifrs-full_Assets'],'total_liabilities':['ifrs-full_Liabilities'],'total_equity':['ifrs-full_Equity']}

def num(v):
    try:return None if v in (None,'','-') else float(str(v).replace(',',''))
    except:return None
def near(a,b,tol=2_000_000):
    return a is not None and b is not None and abs(float(a)-float(b))<=tol
def load(code,year,reprt,fs):
    p=RAW/str(code)/f'{year}_{reprt}_{fs}.json.gz'
    if not p.exists(): return None,str(p)
    try:return json.loads(gzip.decompress(p.read_bytes())),str(p)
    except Exception:return None,str(p)
def vals(rows,field):
    if not rows:return []
    ids=ACCTS[field]; out=[]
    for r in rows:
        if r.get('account_id') in ids and r.get('sj_div') in ('IS','CIS','BS'):
            for col in ('thstrm_amount','thstrm_q_amount','thstrm_add_amount'):
                v=num(r.get(col))
                if v is not None: out.append({'value':v,'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'column':col,'rcept_no':r.get('rcept_no'),'report_code':r.get('reprt_code') or r.get('report_code')})
    return out
def raw_evidence(code,y,q,fs,field):
    # q=4 uses D-6: annual report minus Q3 cumulative for IS; annual for BS.
    ar,ap=load(code,y,0,fs); qr,qp=load(code,y,3,fs) if q==4 else (None,None)
    av=vals(ar,field); qv=vals(qr,field)
    if q==4 and field in ('revenue','operating_profit','net_income') and av and qv:
        # Match by account id and use thstrm_amount first.
        out=[]
        for a in av:
            b=next((z for z in qv if z['account_id']==a['account_id']),None)
            if b: out.append(dict(a,value=a['value']-b['value'],source_files=[ap,qp],period_basis='D-6'))
        return out, [ap,qp]
    return av, [ap]
def main():
    doc=json.loads(INP.read_text()); keys=doc['areas']['손익·재무상태']['keys']; c=connect_primary_db(readonly=True)
    rows=[]; q=[]; counts=Counter()
    for x in keys:
        code=str(x['stock_code']); y=int(x['year']); qtr=int(x['quarter']); fs=x['report_type']; f=x['field']; ev,paths=raw_evidence(code,y,qtr,fs,f)
        db=x.get('db_value'); fg=x.get('fnguide_value'); nv=x.get('naver_value')
        parent=[e for e in ev if e['account_id']=='ifrs-full_ProfitLossAttributableToOwnersOfParent']; total=[e for e in ev if e['account_id']=='ifrs-full_ProfitLoss']
        raw_match=next((e for e in ev if e['value'] is not None and abs(float(e['value'])-float(db or 0))<=2_000_000),None)
        ext_raw=next((e for e in ev if (fg is not None and abs(float(e['value'])-float(fg))<=2_000_000) or (nv is not None and abs(float(e['value'])-float(nv))<=2_000_000)),None)
        ext_match=next((e for e in ev if (fg is not None and abs(float(e['value'])-float(fg))<=2_000_000) or (nv is not None and abs(float(e['value'])-float(nv))<=2_000_000)),None)
        nv_fg=(nv is not None and fg is not None and abs(float(nv)-float(fg))<=2_000_000)
        if not ev:
            reason='UNEXPLAINED'; detail='RAW_MISSING'; q.append({'stock_code':code,'year':y,'quarter':qtr,'report_type':fs,'field':f,'raw_paths':paths,'reason':'RAW_MISSING'})
        elif raw_match and f=='net_income' and parent and total and abs(float(parent[0]['value'])-float(total[0]['value']))>2_000_000:
            db_parent=abs(float(db)-float(parent[0]['value']))<=2_000_000
            db_total=abs(float(db)-float(total[0]['value']))<=2_000_000
            ext_parent=(fg is not None and abs(float(fg)-float(parent[0]['value']))<=2_000_000) or (nv is not None and abs(float(nv)-float(parent[0]['value']))<=2_000_000)
            ext_total=(fg is not None and abs(float(fg)-float(total[0]['value']))<=2_000_000) or (nv is not None and abs(float(nv)-float(total[0]['value']))<=2_000_000)
            if (db_parent and ext_total) or (db_total and ext_parent):
                reason='NI_SCOPE'; detail='DB와 외부값이 각각 지배주주/연결 전체 원문에 대응'
            else:
                reason='UNEXPLAINED'; detail='순이익 원문 두 범위는 있으나 FnGuide/Naver가 어느 범위인지 불명'
        elif raw_match and fg is not None and not near(fg,db) and not nv_fg:
            reason='FNGUIDE_ONLY_DIFF'; detail='DB=DART 원문이며 FnGuide 단독 차이; Naver 없음 또는 Naver와 불일치'
        elif (not raw_match) and ext_match:
            reason='CANDIDATE'; detail='DB≠DART 원문, 외부값이 DART 원문과 일치'
        elif raw_match:
            reason='UNEXPLAINED'; detail='DB=DART 원문이나 FnGuide/Naver 차이의 독립 설명 근거 없음'
        else:
            reason='UNEXPLAINED'; detail='DB와 DART 원문 불일치; 지정 코드로 설명되지 않음'
        rows.append(dict(x,raw_file_paths=paths,raw_file_exists=bool(ev),raw_values=ev,db_equals_raw=bool(raw_match),reason_code=reason,reason_detail=detail,db_value=db,after_value=(ext_match['value'] if reason=='CANDIDATE' and ext_match else None),candidate_source=(ext_match if reason=='CANDIDATE' else None)))
        counts[reason]+=1
    explained={'NI_SCOPE','FNGUIDE_ONLY_DIFF'}
    obj={'mode':'read_only_dry_run','db_writes':0,'fnguide_calls':0,'dart_calls':0,'loader_note':'sessionB_capex_v17.py not present; direct raw reader used and recorded','source_key_file':str(INP.relative_to(ROOT)),'rows':rows,'summary':{'input_cells':len(rows),'counts':dict(counts),'assert_sum':sum(counts.values()),'exception_registration_cells':sum(counts[x] for x in explained),'candidate_cells':counts['CANDIDATE'],'raw_missing_cells':len(q)},'dart_fetch_queue':str(QUEUE.relative_to(ROOT)),'notes':['raw_values are parsed directly from DART gzip JSON','fin_norm value functions not used','UNEXPLAINED excluded from exception registration']}
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); QUEUE.write_text(json.dumps({'created_from':str(INP.relative_to(ROOT)),'rows':q,'count':len(q),'db_writes':0},ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'summary':obj['summary'],'sha256':hashlib.sha256(OUT.read_bytes()).hexdigest()},ensure_ascii=False)); c.close()
if __name__=='__main__':main()
