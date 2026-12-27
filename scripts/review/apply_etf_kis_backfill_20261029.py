#!/usr/bin/env python3
"""Apply the approved, hashed ETF KIS raw backfill plan."""
from __future__ import annotations
import argparse, hashlib, json, sys
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

APPROVAL="user_approved_20261028_etf_backfill_75091"
PLAN=ROOT/"research_outputs/etf_kis_backfill_plan_20261029.json"

def sha256(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def readonly_overlap_gate(rows):
    """Pure equivalent of the splice checks; gate_price_batch persists quarantine."""
    from price_integrity import invalid_ohlcv
    return bool(rows) and not any(invalid_ohlcv(*r[1:6]) for r in rows)

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref',default=''); ap.add_argument('--plan',default=str(PLAN)); a=ap.parse_args()
    path=Path(a.plan); expected=sha256(path); doc=json.loads(path.read_text())
    rows=doc.get('rows',[])
    if doc.get('planned_rows') != len(rows): raise SystemExit('plan row count mismatch')
    if a.apply and a.approval_ref != APPROVAL: raise SystemExit('exact approval-ref required: '+APPROVAL)
    c=connect_primary_db(timeout=3600,readonly=not a.apply)
    try:
        # Revalidate all planned rows and the five-day splice seam immediately before apply.
        accepted=[]; rejected=[]; by_code={}
        for r in rows:
            old=c.execute('SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?',(r['stock_code'],r['date'])).fetchone()
            if old is not None:
                rejected.append({**r,'reason':'already_present'}); continue
            by_code.setdefault(r['stock_code'],[]).append(r)
        from price_integrity import gate_price_batch
        for code, code_rows in by_code.items():
            first=min(r['date'] for r in code_rows)
            seam=c.execute('SELECT date,open,high,low,close,volume FROM price_history WHERE stock_code=? AND date<? ORDER BY date DESC LIMIT 5',(code,first)).fetchall()
            raw_batch=[(x[0],x[1],x[2],x[3],x[4],x[5]) for x in reversed(seam)]
            raw_batch += [(r['date'],r['open'],r['high'],r['low'],r['close'],r['volume']) for r in code_rows]
            # Historical ETF backfill is not a live-day ingest; use a sentinel
            # date so the gate cannot write provisional markers during dry-run
            # or apply.  The plan itself is bounded through 2026-10-28.
            gate_ok = (readonly_overlap_gate(raw_batch) if not a.apply else
                       gate_price_batch(c,code,raw_batch,'kis_etf_backfill_20261029',today='2099-12-31',provisional_days=0))
            if not gate_ok:
                rejected.extend({**r,'reason':'overlap_or_price_gate_rejected'} for r in code_rows); continue
            accepted.extend(code_rows)
        result={'plan_sha256':expected,'planned':len(rows),'accepted':len(accepted),'rejected':len(rejected),'rejected_sample':rejected[:100],'db_write_statements':0 if not a.apply else 'pending'}
        if not a.apply:
            print(json.dumps(result,ensure_ascii=False)); return
        if not accepted:
            print(json.dumps({**result,'changed':0,'run_id':None},ensure_ascii=False)); return
        run_id='etf_kis_backfill_20261029_'+datetime.now().strftime('%Y%m%d_%H%M%S'); now=datetime.now().isoformat(timespec='seconds')
        c.execute("SELECT pg_advisory_xact_lock(hashtext('etf_kis_backfill_20261029'))")
        c.executemany('''INSERT INTO price_history_fix_backup(run_id,stock_code,date,old_open,old_high,old_low,old_close,old_volume,new_open,new_high,new_low,new_close,new_volume,reason,fixed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',[(run_id,r['stock_code'],r['date'],None,None,None,None,None,r['open'],r['high'],r['low'],r['close'],r['volume'],'ETF KIS raw backfill; approval='+a.approval_ref,now) for r in accepted])
        c.executemany('''INSERT INTO price_history(stock_code,date,open,high,low,close,volume,trade_amount) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(stock_code,date) DO NOTHING''',[(r['stock_code'],r['date'],r['open'],r['high'],r['low'],r['close'],r['volume'],None) for r in accepted])
        changed=c.execute("SELECT COUNT(*) FROM price_history_fix_backup WHERE run_id=?",(run_id,)).fetchone()[0]
        c.execute("SELECT setval('data_fix_log_id_seq',(SELECT COALESCE(MAX(id),0) FROM data_fix_log))")
        c.execute('''INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)''',(now,'price_history','ETF KIS 2026-06-08~2026-10-28 backfill',changed,'KIS FID_ORG_ADJ_PRC=1; plan_sha256='+expected,'old rows absent','KIS raw daily; approval='+a.approval_ref,'scripts/review/apply_etf_kis_backfill_20261029.py',run_id))
        bad=c.execute('SELECT COUNT(*) FROM (SELECT 1 FROM price_history p JOIN price_history_fix_backup b ON b.run_id=? AND b.stock_code=p.stock_code AND b.date=p.date WHERE p.open<>b.new_open OR p.high<>b.new_high OR p.low<>b.new_low OR p.close<>b.new_close OR p.volume<>b.new_volume) x',(run_id,)).fetchone()[0]
        if bad: raise RuntimeError(f'readback failed: {bad}')
        c.commit(); print(json.dumps({**result,'changed':changed,'run_id':run_id,'readback':changed,'data_fix_log':'1','rerun_expected_changed':0},ensure_ascii=False))
    except Exception:
        if a.apply: c.rollback()
        raise
    finally: c.close()
if __name__=='__main__': main()
