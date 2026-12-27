#!/usr/bin/env python3
"""Targeted, resumable DART raw-file refetch for 2021~22 FILE_MISSING rows.

The target manifest is derived from internal_checks_v2_20261026.json.  This
script writes only data_raw/dart_fnltt files and a resumable JSONL progress log;
it never writes PostgreSQL.  It intentionally requests the requested FS only
to avoid silently turning a missing CFS into an OFS file.
"""
from __future__ import annotations
import argparse, gzip, json, sys, time
from collections import Counter
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT), str(ROOT/'scripts/review')]
from db_compat import connect_primary_db  # noqa: E402
import dart_keys  # noqa: E402
from api_rate_limiter import api_limiter  # noqa: E402
import fetch_dart_cashflow_20261002 as fd  # noqa: E402
import fin_norm

RAW=ROOT.parent/'data_raw'/'dart_fnltt'
SRC=ROOT/'research_outputs/internal_checks_v2_20261026.json'
MIXED_SRC=ROOT/'research_outputs/mixed_basis_scope_20261027.json'
OUT=ROOT/'research_outputs/dart_missing_2021_2022_20261027'
STATE=OUT/'state.json'; LOG=OUT/'progress.jsonl'; MANIFEST=OUT/'manifest.json'

def unique_missing(source=None):
    if source == 'ofs_missing':
        data=json.loads((ROOT/'research_outputs/ofs_missing_keys_20261029.json').read_text())
        return [(str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['fs'])) for r in data.get('rows',[]) if not r.get('exists')]
    if source == 'mixed':
        data=json.loads(MIXED_SRC.read_text()); keys=set()
        for r in data.get('missing_files',[]):
            p=Path(r['path'])
            # The mixed-basis manifest already uses the canonical raw path;
            # normalize it back to the API key tuple without touching DB.
            parts=p.name.split('_')
            if len(parts) != 3: continue
            code=p.parent.name; y=int(parts[0]); q=int(parts[1]); fs=parts[2].split('.')[0]
            keys.add((code,y,0 if q in (0,4) else q,fs))
        return sorted(keys)
    data=json.loads(SRC.read_text()); keys=set()
    for r in data.get('missing_rows',[]):
        y=int(r.get('year',0)); q=int(r.get('quarter') or 0)
        if y not in (2021,2022) or r.get('reason')!='FILE_MISSING': continue
        keys.add((str(r['stock_code']),y,0 if q in (0,4) else q,str(r.get('fs') or 'CFS')))
    return sorted(keys)

