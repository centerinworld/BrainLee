#!/usr/bin/env python3
"""Read-only C-30 reconciliation; never opens a write connection."""
import gzip, hashlib, json, re
from pathlib import Path
from collections import Counter

ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT.parent/'data_raw'/'dart_fnltt'
KPI=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_kpi_remeasure.json'
OLD=ROOT/'research_outputs/sessionC_da_cf_20261102.json'
OUT=ROOT/'research_outputs/sessionC_cf_exception_20261106.json'
assert RAW.is_dir(), RAW

def raw_sample(row):
    code,y,q,fs,f=row['stock_code'],int(row['year']),int(row['quarter']),row['report_type'],row['field']
    if code.startswith('9'): return {'status':'excluded_9xxxx'}
    part=0 if q==0 else q
    p=RAW/code/f'{y}_{part}_{fs}.json.gz'
    if not p.exists(): return {'status':'raw_missing','path':str(p)}
    try: rows=json.loads(gzip.open(p,'rt',encoding='utf-8').read())
    except Exception as e: return {'status':'raw_error','error':str(e)}
    terms={'operating_cf':('영업활동현금흐름','영업활동으로 인한 현금흐름'), 'investing_cf':('투자활동현금흐름','투자활동으로 인한 현금흐름'), 'financing_cf':('재무활동현금흐름','재무활동으로 인한 현금흐름')}[f]
    hits=[x for x in rows if x.get('sj_div')=='CF' and any(t in (x.get('account_nm') or '') for t in terms)]
    if not hits: return {'status':'account_missing','path':str(p)}
    x=hits[0]
    return {'status':'raw_reopened','path':str(p),'account_id':x.get('account_id'),'account_nm':x.get('account_nm'),'rcept_no':x.get('rcept_no'),'thstrm_amount':x.get('thstrm_amount'),'frmtrm_amount':x.get('frmtrm_amount'),'formula':'thstrm_amount(YTD); 3M=YTD(q)-YTD(q-1); Q4=annual-Q3 YTD' if q else 'annual policy: next-year frmtrm (fallback current thstrm)'}

def main():
    cur=json.load(open(KPI)); old=json.load(open(OLD))
    keys=[(r['stock_code'],int(r['year']),int(r['quarter']),r['report_type'],r['field']) for r in cur['areas']['현금흐름']['keys']]
    oldrows=old['cf']['cells']; oldmap={(r['stock_code'],int(r['year']),int(r['quarter']),r['report_type'],r['field']):r for r in oldrows}
    keyset=set(keys); oldset=set(oldmap)
    rows=[]
    for k in keys:
        r=oldmap.get(k,{}); row=dict(r); row.update({'stock_code':k[0],'year':k[1],'quarter':k[2],'report_type':k[3],'field':k[4]})
        row['reason_code']=r.get('reason') if r.get('action')=='예외' else None
        row['approved_basis']=({'FNGUIDE_CF_RECLASS':'원문 = DB, FnGuide 재분류: 영업+투자+재무 합계 DB = FnGuide(200만원 이내)','FNGUIDE_ONLY_DIFF':'원문 = DB, FnGuide만 다름 — 네이버 비교값 없음 또는 네이버 ≠ FnGuide'}).get(row['reason_code'])
        row['dart_evidence']=r.get('dart_raw')
        row['raw_reopened']=None
        if row.get('action') in ('정정 후보','수정 후보'):
            row['classification']='correction_candidate'
        elif row.get('action')=='예외': row['classification']='explained_exception'
        else: row['classification']='still_unexplained'
        rows.append(row)
    sample=[]
    for r in rows[:10]:
        rr=raw_sample(r); r['raw_reopened']=rr; sample.append({'key':[r[x] for x in ('stock_code','year','quarter','report_type','field')],**rr})
    counts=Counter(r['classification'] for r in rows); assert sum(counts.values())==len(rows)
    exc=[r for r in rows if r['classification']=='explained_exception']; cand=[r for r in rows if r['classification']=='correction_candidate']
    def h(rs): return hashlib.sha256(json.dumps(sorted([(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'],r.get('reason_code')) for r in rs]),ensure_ascii=False).encode()).hexdigest()
    out={'read_only':True,'raw_root':str(RAW),'source_kpi':str(KPI),'source_kpi_run':cur.get('run_id'),'legacy_artifact':str(OLD),'key_reconciliation':{'current':len(keyset),'legacy':len(oldset),'intersection':len(keyset&oldset),'added':[list(x) for x in sorted(keyset-oldset)],'removed':[list(x) for x in sorted(oldset-keyset)]},'correction_note':'C-29 overlap_match_rate_pct=0.913242 means 0.913242% (=6/657), not 91.3242%; DART fallback is closed because overlap is below 95% and most raw files have no qualifying D&A account.','account_policy':'CF activity total rows only; raw evidence carries account_id/account_nm/rcept_no; quarterly thstrm is YTD and Q4 is annual minus Q3 YTD.','counts':dict(counts),'exception_hash':h(exc),'candidate_hash':h(cand),'rows':rows,'random10_reopened':sample,'dart_fallback_closed':True}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'counts':dict(counts),'key_reconciliation':out['key_reconciliation']},ensure_ascii=False))
if __name__=='__main__': main()
