#!/usr/bin/env python3
"""Dry-run registration planner; no schema or row writes."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.build_field_verification_20261003 import FIELDS, UNVERIFIABLE_DDL, UNVERIFIABLE_REASON_CODES, validate_unverifiable_evidence
from scripts.review.build_field_verification_20261003 import load_unverifiable_cells
from scripts.review.apply_cell_fixes import approval_exists
from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
from unverifiable_field_contract import UNVERIFIABLE_CATEGORIES, validate_category

# Registration scope is deliberately narrower than the schema's full reason
# code set.  ACCOUNT_NOT_DISCLOSED is evidence-backed by the local raw filing
# and uses the same registration contract as the three original categories.
REGISTRATION_REASON_CODES = frozenset({
    *UNVERIFIABLE_CATEGORIES,
    'UNVERIFIABLE_FX_BASIS', 'UNVERIFIABLE_SOURCE_INCONSISTENT',
})
KPI_FIELDS = frozenset(FIELDS)
def _reason_constraint_sql():
 vals=','.join("'%s'"%x for x in sorted(UNVERIFIABLE_REASON_CODES))
 return f"CHECK (reason_code IN ({vals}))"
def _ensure_reason_constraint(c):
 name='financial_field_unverifiable_reason_code_check'
 old=c.execute("SELECT 1 FROM pg_constraint WHERE conrelid='financial_field_unverifiable'::regclass AND conname=%s",(name,)).fetchone()
 if old:
  c.execute(f'ALTER TABLE financial_field_unverifiable DROP CONSTRAINT {name}')
 c.execute(f'ALTER TABLE financial_field_unverifiable ADD CONSTRAINT {name} {_reason_constraint_sql()}')
 return bool(old)
def main():
 p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('--apply',action='store_true');p.add_argument('--approval-ref');p.add_argument('--plan-only',action='store_true');a=p.parse_args()
 d=json.loads(Path(a.input).read_text())
 source_rows=d['registration_targets']
 unknown_fields=sorted({str(r.get('field')) for r in source_rows if r.get('field') not in KPI_FIELDS})
 if unknown_fields:
  raise SystemExit('UNKNOWN_KPI_FIELD: ' + ', '.join(unknown_fields))
 for r in source_rows:
  if r.get('reason_code') in UNVERIFIABLE_CATEGORIES:
   validate_category(r['reason_code'])
 unknown=sorted({str(r.get('reason_code')) for r in source_rows if r.get('reason_code') not in REGISTRATION_REASON_CODES})
 if unknown:
  raise SystemExit('UNKNOWN_REASON_CODE: ' + ', '.join(unknown))
 rows=[r for r in source_rows if r.get('reason_code') in REGISTRATION_REASON_CODES]
 if len(rows) != len(source_rows):
  raise SystemExit(f'REGISTRATION_TARGET_FILTER_MISMATCH: {len(rows)} != {len(source_rows)}')
 raw=json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode();h=hashlib.sha256(raw).hexdigest()
 if a.plan_only:
  for r in rows:
   if not validate_unverifiable_evidence(r['reason_code'], r['evidence']): raise SystemExit('EVIDENCE_INVALID')
  print(json.dumps({'mode':'dry-run-plan','db_writes':0,'planned_rows':len(rows),'registration_hash':h,'rollback':True},ensure_ascii=False)); return
 if not a.apply:
  c=connect_primary_db(timeout=60,readonly=False); c.execute('BEGIN');
  try:
   c.execute(UNVERIFIABLE_DDL.replace('CREATE TABLE financial_field_unverifiable', 'CREATE TABLE IF NOT EXISTS financial_field_unverifiable', 1))
   # Dry-run may rehearse the CHECK migration, but the enclosing transaction rolls it back.
   _ensure_reason_constraint(c)
   cols=[r[0] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='financial_field_unverifiable' ORDER BY ordinal_position").fetchall()]
   expected=['id','stock_code','year','quarter','report_type','field','reason_code','evidence','approved_basis','approval_ref','run_id','created_at']
   if cols != expected: raise SystemExit('SCHEMA_MISMATCH:'+repr(cols))
   existing=[tuple(r[:5]) for r in c.execute('SELECT stock_code,year,quarter,report_type,field FROM financial_field_unverifiable').fetchall()]
   overlaps=[]; exception_overlaps=[]
   for r in rows:
    if not validate_unverifiable_evidence(r['reason_code'],r['evidence']): raise SystemExit('EVIDENCE_INVALID')
    key=tuple(r[k] for k in ('stock_code','year','quarter','report_type','field'))
    if key in existing: overlaps.append(key)
    if c.execute('SELECT 1 FROM financial_field_exception WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s',key).fetchone(): exception_overlaps.append(key)
   if overlaps: raise SystemExit('OVERLAP_EXCEPTION:'+str(overlaps))
   if exception_overlaps: raise SystemExit('OVERLAP_FINANCIAL_FIELD_EXCEPTION:'+str(exception_overlaps))
   run='dryrun_unverifiable_20261107';approval='unverifiable_20261107_v5e'
   inserted=0
   for r in rows:
    k=tuple(r[x] for x in ('stock_code','year','quarter','report_type','field'))
    c.execute('INSERT INTO financial_field_unverifiable(stock_code,year,quarter,report_type,field,reason_code,evidence,approved_basis,approval_ref,run_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(*k,r['reason_code'],json.dumps(r['evidence'],ensure_ascii=False),r['approved_basis'],approval,run));inserted+=1
   rb=[]
   for r in rows:
    k=tuple(r[x] for x in ('stock_code','year','quarter','report_type','field'))
    rb.append(c.execute('SELECT stock_code,year,quarter,report_type,field,reason_code,approved_basis,approval_ref,run_id FROM financial_field_unverifiable WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s',k).fetchone())
   loaded=load_unverifiable_cells(c);loaded_keys=set(loaded)
   assert inserted == len(rows), f'PLANNED_INSERT_MISMATCH:{inserted}!={len(rows)}'
   c.rollback();print(json.dumps({'mode':'dry-run','db_writes':0,'columns':cols,'planned_rows':len(rows),'existing_rows':len(existing),'inserted':inserted,'readback':sum(x is not None for x in rb),'readback_field_match':all(x and x[5] == r['reason_code'] and x[6]==r['approved_basis'] for x,r in zip(rb,rows)),'exception_overlap':len(exception_overlaps),'unverifiable_overlap_before_insert':len(overlaps),'loaded_keys':len(loaded_keys & {tuple(r[x] for x in ('stock_code','year','quarter','report_type','field')) for r in rows}),'registration_hash':h,'rollback':True},ensure_ascii=False))
  finally:
   try:c.close()
   except Exception:pass
  return
 if not a.approval_ref: raise SystemExit('APPROVAL_REF_REQUIRED')
 if not approval_exists(a.approval_ref): raise SystemExit('APPROVAL_NOT_FOUND')
 c=connect_primary_db(timeout=120,readonly=False); locked=False
 try:
  acquire_global_write_lock(c); locked=True; c.execute('BEGIN')
  c.execute(UNVERIFIABLE_DDL.replace('CREATE TABLE financial_field_unverifiable', 'CREATE TABLE IF NOT EXISTS financial_field_unverifiable', 1))
  expected=['id','stock_code','year','quarter','report_type','field','reason_code','evidence','approved_basis','approval_ref','run_id','created_at']
  constraint_changed=_ensure_reason_constraint(c)
  cols=[r[0] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='financial_field_unverifiable' ORDER BY ordinal_position").fetchall()]
  if cols != expected: raise SystemExit('SCHEMA_MISMATCH:'+repr(cols))
  run='unverifiable_register_'+__import__('datetime').datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+h[:10]; inserted=[]
  for r in rows:
   if not validate_unverifiable_evidence(r['reason_code'],r['evidence']): raise SystemExit('EVIDENCE_INVALID')
   k=tuple(r[x] for x in ('stock_code','year','quarter','report_type','field'))
   if c.execute('SELECT 1 FROM financial_field_exception WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s',k).fetchone(): raise SystemExit('OVERLAP_FINANCIAL_FIELD_EXCEPTION')
   old=c.execute('SELECT id FROM financial_field_unverifiable WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s',k).fetchone()
   if old: continue
   rid=c.execute('INSERT INTO financial_field_unverifiable(stock_code,year,quarter,report_type,field,reason_code,evidence,approved_basis,approval_ref,run_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id',(*k,r['reason_code'],json.dumps(r['evidence'],ensure_ascii=False),r['approved_basis'],a.approval_ref,run)).fetchone()[0]; inserted.append((rid,k))
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_field_unverifiable',f'financial_field_unverifiable/{rid}/register','unverifiable registration','NULL','registered',a.approval_ref,run))
  rb=sum(c.execute('SELECT 1 FROM financial_field_unverifiable WHERE id=%s AND approval_ref=%s',(rid,a.approval_ref)).fetchone() is not None for rid,_ in inserted)
  if constraint_changed:
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_field_unverifiable','financial_field_unverifiable/check_constraint','reason_code CHECK migration','old constraint','UNVERIFIABLE_REASON_CODES','approval_ref='+a.approval_ref,run))
  c.commit();print(json.dumps({'mode':'apply','inserted':len(inserted),'readback':rb,'constraint_changed':constraint_changed,'run_id':run,'approval_ref':a.approval_ref},ensure_ascii=False))
 finally:
  if locked:
   try: release_global_write_lock(c)
   except Exception: pass
  try:c.close()
  except Exception:pass
if __name__=='__main__':main()
