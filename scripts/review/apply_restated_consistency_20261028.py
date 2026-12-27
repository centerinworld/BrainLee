#!/usr/bin/env python3
"""Apply the fixed v2 list only; dry-run by default.

Backup rollback uses the earliest backup row per id; historical duplicate rows
are retained for audit and are never deleted.
"""
from __future__ import annotations
import argparse, hashlib, json, sys
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
INPUT=ROOT/'research_outputs/restated_consistency_candidates_v2_20261028.json'
APPROVAL='user_approved_20261028_restated_consistency_143'
TAG='+restated_consistency_20261028'

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); a=ap.parse_args()
    raw=INPUT.read_bytes(); sha=hashlib.sha256(raw).hexdigest(); data=json.loads(raw)
    rows=data['rows']; rows=[r for r in rows if r.get('correction_value') is not None]
    if len(rows)!=143: raise SystemExit(f'candidate count mismatch: {len(rows)} != 143')
    conn=connect_primary_db(timeout=900,readonly=not a.apply)
    try:
        current=[]; drift=[]
        has_canonical=conn.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_name='canonical_financial_data'").fetchone()[0] > 0
        for r in rows:
            got=conn.execute('SELECT '+r['field']+' FROM financial_data WHERE id=?',(r['id'],)).fetchone()
            if not got: drift.append({**r,'reason':'missing id'}); continue
            canon_bad=False
            if has_canonical:
                cr=conn.execute("SELECT "+r['field']+" FROM canonical_financial_data WHERE source_row_id=?",(r['id'],)).fetchone()
                canon_bad=bool(cr and cr[0] != r['correction_value'])
            if got[0] == r['correction_value']:
                if canon_bad:
                    current.append((r,got[0]))
                continue
            current.append((r,got[0]))
            if got[0] != r['current_value']: drift.append({**r,'db_current':got[0],'reason':'DRIFT'})
        if drift: raise SystemExit(json.dumps({'drift':drift[:10],'drift_count':len(drift)},ensure_ascii=False))
        canonical = conn.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_name='canonical_financial_data'").fetchone()[0] > 0
        canonical_count = 0
        if not a.apply:
            print(json.dumps({'dry_run':True,'approval_ref':APPROVAL,'input_sha256':sha,'rows':len(rows),'would_change':len(current),'already_applied':len(rows)-len(current),'db_writes':0},ensure_ascii=False)); return
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(?))",(APPROVAL,))
        conn.execute("CREATE TABLE IF NOT EXISTS financial_data_backup_restated143_20261028 AS SELECT *, CAST(NULL AS TEXT) AS run_id, CAST(NULL AS TEXT) AS approval_ref FROM financial_data WHERE false")
        run_id='restated_consistency_20261028'
        ids=[r['id'] for r,_ in current]
        conn.executemany("INSERT INTO financial_data_backup_restated143_20261028 SELECT *, ?, ? FROM financial_data WHERE id=? AND NOT EXISTS (SELECT 1 FROM financial_data_backup_restated143_20261028 b WHERE b.id=financial_data.id)",[(run_id,APPROVAL,i) for i in ids])
        now=datetime.now().isoformat(timespec='seconds')
        for r,_ in current:
            if r['current_value'] != r['correction_value']:
                conn.execute('UPDATE financial_data SET '+r['field']+'=?, data_source=COALESCE(data_source,\'\')||? WHERE id=?',(r['correction_value'],TAG,r['id']))
                conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)",(now,'financial_data',f"id={r['id']}",1,'approved restated consistency candidate',str(r['current_value']),str(r['correction_value']),APPROVAL,run_id))
        if canonical:
            conn.execute("CREATE TABLE IF NOT EXISTS canonical_financial_data_backup_restated143_20261028 AS SELECT *, CAST(NULL AS TEXT) AS run_id, CAST(NULL AS TEXT) AS approval_ref FROM canonical_financial_data WHERE false")
            for r,_ in current:
                cr=conn.execute("SELECT id, "+r['field']+" FROM canonical_financial_data WHERE source_row_id=?",(r['id'],)).fetchone()
                if not cr: continue
                if cr[1] != r['correction_value']:
                    conn.execute("INSERT INTO canonical_financial_data_backup_restated143_20261028 SELECT *, ?, ? FROM canonical_financial_data WHERE id=? AND NOT EXISTS (SELECT 1 FROM canonical_financial_data_backup_restated143_20261028 b WHERE b.id=canonical_financial_data.id)",(run_id,APPROVAL,cr[0]))
                    conn.execute("UPDATE canonical_financial_data SET "+r['field']+"=?, data_source=COALESCE(data_source,'')||? WHERE id=?",(r['correction_value'],TAG,cr[0]))
                    conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)",(now,'canonical_financial_data',f"source_row_id={r['id']}",1,'canonical sync for approved restated consistency candidate',str(cr[1]),str(r['correction_value']),APPROVAL,run_id))
                    canonical_count += 1
        bad=[]
        for r,_ in current:
            got=conn.execute('SELECT '+r['field']+' FROM financial_data WHERE id=?',(r['id'],)).fetchone()[0]
            if got != r['correction_value']: bad.append(r['id'])
        if bad: raise RuntimeError(f'readback failed: {bad[:10]}')
        conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)",(now,'audit_memo','restated_consistency_20261028 canonical log correction',0,'141 prior rows at 20:45:58 were canonical synchronization; original rows retained','prior rows remain unchanged','canonical rows were written under a separate table_name; duplicate backup rows retained, rollback uses earliest backup per id',APPROVAL,run_id))
        conn.commit(); print(json.dumps({'applied':True,'run_id':run_id,'approval_ref':APPROVAL,'input_sha256':sha,'backup_table':'financial_data_backup_restated143_20261028','canonical_backup_table':'canonical_financial_data_backup_restated143_20261028' if canonical else None,'readback':len(current),'canonical_updates':canonical_count,'already_applied':len(rows)-len(current),'db_writes':len(current)+canonical_count,'audit_memo':1},ensure_ascii=False))
    finally: conn.close()
if __name__=='__main__': main()
