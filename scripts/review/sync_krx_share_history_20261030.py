#!/usr/bin/env python3
"""Synchronize KRX daily listed-share counts into the share-history ledger.

Dry-run is the default.  The live path is guarded by an approval reference,
transaction rollback, backup rows, an advisory lock, audit logging and readback.
"""
import argparse, datetime, json, sys, uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db

APPROVAL = 'user_approved_20261030_krx_share_sync'
SOURCE = 'KRX'
LOCK_KEY = 2030103040
BACKUP = 'stock_universe_backup_krx_share_sync_20261030'
MANIFEST = ROOT / 'research_outputs' / 'krx_share_history_sync_inserted_20261030.json'

def change_points(c, since):
    return c.execute("""WITH d AS (
        SELECT stock_code,bas_dt,shares,
               LAG(shares) OVER(PARTITION BY stock_code ORDER BY bas_dt) prev
        FROM stock_price_daily WHERE shares>0 AND bas_dt>=?
    ) SELECT stock_code,bas_dt,shares FROM d
       WHERE prev IS NULL OR ABS(shares-prev)>0.5
       ORDER BY stock_code,bas_dt""", (since,)).fetchall()

def is_valid_share(value):
    return value is not None and float(value) > 0

def needs_history_insert(existing, point):
    return existing is None

def needs_universe_update(current, latest):
    return current is not None and is_valid_share(latest) and abs(float(current)-float(latest)) > 0.5

def build_plan(c, since):
    inserts, skipped, invalid, universe_missing = [], 0, 0, []
    for row in change_points(c, since):
        code, day, shares = row
        if not is_valid_share(shares):
            invalid += 1; continue
        existing = c.execute('SELECT 1 FROM security_share_history WHERE stock_code=? AND effective_from=?', (code, day)).fetchone()
        if needs_history_insert(existing, row):
            inserts.append({'stock_code':code, 'effective_from':day, 'shares_issued':float(shares), 'source':SOURCE})
        else:
            skipped += 1
    max_day = c.execute('SELECT MAX(bas_dt) FROM stock_price_daily WHERE shares>0').fetchone()[0]
    day = datetime.datetime.strptime(str(max_day), '%Y%m%d').date()
    recent_since = (day - datetime.timedelta(days=60)).strftime('%Y%m%d')
    latest_rows = c.execute("""SELECT DISTINCT ON (stock_code) stock_code,bas_dt,shares
        FROM stock_price_daily WHERE shares>0 AND bas_dt>=? ORDER BY stock_code,bas_dt DESC""", (recent_since,)).fetchall()
    updates = []
    for code, day, latest in latest_rows:
        current = c.execute('SELECT shares_issued FROM stock_universe WHERE stock_code=?', (code,)).fetchone()
        if not current:
            first = c.execute('SELECT stock_name,market,MIN(bas_dt) FROM stock_price_daily WHERE stock_code=? AND shares>0 GROUP BY stock_name,market ORDER BY MIN(bas_dt) LIMIT 1', (code,)).fetchone()
            universe_missing.append({'stock_code':code,'stock_name':first[0] if first else None,'market':first[1] if first else None,'krx_first_date':first[2] if first else day})
            continue
        cur = current[0]
        if needs_universe_update(cur, latest):
            updates.append({'stock_code':code, 'effective_date':day, 'current_value':cur, 'krx_value':float(latest)})
    return inserts, skipped, invalid, updates, universe_missing, recent_since

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--since',default='20210101'); ap.add_argument('--apply',action='store_true'); ap.add_argument('--claude-pass-ref'); a=ap.parse_args()
    if a.apply and not a.claude_pass_ref: raise SystemExit('CLAUDE_PASS_REF_REQUIRED')
    c=connect_primary_db(readonly=not a.apply,timeout=900)
    if a.apply: c.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK_KEY,))
    inserts, skipped, invalid, updates, universe_missing, recent_since = build_plan(c, a.since)
    rate_rows=[]
    for x in updates:
        cur=x['current_value']; rate=None if not cur else (x['krx_value']-float(cur))/abs(float(cur))*100
        rate_rows.append({**x,'change_rate_pct':rate})
    rate_rows.sort(key=lambda x: abs(x['change_rate_pct'] or 0), reverse=True)
    out={'mode':'apply' if a.apply else 'dry-run','approval_ref':APPROVAL,'since':a.since,
         'history_inserts':len(inserts),'history_insert_stocks':len(set(x['stock_code'] for x in inserts)),
         'existing_history_keys_skipped':skipped,'invalid_points_ignored':invalid,
         'shares_issued_updates':len(updates),'shares_issued_since':recent_since,
         'universe_missing_count':len(universe_missing),'universe_missing':universe_missing,
         'over_50pct_count':sum(1 for x in rate_rows if abs(x['change_rate_pct'] or 0)>50),
         'over_50pct_examples':rate_rows[:10],'db_writes':0}
    if not a.apply:
        print(json.dumps(out,ensure_ascii=False)); return
    run='krx_share_sync_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10]
    try:
        c.execute(f'CREATE TABLE IF NOT EXISTS {BACKUP} AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM stock_universe WHERE false')
        c.execute(f'INSERT INTO {BACKUP} SELECT u.*, %s FROM stock_universe u WHERE u.stock_code = ANY(%s)', (run,[x['stock_code'] for x in updates]))
        inserted=[]
        for x in inserts:
            c.execute('INSERT INTO security_share_history(stock_code,effective_from,effective_to,shares_issued,quality,source,confidence) VALUES(%s,%s,NULL,%s,%s,%s,%s) ON CONFLICT (stock_code,effective_from) DO NOTHING', (x['stock_code'],x['effective_from'],x['shares_issued'],'observed',SOURCE,0.95))
            inserted.append(x)
        c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,%s,%s,%s,%s,%s,%s)',('security_share_history','KRX daily change-point inserts',len(inserted),'KRX daily shares history','old=absent','new=inserted change points',APPROVAL,run))
        for x in updates:
            c.execute('UPDATE stock_universe SET shares_issued=%s,updated_at=CURRENT_TIMESTAMP WHERE stock_code=%s',(x['krx_value'],x['stock_code']))
            c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('stock_universe',x['stock_code'],'KRX daily shares sync','old='+str(x['current_value']),'new='+str(x['krx_value']),APPROVAL,run))
        for x in updates:
            got=c.execute('SELECT shares_issued FROM stock_universe WHERE stock_code=%s',(x['stock_code'],)).fetchone()[0]
            if got is None or abs(float(got)-x['krx_value'])>0.5: raise RuntimeError('READBACK_FAIL '+x['stock_code'])
        c.commit(); MANIFEST.write_text(json.dumps({'run_id':run,'rows':inserted,'db_writes':len(inserted)},ensure_ascii=False,indent=2),encoding='utf-8')
    except BaseException:
        c.rollback(); raise
    out.update({'run_id':run,'changed':len(updates),'history_inserted':len(inserted),'data_fix_log_rows':len(updates),'readback':len(updates)})
    print(json.dumps(out,ensure_ascii=False))

if __name__=='__main__': main()
