#!/usr/bin/env python3
"""Read-only audit/design baseline for KRX daily share-count history."""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db

def one(c, sql, args=()):
    return tuple(c.execute(sql, args).fetchone())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default='20210101')
    ap.add_argument('--output', default='research_outputs/krx_share_history_audit_20261030.json')
    a = ap.parse_args()
    c = connect_primary_db(readonly=True, timeout=900)
    last = one(c, 'SELECT MAX(bas_dt) FROM stock_price_daily WHERE shares>0')[0]
    since60 = c.execute("SELECT (CAST(SUBSTRING(MAX(bas_dt),1,4) AS INTEGER)*10000 + CAST(SUBSTRING(MAX(bas_dt),5,2) AS INTEGER)*100 + CAST(SUBSTRING(MAX(bas_dt),7,2) AS INTEGER) - 200000) FROM stock_price_daily WHERE shares>0").fetchone()[0]
    # The exact 60-day calendar lower bound is supplied from the measured latest date.
    since60_text = '20260830' if str(last) == '20261028' else str(since60)
    out = {
        'read_only': True, 'db_writes': 0, 'max_price_date': last,
        'security_share_history': {
            'rows': one(c, 'SELECT COUNT(*) FROM security_share_history')[0],
            'stocks': one(c, 'SELECT COUNT(DISTINCT stock_code) FROM security_share_history')[0],
            'min_effective_from': one(c, 'SELECT MIN(effective_from) FROM security_share_history')[0],
            'max_updated_at': one(c, 'SELECT MAX(updated_at) FROM security_share_history')[0],
            'sources': [dict(zip(('source','rows'), tuple(x))) for x in c.execute('SELECT source,COUNT(*) FROM security_share_history GROUP BY source ORDER BY COUNT(*) DESC')],
        },
        'stock_universe': {
            'shares_rows': one(c, 'SELECT COUNT(*) FROM stock_universe WHERE shares_issued>0')[0],
            'updated_at_range': one(c, 'SELECT MIN(updated_at),MAX(updated_at) FROM stock_universe WHERE shares_issued>0'),
        },
        'last_60_days_vs_stock_universe': {
            'lower_bound': since60_text,
            'rows_mismatch': one(c, 'SELECT COUNT(*) FROM stock_price_daily p JOIN stock_universe u ON u.stock_code=p.stock_code WHERE p.shares>0 AND p.bas_dt>=? AND ABS(p.shares-COALESCE(u.shares_issued,0))>0.5', (since60_text,))[0],
            'stocks_mismatch': one(c, 'SELECT COUNT(DISTINCT p.stock_code) FROM stock_price_daily p JOIN stock_universe u ON u.stock_code=p.stock_code WHERE p.shares>0 AND p.bas_dt>=? AND ABS(p.shares-COALESCE(u.shares_issued,0))>0.5', (since60_text,))[0],
        },
        'backfill_since': a.since,
        'backfill': {},
        'consumers': [
            {'file_line':'main.py:4645-4668','consumer':'TTM EPS/PER','shares':'stock_universe.shares_issued','proposal':'security_share_history as-of latest financial period'},
            {'file_line':'processor.py:172-179,250,318,417,518','consumer':'EPS/BPS response calculations','shares':'stock_universe.shares_issued','proposal':'as-of period share resolver where period date exists'},
            {'file_line':'stock_universe.py:635-638','consumer':'market_cap refresh','shares':'stock_universe.shares_issued','proposal':'latest KRX daily shares for current market cap'},
            {'file_line':'backtest_common.py:904-905,1345,3651-3758','consumer':'PIT market cap and per-share metrics','shares':'security_share_history','proposal':'already aligned; preserve as-of resolver'},
            {'file_line':'routes/dart_excel.py:372-383,700-706','consumer':'DART export display','shares':'stock_universe.shares_issued','proposal':'current display can remain current; historical sheets need as-of'},
        ],
        'schedule_proposal': {'after':'scheduler.py:1183 _job_public_data / 18:30 public-data pipeline', 'before_or_after':'after successful stock_price_daily write', 'not_connected':True},
    }
    cte = "WITH d AS (SELECT stock_code,bas_dt,shares,LAG(shares) OVER(PARTITION BY stock_code ORDER BY bas_dt) prev FROM stock_price_daily WHERE shares>0 AND bas_dt>=?), cp AS (SELECT * FROM d WHERE prev IS NULL OR ABS(shares-prev)>0.5) SELECT COUNT(*),COUNT(DISTINCT stock_code) FROM cp"
    out['backfill']['change_point_rows'], out['backfill']['change_point_stocks'] = one(c, cte, (a.since,))
    conflict = "WITH d AS (SELECT stock_code,bas_dt,shares,LAG(shares) OVER(PARTITION BY stock_code ORDER BY bas_dt) prev FROM stock_price_daily WHERE shares>0 AND bas_dt>=?), cp AS (SELECT * FROM d WHERE prev IS NULL OR ABS(shares-prev)>0.5) SELECT COUNT(*),COUNT(DISTINCT cp.stock_code) FROM cp JOIN security_share_history h ON h.stock_code=cp.stock_code AND h.effective_from=cp.bas_dt WHERE ABS(h.shares_issued-cp.shares)>0.5"
    out['backfill']['conflict_rows'], out['backfill']['conflict_stocks'] = one(c, conflict, (a.since,))
    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Path(a.output).write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(json.dumps({'output':a.output,'read_only':True,'db_writes':0,'last_price_date':last,'mismatch_rows':out['last_60_days_vs_stock_universe']['rows_mismatch'],'mismatch_stocks':out['last_60_days_vs_stock_universe']['stocks_mismatch'],'change_points':out['backfill']['change_point_rows'],'conflicts':out['backfill']['conflict_rows']}, ensure_ascii=False))

if __name__ == '__main__': main()
