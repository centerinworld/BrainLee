#!/usr/bin/env python3
"""C-24: rebuild D&A candidates after fixing 3M versus YTD semantics."""
import copy, hashlib, json, math, statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

V7=ROOT/'research_outputs/sessionC_da_fnguide_v7_20261104.json'
OUT=ROOT/'research_outputs/sessionC_da_fnguide_v8_20261106.json'
APP='da_fnguide_20261106_v8'
TOL=2_000_000

def h(rows):
    return hashlib.sha256('\n'.join(sorted(f"{x['row_id']}|{x['field']}|{x['before']}|{x['after']}" for x in rows)).encode()).hexdigest()

def main():
    v7=json.loads(V7.read_text(encoding='utf-8')); old=v7['candidates']
    c=connect_primary_db(readonly=True,timeout=900)
    # Snapshot rows are normalized in KRW and carry 3-month values for these fields.
    codes={(x['stock_code'],int(x['year']),x['report_type']) for x in old}
    snaps=c.execute("select id,stock_code,year,quarter,report_type,raw_data_json,fetched_at,source_url from financial_source_snapshot where data_source='fnguide' and raw_data_json is not null").fetchall()
    snap={}
    for r in snaps:
        k=(r[1],int(r[2]),int(r[3]),r[4])
        if (r[1],int(r[2]),r[4]) not in codes: continue
        try: obj=json.loads(r[5])
        except Exception: continue
        if k not in snap or str(r[6])>str(snap[k]['fetched_at']): snap[k]={'id':int(r[0]),'obj':obj,'fetched_at':r[6],'source_url':r[7]}
    def row_id(table, x):
        q="select id,%s,data_source from %s where stock_code=%%s and year=%%s and quarter=%%s and report_type=%%s order by id desc limit 1" % (x['field'],table)
        return c.execute(q,(x['stock_code'],int(x['year']),int(x['quarter']),x['report_type'])).fetchone()
    def dart(x):
        rs=c.execute("select metric_name,account_nm,value,rcept_no from dart_report_items_quarterly where stock_code=%s and fiscal_year=%s and fiscal_quarter=%s and fs_div=%s",(x['stock_code'],int(x['year']),int(x['quarter']),x['report_type'])).fetchall()
        for r in rs:
            s=f'{r[0]} {r[1]}';
            if any(k in s for k in ('감가상각','상각비','유형자산','무형자산')): return {'metric_name':r[0],'account_nm':r[1],'value':r[2],'rcept_no':r[3]}
        return None
    counts=Counter(); candidates=[]; rejected=[]; sample_dart=[]; ratio=[]
    for x in old:
        field=x.get('field') or x.get('column'); key=(x['stock_code'],int(x['year']),int(x['quarter']),x['report_type']); s=snap.get(key)
        if not s: counts['snapshot_missing']+=1; rejected.append({'row_id':x['row_id'],'field':field,'reason':'snapshot_missing'}); continue
        obj=s['obj']; qv=obj.get('depreciation_q',obj.get('depreciation_amortization'))
        if qv is None: counts['snapshot_value_missing']+=1; rejected.append({'row_id':x['row_id'],'field':field,'reason':'snapshot_value_missing'}); continue
        after=float(qv); components=None
        if field=='depreciation_amortization':
            components=[]
            for q in range(1,int(x['quarter'])+1):
                z=snap.get((x['stock_code'],int(x['year']),q,x['report_type']))
                if not z or z['obj'].get('depreciation_q',z['obj'].get('depreciation_amortization')) is None:
                    counts['yt_component_missing']+=1; rejected.append({'row_id':x['row_id'],'field':field,'reason':'yt_component_missing','missing_quarter':q}); components=None; break
                components.append(float(z['obj'].get('depreciation_q',z['obj'].get('depreciation_amortization'))))
            if components is None: continue
            after=sum(components)
        table='cash_flow_data' if field=='depreciation_q' else 'financial_data'; db=row_id(table,x)
        if not db: counts['row_missing']+=1; rejected.append({'row_id':x['row_id'],'field':field,'reason':'row_missing'}); continue
        before=db[1]; source=db[2]; raw=dart(x)
        if after<=0: counts['nonpositive_da']+=1; rejected.append({'row_id':int(db[0]),'field':field,'reason':'nonpositive_da','after':after}); continue
        if raw and raw.get('value') is not None and abs(float(raw['value'])-float(before or 0))<=TOL:
            counts['db_matches_dart']+=1; rejected.append({'row_id':int(db[0]),'field':field,'reason':'db_matches_dart','rcept_no':raw.get('rcept_no')}); continue
        diff=abs(float(before or 0)-after); rel=diff/max(abs(float(before or 0)),abs(after),1.0)
        if diff<=TOL or rel<=0.005:
            counts['within_tolerance']+=1; rejected.append({'row_id':int(db[0]),'field':field,'reason':'within_tolerance'}); continue
        rec={'row_id':int(db[0]),'field':field,'column':field,'op':'null_fill' if before is None else 'value_fill','stock_code':x['stock_code'],'year':int(x['year']),'quarter':int(x['quarter']),'report_type':x['report_type'],'before':before,'after':after,'source':'fnguide_direct','as_of':s['fetched_at'],'snapshot_key':{'snapshot_row_id':s['id'],'stock_code':x['stock_code'],'year':int(x['year']),'quarter':int(x['quarter']),'field':field,'report_type':x['report_type']},'snapshot_source_url':s['source_url'],'db_data_source':source,'dart_raw':raw,'period_basis':'3M' if field=='depreciation_q' else 'YTD(Q1..Qn)','yt_components':components}
        candidates.append(rec); counts['candidate']+=1
        if raw and len(sample_dart)<10: sample_dart.append({'candidate':rec,'dart':raw})
    # Directly inspect 30 populated Q2/Q3 groups for the semantic ratio.
    populated=c.execute("""select fd.stock_code,fd.year,fd.quarter,fd.report_type,fd.depreciation_amortization,cfd.depreciation_q from financial_data fd join cash_flow_data cfd on cfd.stock_code=fd.stock_code and cfd.year=fd.year and cfd.quarter=fd.quarter and cfd.report_type=fd.report_type where fd.depreciation_amortization is not null and cfd.depreciation_q is not null and fd.quarter in (2,3) order by fd.stock_code,fd.year,fd.quarter limit 30""").fetchall()
    for r in populated:
        ratio.append({'stock_code':r[0],'year':int(r[1]),'quarter':int(r[2]),'report_type':r[3],'amortization':r[4],'depreciation_q':r[5],'ratio':float(r[4])/float(r[5]) if r[5] else None})
    ratio_vals=[z['ratio'] for z in ratio if z['ratio'] is not None]
    # v6 revert overlap is evidence only; no backup or ledger write here.
    backup_rows=[]
    try:
        backup_rows=c.execute('select id,stock_code,year,quarter,report_type,depreciation_q,depreciation from cash_flow_data_backup_20261104_da_revert_v6').fetchall()
    except Exception: pass
    backup_keys={(str(r[1]),int(r[2]),int(r[3]),r[4],f) for r in backup_rows for f in ('depreciation','depreciation_q')}
    overlap=[x for x in candidates if (x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']) in backup_keys]
    counts['sum_assert']=sum(v for k,v in counts.items() if k in {'candidate','snapshot_missing','snapshot_value_missing','yt_component_missing','row_missing','nonpositive_da','db_matches_dart','within_tolerance'})
    if counts['sum_assert']!=len(old): raise SystemExit(f"COUNTS_NOT_DISJOINT {counts['sum_assert']} != {len(old)}")
    out={'run_id':'sessionC_da_fnguide_v8_20261106','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'basis_conclusion':'depreciation_amortization = YTD; depreciation_q = 3M','semantic_sample_30':ratio,'semantic_ratio_summary':{'n':len(ratio_vals),'median':statistics.median(ratio_vals) if ratio_vals else None,'min':min(ratio_vals) if ratio_vals else None,'max':max(ratio_vals) if ratio_vals else None},'fnguide_basis':'snapshot depreciation_q/depreciation_amortization values are treated as 3M; amortization candidates are accumulated Q1..Qn','dart_sample_10':sample_dart,'counts':dict(counts),'counts_sum_assert':counts['sum_assert'],'candidate_hash':h(candidates),'candidate_hash_short':h(candidates)[:12],'candidate_hash_definition':'sha256(\\n.join(sorted(row_id|field|before|after)))','candidates':candidates,'rejected':rejected,'revert_v6_overlap':{'backup_table':'cash_flow_data_backup_20261104_da_revert_v6','backup_rows':len(backup_rows),'overlap_rows':len(overlap),'rows':overlap,'reason':'overlap is reported only; no value was restored or written'},'readback_plan':'approval 후 백업 생성, 후보별 field readback 및 KPI 재계산','approval_ref':APP}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'candidate_rows':len(candidates),'counts':dict(counts),'candidate_hash':out['candidate_hash_short'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
