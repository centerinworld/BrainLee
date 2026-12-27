#!/usr/bin/env python3
"""Read-only timing probe for the per-row protection checks used by P1."""
import argparse, json, time
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from write_protection import protected

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--limit',type=int,default=2800); a=ap.parse_args()
    c=connect_primary_db(readonly=True,timeout=900)
    ids=[r[0] for r in c.execute("SELECT id FROM price_history ORDER BY id DESC LIMIT %s",(a.limit,)).fetchall()]
    t=time.perf_counter(); marked=logged=0
    for rid in ids:
        row=c.execute("SELECT id FROM price_history WHERE id=%s",(rid,)).fetchone()
        marked += int(protected(row))
        logged += int(bool(c.execute("SELECT 1 FROM data_fix_log WHERE table_name ILIKE %s AND scope ILIKE %s LIMIT 1",('%price_history%',f'%id={rid}%')).fetchone()))
    elapsed=time.perf_counter()-t
    print(json.dumps({'read_only':True,'rows':len(ids),'marked':marked,'logged':logged,'seconds':round(elapsed,4),'ms_per_row':round(elapsed*1000/len(ids),4) if ids else None},ensure_ascii=False))
if __name__=='__main__': main()
