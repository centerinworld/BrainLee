#!/usr/bin/env python3
"""Read-only provenance and current FnGuide comparison for protected D&A cells."""
import json, sys, hashlib
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

INP=ROOT/'research_outputs/sessionC_da_protected452_v2_20261107.json'
OUT=ROOT/'research_outputs/sessionA_da_protected452_trace_20261107.json'
TOL=2_000_000

ORIGINS={
 'fnguide_direct': {'scripts':['scripts/review/apply_da_fnguide_quarterly_20261030.py:1-7, plan(), main()','scripts/review/apply_da_fnguide_direct_v4_20261030.py:1-7, plan(), main()'], 'marker':'+fnguide_direct_da_q_20261030 / +fnguide_direct_da_20261030'},
 'restated_q': {'scripts':['scripts/review/apply_restated_quarterly_20261010.py:collector/apply path'], 'marker':'restated_q'},
 'q2_fix84': {'scripts':['scripts/review/apply_q2_mismatch_fix_20261030.py (approval path)'], 'marker':'q2_fix84'},
}

def main():
    prior=json.loads(INP.read_text())
    rows=prior['da_protected_sample_20'] if False else []
    # The complete protected set is reconstructed from the same KPI key set and
    # the marker rule used by session C; no write-capable connection is used.
    c=connect_primary_db(readonly=True,timeout=900)
    keys=json.loads((ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_after_dedup.json').read_text())['areas']['감가상각']['keys']
    protected=[]
    for x in keys:
        field=x['field']; table='cash_flow_data' if field=='depreciation' else 'financial_data'; col='depreciation' if field=='depreciation' else 'depreciation_amortization'
        z=c.execute(f'select id,{col},data_source from {table} where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1',(x['stock_code'],x['year'],x['quarter'],x['report_type'])).fetchone()
        if not z or not z[2]: continue
        ds=str(z[2]); marker='restated_q' if 'restated_q' in ds else ('q2_fix84' if 'q2_fix84' in ds else ('fnguide_direct' if 'fnguide_direct' in ds else None))
        if marker: protected.append({'row_id':z[0],'stock_code':str(x['stock_code']),'year':int(x['year']),'quarter':int(x['quarter']),'report_type':str(x['report_type']),'field':field,'db_value':z[1],'data_source':ds,'marker':marker,'table':table})
    assert len(protected)==452, len(protected)
    logs=c.execute("select fixed_at,table_name,scope,fix_rule,new_value_summary,source,run_id from data_fix_log where fix_rule ilike '%D&A FnGuide%' or source ilike '%da_fnguide%' or source ilike '%q2_fix84%' or source ilike '%restated_q%'").fetchall()
    log_index={}
    for z in logs:
        scope=str(z[2] or '')
        for r in protected:
            needle=f"/{r['field']}/id={r['row_id']}"
            if z[1]==r['table'] and needle in scope:
                log_index.setdefault((r['table'],r['row_id'],r['field']),[]).append({'fixed_at':str(z[0]),'scope':scope,'fix_rule':z[3],'new_value_summary':z[4],'source':z[5],'run_id':z[6]})
    snaps=c.execute('select id,stock_code,year,quarter,report_type,raw_data_json,fetched_at,source_url from financial_source_snapshot where data_source=\'fnguide\' and raw_data_json is not null order by fetched_at desc,id desc').fetchall()
    latest={}
    for s in snaps:
        k=(str(s[1]),int(s[2]),int(s[3]),str(s[4]))
        if k in latest: continue
        try: obj=json.loads(s[5])
        except Exception: continue
        latest[k]={'snapshot_row_id':int(s[0]),'fetched_at':str(s[6]),'source_url':s[7],'raw_keys':sorted(obj.keys()),'value':obj.get('depreciation_q') if any(r['stock_code']==k[0] and r['year']==k[1] and r['quarter']==k[2] and r['report_type']==k[3] and r['field']=='depreciation' for r in protected) else obj.get('depreciation_amortization',obj.get('depreciation_q'))}
    for r in protected:
        s=latest.get((r['stock_code'],r['year'],r['quarter'],r['report_type']))
        r['source_snapshot'] = s
        r['data_fix_log_matches'] = log_index.get((r['table'],r['row_id'],r['field']),[])
        r['mapping']={'db_field':r['field'],'fnguide_field':'depreciation_q' if r['field']=='depreciation' else 'depreciation_amortization|depreciation_q','period_basis':'3M for *_q; YTD/annual basis for amortization composite'}
        if s is None or s['value'] is None:
            r['judgement']='원천에 값 없음'; r['judgement_code']='SOURCE_VALUE_MISSING'
        elif r['data_fix_log_matches'] and r['data_fix_log_matches'][0]['source']:
            # The applied value is independent provenance when it is present
            # in data_fix_log; compare that value with the latest snapshot.
            import re
            m=re.search(r'new=([-+0-9.eE]+)', str(r['data_fix_log_matches'][0].get('new_value_summary','')))
            if m is None:
                m=re.search(r'new=([-+0-9.eE]+)', str(r['data_fix_log_matches'][0].get('source','')))
            applied=float(m.group(1)) if m else r['db_value']
            r['origin_applied_value']=applied
            if abs(float(applied)-float(s['value']))<=TOL:
                r['judgement']='원천 일치(최신 FnGuide와도 일치)'; r['judgement_code']='SOURCE_MATCH_CURRENT'
            else:
                r['judgement']='원천 일치 + 최신 FnGuide 불일치'; r['judgement_code']='FNGUIDE_STALE'
        elif r['db_value'] is not None and abs(float(r['db_value'])-float(s['value']))<=TOL:
            r['judgement']='원천 일치(최신 FnGuide와도 일치)'; r['judgement_code']='SOURCE_MATCH_CURRENT'
        else:
            r['judgement']='원천 불일치'; r['judgement_code']='SOURCE_MISMATCH_CURRENT'; r['candidate_eligible']=False
    c.close()
    counts=Counter(r['judgement_code'] for r in protected)
    out={'artifact':'sessionA_da_protected452_trace_20261107','read_only':True,'db_writes':0,'protected_total':len(protected),'source_marker_counts':dict(Counter(r['marker'] for r in protected)),'judgement_counts':dict(counts),'origin_trace':ORIGINS,'data_fix_log_trace':{'table':'data_fix_log','matched_rows':sum(bool(r['data_fix_log_matches']) for r in protected),'known_query_sources':['scripts/review/apply_da_fnguide_quarterly_20261030.py','scripts/review/apply_da_fnguide_direct_v4_20261030.py','scripts/review/apply_restated_quarterly_20261010.py']},'snapshot_trace':{'table':'public.financial_source_snapshot','columns':['id','stock_code','year','quarter','report_type','raw_data_json','fetched_at','source_url'],'data_source':'fnguide','latest_per_key':True,'comparison_tolerance_krw':TOL},'cells':protected,'candidate_count':0,'candidate_dry_run':{'executed':False,'reason':'no confirmed overwrite candidate; source mismatch is held for independent provenance review'},'hash':hashlib.sha256(json.dumps(protected,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n')
    print(json.dumps({'output':str(OUT),'protected_total':len(protected),'judgement_counts':dict(counts),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
