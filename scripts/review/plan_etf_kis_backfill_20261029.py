#!/usr/bin/env python3
"""Read-only PostgreSQL plan for the approved ETF KIS raw backfill."""
from __future__ import annotations
import csv, json, sys
from datetime import date, timedelta, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/kis_raw_daily')
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db


def market_days(start, end):
    out=[]; d=start
    while d<=end:
        if d.weekday()<5: out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def main():
    c=connect_primary_db(readonly=True, timeout=600)
    try:
        latest=str(c.execute("SELECT MAX(date) FROM price_history WHERE stock_code='^KS11' AND close>0").fetchone()[0])[:10]
        codes=[str(r[0]) for r in c.execute("""SELECT h.stock_code FROM security_master_history h
            LEFT JOIN price_history p ON p.stock_code=h.stock_code
            WHERE h.is_etf_etn=1 AND h.security_type='ETF' AND h.effective_to IS NULL
            GROUP BY h.stock_code HAVING MAX(COALESCE(p.date,'1900-01-01')) <= '2026-06-05'
            ORDER BY h.stock_code""").fetchall()]
        days=market_days(date.fromisoformat('2026-06-08'), date.fromisoformat(latest))
        planned=[]; rejected=[]; overlap_bad=[]
        for code in codes:
            p=RAW/f'{code}.json'
            raw=json.loads(p.read_text()) if p.exists() else {}
            raw={str(k)[:10]:v for k,v in raw.items()}
            missing=[]
            for d in days:
                if d not in raw: continue
                if c.execute('SELECT 1 FROM price_history WHERE stock_code=? AND date=?',(code,d)).fetchone(): continue
                v=raw[d]
                if any(float(v.get(k) or 0)<=0 for k in ('open','high','low','close')):
                    rejected.append({'stock_code':code,'date':d,'reason':'invalid_or_suspended_ohlc'}); continue
                missing.append((d,v))
            if not missing: continue
            first=missing[0][0]
            overlap=c.execute("""SELECT p.date,p.open,p.high,p.low,p.close,p.volume FROM price_history p
                WHERE p.stock_code=? AND p.date<? ORDER BY p.date DESC LIMIT 5""",(code,first)).fetchall()
            ok=True
            for od,oo,oh,ol,oc,ov in overlap:
                rv=raw.get(str(od)[:10])
                if not rv or any(abs(float(a or 0)-float(b or 0))>0.5 for a,b in zip((oo,oh,ol,oc,ov),(rv.get('open'),rv.get('high'),rv.get('low'),rv.get('close'),rv.get('volume')))):
                    ok=False; overlap_bad.append({'stock_code':code,'date':str(od)[:10]}); break
            for d,v in missing:
                item={'stock_code':code,'date':d,'open':v.get('open'),'high':v.get('high'),'low':v.get('low'),'close':v.get('close'),'volume':v.get('volume'),'overlap_ok':ok}
                (planned if ok else rejected).append(item if ok else {**item,'reason':'overlap_mismatch'})
        result={'generated_at':datetime.now().astimezone().isoformat(),'mode':'read_only_dry_run','source':'KIS FID_ORG_ADJ_PRC=1','codes':len(codes),'latest_day':latest,'planned_rows':len(planned),'rejected_rows':len(rejected),'overlap_bad_codes':len({x['stock_code'] for x in overlap_bad}),'rows':planned,'rejected_sample':rejected[:100]}
        out=ROOT/'research_outputs/etf_kis_backfill_plan_20261029.json'; out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        with (ROOT/'research_outputs/etf_kis_backfill_plan_20261029.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=('stock_code','date','open','high','low','close','volume','overlap_ok'));w.writeheader();w.writerows(planned)
        print(json.dumps({k:result[k] for k in ('codes','latest_day','planned_rows','rejected_rows','overlap_bad_codes')},ensure_ascii=False))
    finally:c.close()

if __name__=='__main__': main()
