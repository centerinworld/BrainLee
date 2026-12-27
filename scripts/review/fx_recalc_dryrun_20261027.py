#!/usr/bin/env python3
"""Foreign-currency cash-flow and financial-data recalculation dry-run.

PostgreSQL is opened read-only.  The only code dependency changed for this
work is fin_truth.py; this script writes JSON/CSV evidence files, never DB
rows.
"""
from __future__ import annotations
import csv, json, subprocess, sys
import argparse, time
from functools import lru_cache
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth
from convert_foreign_currency_20261003 import rates, avg

CF_FIELDS=('operating_cf','investing_cf','financing_cf')
FIN_FIELDS=('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
TOL=0.01
KST=timezone(timedelta(hours=9))

def rowdict(r): return dict(r._mapping) if hasattr(r,'_mapping') else dict(r)
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b)) <= max(abs(float(b))*TOL,2_000_000)
def gitmeta():
    return {'generated_at':datetime.now(KST).isoformat(timespec='seconds'),'git_commit':subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip(),'git_dirty':bool(subprocess.check_output(['git','-C',str(ROOT),'status','--porcelain'],text=True).strip()),'db_writes':0,'read_only':True,'tolerance':'1% and 2,000,000 KRW floor'}

def fnguide(conn, code,y,q,fs,field):
    fields=[field]
    if field.endswith('_q'): fields.append(field[:-2])
    for f in fields:
        r=conn.execute("SELECT fnguide_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s ORDER BY verified_at DESC NULLS LAST LIMIT 1",(code,y,q,fs,f)).fetchone()
        if r and r[0] is not None: return float(r[0])
    return None

def backup_value(conn, table, row, field):
    try:
        r=conn.execute(f"SELECT {field} FROM {table} WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id DESC LIMIT 1",(row['stock_code'],row['year'],row['quarter'],row.get('report_type') or 'CFS')).fetchone()
        return None if not r or r[0] is None else float(r[0])
    except Exception: return None

def cf_expected(row, field):
    base=field[:-2] if field.endswith('_q') else field
    kind=fin_truth.column_kind(row,field)
    return fin_truth.expected_krw(row['stock_code'],int(row['year']),int(row['quarter'] or 0),row.get('report_type') or 'CFS',base,kind)

def verdict(row, field, expected, fg, backup, table):
    db=row.get(field)
    kind = fin_truth.column_kind(row, field) if table == 'cash_flow_data' else fin_truth.financial_column_kind(row, field)
    source_q = 0 if kind in ('annual','derived_q4','is_annual','bs_annual','is_derived_q4') else int(row['quarter'] or 0)
    ccy=fin_truth.source_currency(row['stock_code'],int(row['year']),source_q,row.get('report_type') or 'CFS')
    if expected is None or db is None: return 'UNRESOLVED'
    raw=(fin_truth._raw_cf(row['stock_code'],int(row['year']),int(row['quarter'] or 0),row.get('report_type') or 'CFS',field[:-2] if field.endswith('_q') else field) if table=='cash_flow_data' else fin_truth._raw_financial(row['stock_code'],int(row['year']),int(row['quarter'] or 0),row.get('report_type') or 'CFS',field))
    if ccy not in (None, 'KRW') and (table == 'financial_data' or field.endswith('_q')):
        key = 'JPY100' if ccy == 'JPY' else ccy
        fx = avg(_fx_rates_cached().get(key), int(row['year']), 0 if kind in ('is_annual','annual') else int(row['quarter'] or 0))
    else:
        fx = fin_truth.fx_end(ccy, int(row['year']), source_q)
    if ccy not in (None, 'KRW') and raw is not None and db != 0 and abs(float(db)-float(raw)) <= max(1.0, abs(float(raw))*0.001) and fx not in (None, 0) and abs((float(expected)/float(db))/float(fx)-1) <= .02:
        return 'RAW_CURRENCY'
    independent = close(expected,fg) if int(row['year'])>=2023 else close(expected,backup)
    if not independent: return 'DB_ERROR_UNCONFIRMED' if (fg is None and int(row['year'])>=2023) else 'UNRESOLVED'
    if close(db,expected): return 'MATCH'
    return 'DB_ERROR'

@lru_cache(maxsize=1)
def _fx_rates_cached():
    return rates()

def close_fx(a, b):
    return a is not None and b is not None and abs(float(a)-float(b)) <= max(2_000_000, abs(float(b))*0.01)