def classify(conn, keys):
    out=[]
    for code,y,q,fs in keys:
        u=conn.execute("SELECT listed_date FROM stock_universe WHERE stock_code=? ORDER BY base_date DESC LIMIT 1",(code,)).fetchone()
        m=conn.execute("SELECT effective_from,effective_to FROM security_master_history WHERE stock_code=? AND market IN ('KOSPI','KOSDAQ') ORDER BY effective_from DESC LIMIT 1",(code,)).fetchone()
        listed=str(u[0])[:10] if u and u[0] else (str(m[0])[:10] if m else None)
        ended=str(m[1])[:10] if m and m[1] else None
        reason='CANDIDATE'
        if listed and listed>f'{y}-12-31': reason='PRE_LISTING'
        elif ended and ended<f'{y}-01-01': reason='POST_DELISTING'
        p=RAW/code/f'{y}_{q}_{fs}.json.gz'
        out.append({'stock_code':code,'year':y,'quarter':q,'fs':fs,'raw_path':str(p),'lifecycle':reason,'exists':p.exists()})
    return out

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--run',action='store_true'); ap.add_argument('--limit',type=int,default=0)
    ap.add_argument('--manifest',type=Path,help='read an existing manifest without rewriting it')
    ap.add_argument('--build-ofs-gap-manifest',action='store_true',help='build the remaining OFS annual/Q1-Q3 raw-file manifest')
    ap.add_argument('--source',choices=['internal','mixed','ofs_missing'],default='internal',help='manifest source');ap.add_argument('--rebuild-manifest',action='store_true')
    args=ap.parse_args()
    out_dir=ROOT/'research_outputs/ofs_gap_20261030' if args.build_ofs_gap_manifest else (ROOT/'research_outputs/ofs_q3_20261030' if args.manifest else (ROOT/'research_outputs/ofs_missing_20261029' if args.source=='ofs_missing' else OUT))
    out_dir.mkdir(parents=True,exist_ok=True)
    state_path=out_dir/'state.json';log_path=out_dir/'progress.jsonl';manifest_path=(ROOT/'research_outputs/ofs_gap_keys_20261030.json' if args.build_ofs_gap_manifest else (args.manifest if args.manifest else (ROOT/'research_outputs/ofs_missing_keys_20261029.json' if args.source=='ofs_missing' else out_dir/'manifest.json')))
    if args.build_ofs_gap_manifest:
        conn=connect_primary_db(timeout=120,readonly=True)
        rows=[]
        for code,y in conn.execute("""SELECT q.stock_code,q.year FROM financial_data q
          WHERE q.report_type='OFS' AND q.year BETWEEN 2021 AND 2025 AND q.quarter IN (1,2,3)
          GROUP BY q.stock_code,q.year HAVING COUNT(DISTINCT q.quarter)=3
          AND NOT EXISTS (SELECT 1 FROM financial_data a WHERE a.stock_code=q.stock_code AND a.year=q.year
                          AND a.report_type='OFS' AND a.quarter=0 AND a.is_annual=true)
          ORDER BY q.stock_code,q.year""").fetchall():
            code=str(code); y=int(y)
            for q in (0,1,2,3):
                by,bq=fin_norm.dart_key_for_fiscal(code,y,q); raw=RAW/code/f'{by}_{bq}_OFS.json.gz'
                if not raw.exists(): rows.append({'stock_code':code,'year':y,'quarter':q,'fs':'OFS','raw_path':str(raw),'lifecycle':'CANDIDATE','exists':False})
        conn.close()
        manifest_path.write_text(json.dumps({'read_only':True,'source':'OFS_Q1Q3_WITHOUT_ANNUAL','keys':len(rows),'rows':rows},ensure_ascii=False,indent=2)+'\n')
        print(json.dumps({'mode':'build-ofs-gap-manifest','keys':len(rows),'output':str(manifest_path)},ensure_ascii=False)); return
    if args.manifest:
        data=json.loads(manifest_path.read_text(encoding='utf-8'))
        rows=data.get('rows',[])
        candidates=[r for r in rows if r.get('lifecycle','CANDIDATE')=='CANDIDATE' and not Path(r['raw_path']).exists()]
        if not args.run:
            print(json.dumps({'mode':'manifest_only','manifest':str(manifest_path),'candidate_count':len(candidates)},ensure_ascii=False)); return
        conn=None
    else:
        rows=None;candidates=None;conn=connect_primary_db(timeout=120,readonly=True)
    if not args.manifest and args.source=='ofs_missing' and args.rebuild_manifest:
        keys=[]
        for z in conn.execute("SELECT DISTINCT v.stock_code,v.year,v.quarter,v.report_type FROM financial_field_verification v WHERE v.status='미확인(DB 없음)' AND v.field IN ('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity') AND v.report_type='OFS'").fetchall():
            code,y,q,fs=str(z[0]),int(z[1]),int(z[2] or 0),str(z[3]);by,bq=fin_norm.dart_key_for_fiscal(code,y,q);p=RAW/code/f'{by}_{bq}_OFS.json.gz';cp=RAW/code/f'{by}_{bq}_CFS.json.gz'
            if not p.exists() and cp.exists(): keys.append((code,y,q,fs))
    elif not args.manifest:
        keys=unique_missing(args.source)
        try: rows=classify(conn,keys)
        finally: conn.close()
        candidates=[r for r in rows if r['lifecycle']=='CANDIDATE' and not r['exists']]
    source_path = 'financial_field_verification:OFS-only-missing' if args.source == 'ofs_missing' else str(MIXED_SRC if args.source == 'mixed' else SRC)
    if not args.manifest and (args.source!='ofs_missing' or args.rebuild_manifest):
        manifest_path.write_text(json.dumps({'generated_at':datetime.now().astimezone().isoformat(),'source':source_path,'physical_missing_rows':len(keys),'unique_keys':len(keys),'lifecycle_counts':dict(Counter(r['lifecycle'] for r in rows)),'candidate_count':len(candidates),'rows':rows},ensure_ascii=False,indent=2))
    if not args.run:
        print(json.dumps({'mode':'manifest_only','manifest':str(manifest_path),'candidate_count':len(candidates),'lifecycle_counts':dict(Counter(r['lifecycle'] for r in rows))},ensure_ascii=False)); return
    corp=json.load(open(ROOT/'data_cache/dart_corp_codes.json')); done={}
    if state_path.exists(): done=json.loads(state_path.read_text()).get('done',{})
    key_order=dart_keys.ordered_keys()
    if not key_order: raise SystemExit('no DART API key configured')
    todo=candidates[:args.limit] if args.limit else candidates
    counts=Counter(); calls=0
    with log_path.open('a',encoding='utf-8') as log:
        for r in todo:
            ident=f"{r['stock_code']}:{r['year']}:{r['quarter']}:{r['fs']}"
            if ident in done: continue
            corp_code=corp.get(r['stock_code'])
            rec={**r,'started_at':datetime.now().astimezone().isoformat(),'api_calls':0}
            if not corp_code: rec.update(status='NO_CORP_CODE'); counts['error']+=1
            else:
                got=None; st=None
                for api_key in key_order:
                    if not dart_keys.allow(api_key): continue
                    from dart_key_manager import backfill_quota_key
                    api_limiter.wait('DART', quota_key=backfill_quota_key(calls), caller='refetch_missing_dart'); calls+=1; rec['api_calls']+=1
                    got,st=fd.fetch(api_key,corp_code,r['year'],r['quarter'],r['fs'])
                    if got is not None: break
                if got:
                    p=Path(r['raw_path']); p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(gzip.compress(json.dumps(got,ensure_ascii=False).encode()))
                    rec.update(status='SAVED',saved_rows=len(got)); counts['saved']+=1
                elif st=='013': rec.update(status='NO_DATA_013'); counts['no_data_013']+=1
                else: rec.update(status='ERROR',error_status=st); counts['error']+=1
            log.write(json.dumps(rec,ensure_ascii=False)+'\n'); log.flush(); done[ident]=rec.get('status')
            state_path.write_text(json.dumps({'updated_at':datetime.now().astimezone().isoformat(),'done':done,'calls':calls,'counts':dict(counts)},ensure_ascii=False,indent=2))
    print(json.dumps({'mode':'run','candidate_total':len(candidates),'processed':sum(counts.values()),'saved':counts['saved'],'no_data_013':counts['no_data_013'],'errors':counts['error'],'api_calls':calls,'state':str(state_path),'log':str(log_path)},ensure_ascii=False))
if __name__=='__main__': main()
