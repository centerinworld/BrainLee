#!/usr/bin/env python3
from __future__ import annotations
import datetime as dt, hashlib, json, sys
from pathlib import Path

ROOT = Path('/Volumes/Realtek_NVME/stock_dashboard/runtime')
INPUT = ROOT / 'research_outputs/sessionC_da_revert_v6_20261104.json'
OUT = ROOT / 'research_outputs/sessionC_da_revert_v6_20261104.json'
RUN_ID = 'da_revert_20261104_v6'
APPROVAL = 'da_revert_20261104_v6'
BACKUP_SRC = 'cash_flow_data_backup_20261103_da_v4'
BACKUP_NEW = 'cash_flow_data_backup_20261104_da_revert_v6'
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock

def same(a, b):
    return (a is None and b is None) or (a is not None and b is not None and float(a) == float(b))

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else '--dry-run'
    if mode not in ('--dry-run', '--apply'):
        raise SystemExit('usage: --dry-run|--apply')
    generated = dt.datetime.now(dt.timezone.utc).isoformat()
    blob = INPUT.read_bytes()
    doc = json.loads(blob)
    candidates = doc['candidates']
    if doc.get('candidate_hash') != '64ed5ff613eb61192837b9dede6fe2969be50354e584f31d009de0b7bb0ecdd9':
        raise RuntimeError('candidate_hash mismatch')
    if len(candidates) != 419 or doc['counts'].get('candidate_restore_depreciation') != 419:
        raise RuntimeError('candidate count mismatch')
    if any(x.get('op') != 'restore_from_backup' or x.get('column') != 'depreciation' or x.get('backup_table') != BACKUP_SRC for x in candidates):
        raise RuntimeError('candidate shape mismatch')
    c = connect_primary_db(readonly=(mode == '--dry-run'), timeout=900)
    if mode == '--apply':
        acquire_global_write_lock(c)
    ids = [int(x['row_id']) for x in candidates]
    if len(set(ids)) != len(ids):
        raise RuntimeError('duplicate row_id')
    marks = ','.join(['%s'] * len(ids))
    rows = c.execute(f'''SELECT c.id,c.depreciation,b.id,b.depreciation
                         FROM cash_flow_data c JOIN {BACKUP_SRC} b ON b.id=c.id
                         WHERE c.id IN ({marks}) ORDER BY c.id''', ids).fetchall()
    by_id = {int(r[0]): r for r in rows}
    if set(by_id) != set(ids):
        raise RuntimeError('missing current/backup row')
    for x in candidates:
        r = by_id[int(x['row_id'])]
        if not same(r[1], x['before']) or not same(r[3], x['after']) or int(r[2]) != int(x['backup_row_id']):
            raise RuntimeError(f'precondition mismatch row {x["row_id"]}')
    if mode == '--dry-run':
        obj = dict(doc)
        obj.update({'generated_at': generated, 'db_writes': 0, 'read_only': True,
                    'dry_run': {'mode':'dry-run','op':'restore_from_backup','candidate_cells':419,
                                'preconditions':'419/419 current=before, backup=after, row ids match',
                                'new_backup_table': BACKUP_NEW, 'readback':'not executed'},
                    'modified_files':[str(OUT)]})
        OUT.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps({'mode':'dry-run','candidate_cells':419,'db_writes':0}, ensure_ascii=False))
        return
    # One transaction: create fresh backup, apply, read back every cell, then log.
    try:
        c.execute(f'DROP TABLE IF EXISTS {BACKUP_NEW}')
        c.execute(f'''CREATE TABLE {BACKUP_NEW} AS
                      SELECT * FROM cash_flow_data WHERE id IN ({marks})''', ids)
        n = c.execute(f'''UPDATE cash_flow_data c SET depreciation=b.depreciation, updated_at=NOW()
                          FROM {BACKUP_SRC} b WHERE c.id=b.id AND c.id IN ({marks})''', ids).rowcount
        if n != 419:
            raise RuntimeError(f'updated {n}, expected 419')
        check = c.execute(f'''SELECT count(*) FROM cash_flow_data c JOIN {BACKUP_SRC} b ON b.id=c.id
                              WHERE c.id IN ({marks}) AND c.depreciation IS NOT DISTINCT FROM b.depreciation''', ids).fetchone()[0]
        if int(check) != 419:
            raise RuntimeError(f'readback mismatch {check}')
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        c.execute('''INSERT INTO data_fix_log
          (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
          (now, 'cash_flow_data', 'depreciation/419-cells', 419,
           'restore_from_backup: current depreciation == approved candidate before; backup value restored',
           '419 wrong after-values from approved candidate JSON',
           '419 values restored from cash_flow_data_backup_20261103_da_v4',
          f'approval_ref={APPROVAL}; input=sessionC_da_revert_v6_20261104.json', RUN_ID))
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        if mode == '--apply':
            try:
                release_global_write_lock(c)
            except Exception:
                pass
    obj = dict(doc)
    obj.update({'generated_at': generated, 'db_writes': 421, 'read_only': False,
                'dry_run': {'mode':'apply','op':'restore_from_backup','candidate_cells':419,
                            'new_backup_table':BACKUP_NEW,'readback_mismatch':0,
                            'data_fix_log_rows':1}, 'modified_files':[str(OUT)]})
    OUT.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'mode':'apply','candidate_cells':419,'db_writes':421,'readback_mismatch':0}, ensure_ascii=False))

if __name__ == '__main__':
    main()
