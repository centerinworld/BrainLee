"""Guarded deletion of wrong duplicate ledger rows (same business key). Dry-run is default and rolls back.

Input: a keep-one plan (research_outputs/plan_20261120/DEDUP/delete_plan_keep_one_v2.json), where each group
names keep_id, delete_ids and the per-row snapshot score. Every row to delete must still exist, must share the
business key with keep_id, must not be referenced by canonical_* source_row_id, and must still hold the values
recorded in the plan for the differing columns. Deleted rows are copied to a backup table first.
"""
import argparse, hashlib, json, math, sys, uuid
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_compat import connect_primary_db
from fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
from scripts.review.apply_cell_fixes import approval_exists

TABLES = {'financial_data': 'canonical_financial_data', 'cash_flow_data': 'canonical_cashflow_data'}
KEY = ('stock_code', 'year', 'quarter', 'is_annual', 'report_type')


def plan_hash(groups):
    return hashlib.sha256(json.dumps(groups, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _num(v):
    try:
        f = float(v)
        return None if math.isnan(f) else f
    except (TypeError, ValueError):
        return None


def _same(a, b):
    a, b = _num(a), _num(b)
    return a == b if (a is not None and b is not None) else (a is None and b is None)


def check_group(c, g, snapshots):
    t = g['table']
    assert t in TABLES, 'table_not_allowed'
    assert g['keep_id'] and g['delete_ids'] and g['keep_id'] not in g['delete_ids'], 'bad_group'
    ids = [g['keep_id'], *g['delete_ids']]
    cols = ', '.join(KEY + tuple(g['diff_cols']))
    rows = {r[0]: r for r in c.execute(f'SELECT id, {cols} FROM {t} WHERE id = ANY(%s)', (ids,)).fetchall()}
    assert set(rows) == set(ids), 'row_missing'
    keep_key = tuple(rows[g['keep_id']][1:1 + len(KEY)])
    for i in g['delete_ids']:
        assert tuple(rows[i][1:1 + len(KEY)]) == keep_key, 'business_key_mismatch'
        ref = c.execute(f'SELECT 1 FROM {TABLES[t]} WHERE source_row_id=%s LIMIT 1', (i,)).fetchone()
        assert ref is None, f'referenced_by_{TABLES[t]}'
        snap = snapshots.get((t, i))
        assert snap is not None, 'snapshot_missing'  # fail closed: every deleted row needs its reviewed snapshot
        for k, col in enumerate(g['diff_cols']):
            assert _same(rows[i][1 + len(KEY) + k], snap.get(col)), 'value_drift'
    return keep_key


def run(path, expected_hash, approval_ref, apply=False, conflicts=None):
    if not conflicts:
        raise AssertionError('conflicts_snapshot_required')
    doc = json.loads(Path(path).read_text())
    groups = doc['groups']
    h = plan_hash(groups)
    assert h.startswith(expected_hash), 'plan_hash_mismatch'
    if apply and not approval_exists(approval_ref):
        raise AssertionError('approval_not_found_or_not_approved')
    snapshots = {}
    for g in json.loads(Path(conflicts).read_text()):
        for r in g['rows']:
            snapshots[(g['table'], r['id'])] = r
    run_id = 'dedup_delete_' + uuid.uuid4().hex[:12]
    tail = ''.join(ch if ch.isalnum() else '_' for ch in approval_ref)[-20:]
    c = connect_primary_db(readonly=False, timeout=900); locked = False
    try:
        acquire_global_write_lock(c); locked = True
        c.execute('BEGIN')
        deleted = {t: 0 for t in TABLES}; backups = {}
        for t in TABLES:
            ids = [i for g in groups if g['table'] == t for i in g['delete_ids']]
            if not ids:
                continue
            name = f'{t}_dedup_bk_{datetime.now():%Y%m%d}_{tail}'
            if apply and c.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s", (name,)).fetchone():
                raise AssertionError('backup_exists')
            c.execute(f"CREATE {'TABLE' if apply else 'TEMP TABLE'} {name} AS SELECT * FROM {t} WHERE id = ANY(%s)", (ids,))
            assert c.execute(f'SELECT count(*) FROM {name}').fetchone()[0] == len(ids), 'backup_count'
            backups[t] = name
        for g in groups:
            check_group(c, g, snapshots)
            for i in g['delete_ids']:
                n = c.execute(f"DELETE FROM {g['table']} WHERE id=%s", (i,)).rowcount
                assert n == 1, 'rowcount_mismatch'
                deleted[g['table']] += 1
                c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(%s,%s,%s,1,%s,%s,%s,%s,%s)',
                          (datetime.now(timezone.utc).isoformat(), g['table'], f"{g['table']}/{i}/row", 'dedup_delete_keep_one', 'row', 'deleted',
                           f"{approval_ref}; keep={g['keep_id']}; backup={backups[g['table']]}", run_id))
        for g in groups:
            assert c.execute(f"SELECT 1 FROM {g['table']} WHERE id=%s", (g['keep_id'],)).fetchone(), 'keep_missing'
            assert not c.execute(f"SELECT 1 FROM {g['table']} WHERE id = ANY(%s)", (g['delete_ids'],)).fetchone(), 'delete_readback'
        if apply:
            c.commit()
        else:
            c.rollback()
        return {'mode': 'apply' if apply else 'dry-run', 'run_id': run_id, 'plan_hash': h, 'groups': len(groups), 'deleted': deleted,
                'backup_tables': backups, 'rollback': not apply, 'db_writes': 0 if not apply else sum(deleted.values()) * 2}
    except Exception:
        c.rollback(); raise
    finally:
        if locked:
            try:
                release_global_write_lock(c)
            except Exception:
                pass
        c.close()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('plan_json'); ap.add_argument('--plan-hash', required=True); ap.add_argument('--approval-ref', required=True)
    ap.add_argument('--conflicts', required=True, help='conflicts.json snapshot for value-drift checks'); ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    print(json.dumps(run(a.plan_json, a.plan_hash, a.approval_ref, a.apply, a.conflicts), ensure_ascii=False))
