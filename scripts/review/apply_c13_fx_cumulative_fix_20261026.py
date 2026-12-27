#!/usr/bin/env python3
"""Read-only C13 FX/cumulative-error dry-run (apply intentionally not implemented).

The output is a correction plan only.  USD uses KR_USD_KRW directly; CNY/JPY
use KR_USD_KRW divided by CN_USD_CNY/JP_USD_JPY.  A future apply path must
require an explicit approval_ref and perform financial_data + canonical
readback before committing.
"""
from __future__ import annotations
import argparse, json, subprocess, sys
from datetime import date, timedelta, datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT)); from db_compat import connect_primary_db
sys.path.insert(0,str(ROOT/'scripts'/'review'))
from convert_foreign_currency_20261003 import rates, avg, end
RAW=ROOT.parent/'data_raw'/'dart_fnltt'
OUT=ROOT/'research_outputs'
APPROVAL_REF='user_approved_20261026_c13_fx_batch'

def previous_quarter(q: int) -> int:
    if q not in (2, 3):
        raise ValueError('cumulative three-month conversion is only defined here for Q2/Q3')
    return q - 1

def official_rate(fx, currency, year, quarter, kind):
    if currency == 'KRW': return 1.0
    series = fx.get(currency)
    if series is None: return None
    # Official rule: CF cumulative and 3-month CF use ECOS end rate.
    return end(series, year, quarter) if kind == 'end' else avg(series, year, quarter)

def approved_dryrun_rows(conn):
    src=json.load(open(OUT/'c13_residual32_verdicts_20261026.json'))
    out=[]
    for r in src['rows']:
        if r.get('group')!='FX' or r.get('quarter') not in ('2','3',2,3): continue
        code,y,q,fs,f=r['stock_code'],int(r['year']),int(r['quarter']),r['fs'],r['field']
        raw=r.get('dart_value'); cur=r.get('currency'); db=r.get('db_value'); fg=r.get('fnguide_value')
        if raw is None or not cur: continue
        # Raw Q2/Q3 is cumulative.  Subtract the immediately preceding
        # quarter (Q2 uses Q1; Q3 uses Q2), never always Q1.
        prev_q=previous_quarter(q)
        q1=json.load(__import__('gzip').open(RAW/code/f'{y}_{prev_q}_{fs}.json.gz','rt')) if (RAW/code/f'{y}_{prev_q}_{fs}.json.gz').exists() else []
        prev=next((x for x in q1 if x.get('account_id')==r.get('account_id')),None)
        prev_raw=float(prev['thstrm_amount']) if prev and prev.get('thstrm_amount') not in ('',None) else None
        fx=rates(); current_rate=official_rate(fx,cur,y,q,'end'); prev_rate=official_rate(fx,cur,y,prev_q,'end')
        cum=raw*current_rate if current_rate else None
        three=(raw*current_rate-prev_raw*prev_rate) if raw is not None and prev_raw is not None and current_rate and prev_rate else None
        verdict='DB 오류: 누적 저장' if cum is not None and fg is not None and abs(db-cum)/max(abs(cum),1)<.02 and abs(fg-three)/max(abs(three),1)<.02 else ('DB 오류: 원화 미환산' if cur!='KRW' and db is not None and abs(db-raw)<1 else '미확정')
        if verdict.startswith('DB 오류'):
            out.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':f,'current_value':db,'correction_value':three,'currency':cur,'raw_cumulative':raw,'raw_previous_cumulative':prev_raw,'rate_basis':'ECOS 731Y001 end()','rate_current':current_rate,'rate_previous':prev_rate,'cum_krw':cum,'three_month_krw':three,'fnguide_value':fg,'verdict':verdict,'approval_ref':APPROVAL_REF})
    return out

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref'); a=ap.parse_args()
    if a.apply and a.approval_ref!=APPROVAL_REF: raise SystemExit(f'FAIL-CLOSED: --apply requires approval_ref={APPROVAL_REF}')
    if a.apply: raise SystemExit('FAIL-CLOSED: dry-run only in this session; no DB write permitted')
    c=connect_primary_db(timeout=120,readonly=True); rows=approved_dryrun_rows(c)
    dirty=bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()); commit=subprocess.check_output(['git','rev-parse','--short=7','HEAD'],cwd=ROOT,text=True).strip()
    print(json.dumps({'mode':'dry-run','executed_at':datetime.now().astimezone().isoformat(timespec='seconds'),'git_commit':commit,'git_dirty':dirty,'rows':rows,'count':len(rows)},ensure_ascii=False,default=str))
if __name__=='__main__': main()