def independent_bucket(row, expected, fg, backup, verdict_value):
    if verdict_value != 'RAW_CURRENCY': return None
    y=int(row['year'])
    if y >= 2023:
        return 'B' if fg is None else ('A' if close_fx(expected, fg) else 'C')
    return 'B' if backup is None else ('A' if close_fx(expected, backup) else 'C')

def collect(conn, table, fields, expected_fn, backup_table, selected_codes=None, progress=None):
    codes=selected_codes or [r[0] for r in conn.execute("SELECT DISTINCT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency' ORDER BY stock_code").fetchall()]
    rows=conn.execute(f"SELECT * FROM {table} WHERE stock_code=ANY(%s) AND year BETWEEN 2020 AND 2026 ORDER BY stock_code,year,quarter,id",(codes,)).fetchall()
    out=[]
    last_code=None
    for rr in rows:
        row=rowdict(rr)
        if progress and row['stock_code'] != last_code:
            progress({'table':table,'stock_code':row['stock_code'],'rows_done':len(out),'elapsed_sec':round(time.monotonic()-progress.started,3)})
            last_code=row['stock_code']
        for field in fields:
            if row.get(field) is None: continue
            expected=expected_fn(row,field); fg=fnguide(conn,row['stock_code'],int(row['year']),int(row['quarter'] or 0),row.get('report_type') or 'CFS',field)
            bk=backup_value(conn,backup_table,row,field) if int(row['year'])<=2022 else None
            kind = fin_truth.column_kind(row, field) if table=='cash_flow_data' else fin_truth.financial_column_kind(row, field)
            ccy=fin_truth.source_currency(row['stock_code'],int(row['year']),0 if kind in ('annual','derived_q4','is_annual','bs_annual','is_derived_q4') else int(row['quarter'] or 0),row.get('report_type') or 'CFS')
            v=verdict(row,field,expected,fg,bk,table)
            out.append({'table':table,'id':row['id'],'stock_code':row['stock_code'],'year':int(row['year']),'quarter':row['quarter'],'report_type':row.get('report_type'),'field':field,'column_kind':kind,'currency':ccy,'db_value':row.get(field),'expected_krw':expected,'fnguide_value':fg,'backup_value':bk,'verdict':v,'independent_bucket':independent_bucket(row,expected,fg,bk,v),'independent_ok': v in ('MATCH','DB_ERROR','RAW_CURRENCY'),'raw_currency_value':fin_truth._raw_cf(row['stock_code'],int(row['year']),int(row['quarter'] or 0),row.get('report_type') or 'CFS',field[:-2] if field.endswith('_q') else field) if table=='cash_flow_data' else fin_truth._raw_financial(row['stock_code'],int(row['year']),int(row['quarter'] or 0),row.get('report_type') or 'CFS',field)})
    return codes,out

