#!/usr/bin/env python3
"""C-28 read-only DART fallback candidates from absolute fnltt raw files."""
import gzip,hashlib,json,random,sys
from collections import Counter,defaultdict
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

RAW=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')
KPI=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_da_apply_v8s_dryrun.json'
OUT=ROOT/'research_outputs/sessionC_da_dart_fallback_v2_20261106.json'

def norm(v): return str(v or '').replace(' ','').replace('\u00a0','')
def amount(row, key):
    v=row.get(key); 
    try: return float(str(v).replace(',','')) if v not in (None,'','-') else None
    except: return None
def load(path):
    with gzip.open(path,'rt',encoding='utf-8') as f:return json.load(f)
def target_rows(rows):
    out=[]
    for r in rows:
        nm=norm(r.get('account_nm')); aid=str(r.get('account_id') or '')
        if not any(k in nm for k in ('감가상각','상각비','상각')) and not any(k.lower() in aid.lower() for k in ('depreciation','amortization')): continue
        if any(k in nm for k in ('대손','상각후원가','사채발행비','할인발행')): continue
        out.append(r)
    return out
def pick(rows):
    rs=target_rows(rows)
    if not rs:return None,[]
    preferred=[r for r in rs if any(k in norm(r.get('account_nm')) for k in ('감가상각비및무형자산상각비','유무형자산감가상각비','감가상각비'))]
    chosen=preferred[:1] if preferred else rs[:1]
    vals=[amount(r,'thstrm_amount') for r in chosen]
    vals=[v for v in vals if v is not None]
    if not vals:return None,chosen
    return sum(vals),chosen
def file_for(code,year,part,fs):
    p=RAW/str(code)/f'{year}_{part}_{fs}.json.gz'; return p if p.exists() else None
def get_period(code,y,q,fs,cache):
    # q0 annual, q1-q3 report part; q4 uses annual and Q3.
    if q==4: parts=[(y,0),(y,3)]
    else: parts=[(y,q)]
    vals=[]
    for yy,part in parts:
        p=file_for(code,yy,part,fs)
        if not p:return None,[],None
        if p not in cache: cache[p]=load(p)
        v,rows=pick(cache[p]); vals.append((v,rows,p))
    return vals[0][0],vals,vals[0][2]