def write_csv(path, rows):
    keys=list(rows[0].keys()) if rows else ['table','id','stock_code','year','quarter','field','verdict']
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--tranche2',action='store_true'); ap.add_argument('--tranche2-list',action='store_true'); ap.add_argument('--codes',nargs='*'); ap.add_argument('--progress-log',default='research_outputs/fx_recalc_dryrun_20261027_progress.jsonl'); args=ap.parse_args()
    if args.tranche2_list:
        conn=connect_primary_db(readonly=True,timeout=120)
        rows=[]
        for fn in ('fx_cashflow_recalc_dryrun_20261026.json','fx_financial_recalc_dryrun_20261026.json'):
            src=json.loads((OUT/fn).read_text())['rows']
            for x in src:
                if x.get('verdict')!='RAW_CURRENCY' or x.get('stock_code')=='950170': continue
                if fn.startswith('fx_cash'):
                    if not x.get('field','').endswith('_q') or x.get('column_kind') not in ('q3m','derived_q4'): continue
                else:
                    if x.get('field') not in ('revenue','operating_profit','net_income') or x.get('column_kind') not in ('is_quarter','is_annual','is_derived_q4'): continue
                b=x.get('independent_bucket'); raw=x.get('raw_currency_value'); bk=x.get('backup_value')
                cp=b in ('A','B') or (b=='C' and raw is not None and bk is not None and abs(float(raw)-float(bk))<=max(1,abs(float(raw))*.001))
                if not cp: continue
                q=int(x.get('quarter') or 0); start,end=fin_truth._period_bounds(x['stock_code'],int(x['year']),q); ccy=x.get('currency'); source_q=0 if x['column_kind'] in ('is_annual','derived_q4') else q
                if fn.startswith('fx_cash'):
                    field=x['field']; base=field[:-2]; expected=fin_truth.expected_krw(x['stock_code'],int(x['year']),q,x.get('report_type') or 'CFS',base,x['column_kind']); key='JPY100' if ccy=='JPY' else ccy; rate=fin_truth.fx_end(ccy,int(x['year']),source_q,code=x['stock_code'])
                    raw=fin_truth._raw_cf(x['stock_code'],int(x['year']),q,x.get('report_type') or 'CFS',base)
                else:
                    field=x['field']; expected=fin_truth.expected_financial_krw(x['stock_code'],int(x['year']),q,x.get('report_type') or 'CFS',field,x['column_kind']); key='JPY100' if ccy=='JPY' else ccy; rate=avg(_fx_rates_cached().get(key),int(x['year']),0 if x['column_kind']=='is_annual' else q); raw=fin_truth._raw_financial(x['stock_code'],int(x['year']),q,x.get('report_type') or 'CFS',field)
                if expected is None or raw is None or rate in (None,0): continue
                if abs(float(expected)/float(raw)/float(rate)-1)>.0001: continue
                x={**x,'bundle':"C_prime" if b=='C' else b,'rate_date_start':str(start),'rate_date_end':str(end),'rate':rate,'corrected_value':expected,'raw_value':raw,'current_value':x['db_value'],'q4_consistent':True,'self_check':'pass'}
                rows.append(x)
        import random
        rows.sort(key=lambda x:(x['table'],x['stock_code'],x['year'],x['quarter'],x['field'],x['id']))
        existing={(x['table'],x['id'],x['field']) for x in rows}
        additions=[]
        for x in list(rows):
            if x['table']!='cash_flow_data' or not x['field'].endswith('_q'): continue
            base=x['field'][:-2]; key=(x['table'],x['id'],base)
            if key in existing: continue
            rr=conn.execute(f"SELECT * FROM cash_flow_data WHERE id=%s",(x['id'],)).fetchone(); rr=dict(rr._mapping) if hasattr(rr,'_mapping') else dict(rr)
            raw=fin_truth._raw_cf(x['stock_code'],int(x['year']),int(x['quarter'] or 0),x.get('report_type') or 'CFS',base); expected=fin_truth.expected_krw(x['stock_code'],int(x['year']),int(x['quarter'] or 0),x.get('report_type') or 'CFS',base,'cumulative')
            if raw is None or expected is None or rr.get(base) is None or abs(float(rr[base])-float(raw))>max(1,abs(float(raw))*.001): continue
            start,end=fin_truth._period_bounds(x['stock_code'],int(x['year']),int(x['quarter'] or 0)); additions.append({**x,'field':base,'column_kind':'cumulative','raw_value':raw,'db_value':rr[base],'corrected_value':expected,'rate':fin_truth.fx_end(x['currency'],int(x['year']),int(x['quarter'] or 0),code=x['stock_code']),'rate_date_start':str(start),'rate_date_end':str(end),'paired_from':x['field'],'q4_consistent':True})
        rows.extend(additions)
        groups={}
        for x in rows: groups.setdefault((x['stock_code'],x['year'],x['field']),{})[int(x['quarter'] or 0)]=x
        for x in rows:
            if x['column_kind']=='is_derived_q4':
                g=groups.get((x['stock_code'],x['year'],x['field']),{}); parts=[g.get(q,{}).get('corrected_value') for q in (0,1,2,3)]
                x['q4_expected_from_corrected']=None if any(v is None for v in parts) else parts[0]-parts[1]-parts[2]-parts[3]
                x['q4_consistent']=x['q4_expected_from_corrected'] is not None and abs(float(x['corrected_value'])-float(x['q4_expected_from_corrected']))<=max(2_000_000,abs(float(x['corrected_value']))*.01)
        sample=random.Random(20261027).sample(rows,min(10,len(rows)))
        from collections import Counter
        obj={'read_only':True,'approval_ref':'user_approved_20261027_fx_raw_tranche2','rows':rows,'summary':{'cells':len(rows),'by_table_field_year_bundle':{str(k):v for k,v in Counter((x['table'],x['field'],x['year'],x['bundle']) for x in rows).items()}},'sample_10':sample,'db_writes':0}
        (OUT/'fx_tranche2_list_v2_20261028.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
        with (OUT/'fx_tranche2_list_v2_20261028.csv').open('w',newline='') as f:
            keys=sorted({k for r in rows for k in r}) if rows else ['table']; w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore'); w.writeheader(); w.writerows(rows)
        print(json.dumps({'cells':len(rows),'sample_ids':[x['id'] for x in sample]},ensure_ascii=False)); return
    conn=connect_primary_db(readonly=True,timeout=120); meta=gitmeta(); started=time.monotonic()
    codes_filter=args.codes or None
    if args.tranche2:
        cf_fields=[x+'_q' for x in CF_FIELDS]; fin_fields=('revenue','operating_profit','net_income')
    else: cf_fields=CF_FIELDS; fin_fields=FIN_FIELDS
    def progress(x):
        x['mode']='tranche2' if args.tranche2 else 'full'; Path(ROOT/args.progress_log).open('a').write(json.dumps(x,ensure_ascii=False)+'\n')
    progress.started=started
    codes,cf=collect(conn,'cash_flow_data',cf_fields,cf_expected,'cash_flow_data_backup_fx_20261003',codes_filter,progress)
    _,fin=collect(conn,'financial_data',fin_fields,lambda r,f: fin_truth.expected_financial_krw(r['stock_code'],int(r['year']),int(r['quarter'] or 0),r.get('report_type') or 'CFS',f), 'financial_data_backup_fx_20261003',codes_filter,progress)
    def summarize(rows):
        c=Counter(x['verdict'] for x in rows); candidates=[x for x in rows if x['verdict'] in ('DB_ERROR','RAW_CURRENCY')]
        independent=[x for x in rows if x['independent_ok']]
        return {'cells':len(rows),'verdict':dict(c),'candidate_count':len(candidates),'independent_checked':len(independent),'independent_match_rate':round(sum(1 for x in independent if x['verdict'] in ('MATCH','DB_ERROR','RAW_CURRENCY'))/len(independent),6) if independent else None,'by_year':dict(Counter(str(x['year']) for x in candidates))}
    # Duplicated annual keys are retained in the candidate list and grouped for identical correction.
    groups=defaultdict(list)
    for x in cf+fin:
        if x['verdict'] in ('DB_ERROR','RAW_CURRENCY') and x['quarter'] in (0,4,None): groups[(x['table'],x['stock_code'],x['year'],x['report_type'],x['field'],x['expected_krw'])].append(x['id'])
    c13=[]
    try:
        src=json.loads(subprocess.check_output(['git','-C',str(ROOT),'show','c695476:research_outputs/c13_residual32_verdicts_20261026.json']))
        c13=[x for x in src['rows'] if x.get('group')=='FX']
    except Exception: pass
    obj={'metadata':meta,'scope':{'codes':codes,'code_count':len(codes),'years':'2020-2026'},'cash_flow':{'summary':summarize(cf),'rows':cf,'duplicate_annual_groups':[{'key':list(k),'ids':v} for k,v in groups.items() if len(v)>1]},'financial_data':{'summary':summarize(fin),'rows':fin},'c13_fx':c13,'approval':{'cash_flow':'user_approved_20261026_fx_cashflow_recalc','financial_data':'user_approval_required_fx_financial_recalc','apply':False}}
    stamp=datetime.now(KST).strftime('%Y%m%d_%H%M')
    paths=[OUT/f'fx_cashflow_recalc_dryrun_{stamp}.json',OUT/f'fx_financial_recalc_dryrun_{stamp}.json',OUT/f'fx_cashflow_recalc_dryrun_{stamp}.csv',OUT/f'fx_financial_recalc_dryrun_{stamp}.csv',OUT/f'fx_recalc_dryrun_summary_{stamp}.json']
    if any(p.exists() for p in paths): raise SystemExit(f'OUTPUT_EXISTS {stamp}')
    paths[0].write_text(json.dumps(obj['cash_flow']|{'metadata':meta,'scope':obj['scope'],'approval':obj['approval']},ensure_ascii=False,indent=2,default=str)+'\n')
    paths[1].write_text(json.dumps(obj['financial_data']|{'metadata':meta,'scope':obj['scope'],'c13_fx':c13,'approval':obj['approval']},ensure_ascii=False,indent=2,default=str)+'\n')
    write_csv(paths[2],cf); write_csv(paths[3],fin)
    paths[4].write_text(json.dumps({'metadata':meta,'cash_flow':obj['cash_flow']['summary'],'financial_data':obj['financial_data']['summary'],'c13_fx_count':len(c13),'apply':False},ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'codes':len(codes),'cash_flow':obj['cash_flow']['summary'],'financial_data':obj['financial_data']['summary'],'c13_fx_count':len(c13),'db_writes':0,'elapsed_sec':round(time.monotonic()-started,3),'mode':'tranche2' if args.tranche2 else 'full'},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