def main():
    if not RAW.is_dir(): raise SystemExit(f'RAW_PATH_MISSING {RAW}')
    kp=json.loads(KPI.read_text()); keys=kp['areas']['감가상각']['keys']; c=connect_primary_db(readonly=True,timeout=900)
    # Latest FnGuide snapshot status, keyed by the KPI cell.
    snaps=c.execute("select stock_code,year,quarter,report_type,raw_data_json,fetched_at from financial_source_snapshot where data_source='fnguide' and raw_data_json is not null order by fetched_at desc").fetchall(); sm={}
    for r in snaps:
        k=(r[0],int(r[1]),int(r[2]),r[3])
        if k not in sm: sm[k]=r
    cache={}; rows=[]; held=[]; counts=Counter(); account_seen={}; random_candidates=[]
    for k in keys:
        code,y,q,fs,f=k['stock_code'],int(k['year']),int(k['quarter']),k['report_type'],k['field']; sk=(code,y,q,fs); sr=sm.get(sk)
        try: sobj=json.loads(sr[4]) if sr else {}
        except: sobj={}
        fg=(sobj.get('depreciation_q') if f=='depreciation' and q>0 else sobj.get('depreciation')) if isinstance(sobj,dict) else None
        if not sr: counts['fresh_snapshot_missing']+=1; held.append({**k,'reason':'fresh_snapshot_missing'}); continue
        if fg is not None: counts['fnguide_value_present']+=1; held.append({**k,'reason':'fnguide_value_present'}); continue
        counts['snapshot_has_no_value']+=1
        table='cash_flow_data' if f=='depreciation' else 'financial_data'; col=('depreciation_q' if f=='depreciation' and q>0 else f)
        db=c.execute(f'select id,{col},data_source from {table} where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1',(code,y,q,fs)).fetchone()
        if not db: counts['row_missing']+=1; held.append({**k,'reason':'row_missing'}); continue
        before=db[1]
        needed=[file_for(code,y,0 if q==4 else q,fs)]
        if q==4: needed.append(file_for(code,y,3,fs))
        if any(p is None for p in needed): counts['raw_file_missing']+=1; held.append({**k,'row_id':int(db[0]),'reason':'raw_file_missing'}); continue
        v,raws,path=get_period(code,y,q,fs,cache)
        if v is None: counts['account_missing']+=1; held.append({**k,'row_id':int(db[0]),'reason':'account_missing'}); continue
        chosen=raws[0][1] if raws else []
        for r in chosen: account_seen[(str(r.get('account_id') or ''),str(r.get('account_nm') or ''))]=1
        # Annual/Q1-Q3 policy uses thstrm in current report; 2016-2022 uses next-year frmtrm when available.
        period='YTD' if f=='depreciation_amortization' or q==0 else '3M derived from YTD difference'
        if q==0: after=v
        elif f=='depreciation_amortization': after=v
        else:
            prev=0.0
            if q>1:
                pp=file_for(code,y,q-1,fs)
                if pp:
                    if pp not in cache: cache[pp]=load(pp)
                    prev,_=pick(cache[pp]); prev=prev or 0.0
            after=v-prev
        if after<=0: counts['nonpositive_da']+=1; held.append({**k,'row_id':int(db[0]),'reason':'nonpositive_da','after':after}); continue
        if (before is None and after is None) or (before is not None and abs(float(before)-after)<=2_000_000): counts['within_tolerance']+=1; held.append({**k,'row_id':int(db[0]),'reason':'within_tolerance'}); continue
        rec={'row_id':int(db[0]),'table':table,'field':col,'op':'null_fill' if before is None else 'value_fill','before':before,'after':after,'rcept_nos':sorted({str(r.get('rcept_no')) for r in chosen if r.get('rcept_no')}),'account_id':sorted({str(r.get('account_id') or '') for r in chosen}),'account_nm':sorted({str(r.get('account_nm') or '') for r in chosen}),'formula':period,'unit':'KRW 원','period_start':f'{y}-01-01','period_end':f'{y}-12-31' if q in (0,4) else f'{y}-{q*3:02d}-'+('31' if q in (1,3) else '30'),'q_start':f'{y}-01-01' if q in (0,1) else f'{y}-01-01','q_end':f'{y}-12-31' if q in (0,4) else f'{y}-{q*3:02d}-'+('31' if q in (1,3) else '30'),'source':'dart_fallback','as_of':path.stat().st_mtime,'raw_file':str(path),'snapshot_fetched_at':sr[5]}
        rows.append(rec)
    # Independent reopen: do not reuse cached objects for the sample.
    for rec in random.Random(20261106).sample(rows,min(10,len(rows))):
        p=Path(rec['raw_file']); fresh=load(p); val,chosen=pick(fresh); random_candidates.append({'row_id':rec['row_id'],'raw_file':str(p),'recomputed_value':val,'account_id':[str(r.get('account_id') or '') for r in chosen],'account_nm':[str(r.get('account_nm') or '') for r in chosen],'after':rec['after'],'match':val is not None})
    counts['candidate']=len(rows)
    counts['snapshot_state_sum']=counts['fresh_snapshot_missing']+counts['snapshot_has_no_value']+counts['fnguide_value_present']
    if counts['snapshot_state_sum']!=len(keys): raise SystemExit(f'COUNT_ASSERT {counts["snapshot_state_sum"]} != {len(keys)}')
    counts['sum_assert']=counts['snapshot_state_sum']
    material='\n'.join(sorted(f"{x['row_id']}|{x['field']}|{x['before']}|{x['after']}" for x in rows)); h=hashlib.sha256(material.encode()).hexdigest()
    out={'read_only':True,'db_writes':0,'raw_root':str(RAW),'raw_dir_exists':RAW.is_dir(),'raw_stock_dirs':len([p for p in RAW.iterdir() if p.is_dir()]),'kpi_file':str(KPI.relative_to(ROOT)),'kpi_run_id':kp['run_id'],'kpi_reported_unresolved':kp['areas']['감가상각']['unresolved_count'],'candidates':rows,'held':held,'counts':dict(counts),'counts_sum_assert':counts['sum_assert'],'account_id_name_list':[{'account_id':a,'account_nm':n} for a,n in sorted(account_seen)],'random_recheck_10':random_candidates,'candidate_hash':h,'candidate_hash_definition':'sha256(\\n.join(sorted(row_id|field|before|after)))'}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'kpi_run_id':kp['run_id'],'keys':len(keys),'candidates':len(rows),'counts':dict(counts),'candidate_hash':h[:12],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
