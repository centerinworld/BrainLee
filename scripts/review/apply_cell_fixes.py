"""Generic guarded financial cell fixer. Dry-run is default and rolls back."""
import argparse,hashlib,json,re,sqlite3,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(Path(__file__).resolve().parent))
from db_compat import connect_primary_db
from fixlog_concurrency import acquire_global_write_lock,release_global_write_lock
from write_protection import safe_update
from scripts.review import da_evidence
TABLES={'financial_data':{'revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity','total_shares','eps','depreciation_amortization','gross_profit','cost_of_sales','pretax_income','tax_expense','interest_expense','discontinued_ops_income'},'cash_flow_data':{'operating_cf','investing_cf','financing_cf','operating_cf_q','investing_cf_q','financing_cf_q','capex','capex_q','depreciation','depreciation_q','depreciation_amortization'},'corporate_action_events':{'backward_price_factor','adjustment_status'},'price_jump_audit':{'classification'}}
ADJUSTMENT_STATUS_VALUES={'factor_confirmed','review_required','not_price_adjusting','superseded_by_ex_date'}
PRICE_JUMP_CLASSIFICATIONS={'confirmed_corporate_action','corporate_action_pending_confirmation','ratio_mismatch','no_disclosure','non_equity','other'}
def sha256(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def candidate_hash(rows):return hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
def new_run_id():
    """Return one immutable audit run ID for each invocation."""
    return f"apply_cell_fixes_{uuid.uuid4()}"
def approval_exists(approval_ref, db_path='/Volumes/Realtek_NVME/stock_dashboard/agent_orchestrator/agent_bus.db'):
 with sqlite3.connect(f'file:{db_path}?mode=ro',uri=True) as db:
  row=db.execute("SELECT decision FROM approvals WHERE approval_ref=? ORDER BY id DESC LIMIT 1",(approval_ref,)).fetchone()
  return bool(row and row[0]=='approve')
def ledger_fingerprint(conn,table,exclude_ids):
 cols=[r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position",(table,)).fetchall()]
 wanted=['id','stock_code','event_date','year','quarter','is_annual','report_type']+sorted(TABLES[table])
 cols=[x for x in wanted if x in cols]
 if table=='price_jump_audit':
  keys=list(exclude_ids); clauses=[];params=[]
  for stock_code,event_date in keys: clauses.append('(stock_code=%s AND event_date=%s)');params.extend((stock_code,event_date))
  where='WHERE NOT ('+' OR '.join(clauses)+')' if clauses else ''
  # price_jump_audit has no surrogate id; its stable ledger key is the
  # composite business key.  Keep the id-based ordering only for tables that
  # actually expose id (the branch below).
  rows=conn.execute(f"SELECT {','.join(cols)} FROM {table} {where} ORDER BY stock_code, event_date",tuple(params)).fetchall()
 else:
  ids=list(exclude_ids) or [-1]
  rows=conn.execute(f"SELECT {','.join(cols)} FROM {table} WHERE NOT (id=ANY(%s)) ORDER BY id",(ids,)).fetchall()
 return hashlib.sha256(json.dumps([list(x) for x in rows],default=str,separators=(',',':')).encode()).hexdigest()
def null_eq(a,b):
 if a is None or b is None:return a is None and b is None
 try:
  fa,fb=float(a),float(b)
  return fa==fb or (fa!=fa and fb!=fb)  # NaN cells (11-17 restated *_q) must be fixable
 except (TypeError,ValueError):return a==b

def validate_external_direction(r):
    """Reject a fix when every comparable external source favors ``before``."""
    evidence = r.get('evidence') if isinstance(r.get('evidence'), dict) else {}
    override = evidence.get('external_noncomparable_reason')
    if not override:
        override = r.get('external_noncomparable_reason')
    if isinstance(override, str) and override.strip():
        return
    sources = []
    for name in ('fnguide_value', 'naver_value', 'daum_value'):
        if name in evidence:
            value = evidence[name]
        elif name in r:
            value = r[name]
        else:
            continue
        try:
            before, after, external = float(r['before']), float(r['after']), float(value)
        except (KeyError, TypeError, ValueError):
            continue
        if any(v != v for v in (before, after, external)):
            continue
        sources.append((name, abs(external - before), abs(external - after)))
    if sources and all(before_distance < after_distance for _, before_distance, after_distance in sources):
        raise AssertionError('external_closer_to_before')

def validate_row(r):
 assert r.get('table') in TABLES and r.get('field') in TABLES[r['table']], 'not_whitelisted'
 if r.get('table')=='corporate_action_events' and r.get('field')=='adjustment_status':assert r.get('after') in ADJUSTMENT_STATUS_VALUES,'invalid_adjustment_status'
 if r.get('table')=='price_jump_audit' and r.get('field')=='classification':assert r.get('after') in PRICE_JUMP_CLASSIFICATIONS,'invalid_price_jump_classification'
 if r.get('table')=='price_jump_audit': assert r.get('stock_code') and r.get('event_date'),'price_jump_key_required'
 assert r.get('op')=='UPDATE', 'unsupported_op'
 for k in ('before','after','source','as_of'):assert k in r,k
 assert r.get('rcept_no') not in (None,'UNKNOWN') or r.get('krx_as_of') not in (None,'UNKNOWN'), 'evidence_required'
 validate_external_direction(r)
def row_where(r):
 if r.get('table')=='price_jump_audit': return 'stock_code=%s AND event_date=%s',(r['stock_code'],r['event_date'])
 return 'id=%s',(r['row_id'],)
def row_scope(r):
 """Stable audit/idempotency scope for both surrogate and business-key rows."""
 if r.get('table')=='price_jump_audit':
  return f"price_jump_audit/{r['stock_code']}:{r['event_date']}/{r['field']}"
 return f"{r['table']}/{r['row_id']}/{r['field']}"
LEGACY_PRICE_JUMP_SCOPES={
 'price_jump_audit/None/classification',
 'unresolved_active_common jumps classified with KRX official raw/adjusted series',
 'classify jumps revealed by raw-basis restore',
 'stale audit row reclassification after bulk price fix',
 'reclassify externally_confirmed_internal_corruption rows that are actually confirmed corporate actions the audit\'s +/-3 day corporate_action_events window missed (registration date trails trading-halt/resumption jump by 1-3 weeks for capital reductions)',
}
def price_jump_scopes(r):
 return {row_scope(r),f"price_jump_audit/None/{r['field']}"}|LEGACY_PRICE_JUMP_SCOPES
def iter_batches(rows,batch_size):
 assert batch_size>0,'invalid_batch_size'
 for start in range(0,len(rows),batch_size): yield rows[start:start+batch_size]
def batch_failure_policy(): return {'rollback':True,'stop':True}
def resume_rows(conn,rows,approval_ref,backup_prefix):
 # A batch may contain more than one table.  The backup is table-scoped, so
 # callers may provide the expected prefix per table (the string form remains
 # accepted for compatibility with older callers/tests).
 prefixes=backup_prefix if isinstance(backup_prefix,dict) else {}
 already=[];pending=[]
 for r in rows:
  wh,params=row_where(r)
  cur=conn.execute(f'SELECT {r["field"]} FROM {r["table"]} WHERE {wh}',params).fetchone();assert cur is not None,'row_missing'
  if null_eq(cur[0],r['after']):
   scopes=price_jump_scopes(r) if r['table']=='price_jump_audit' else {row_scope(r)}
   logged=None
   for scope in scopes:
    logged=conn.execute("SELECT 1 FROM data_fix_log WHERE table_name=%s AND scope=%s AND old_value_summary=%s AND new_value_summary=%s AND source LIKE %s LIMIT 1",(r['table'],scope,str(r['before']),str(r['after']),f"{approval_ref}%")).fetchone()
    if logged: break
   expected_backup=prefixes.get(r['table'],backup_prefix)
   backup=conn.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s",(expected_backup,)).fetchone()
   assert logged and backup,'already_applied_evidence_missing';already.append(r)
  elif null_eq(cur[0],r['before']): pending.append(r)
  else: raise AssertionError('drift')
 return already,pending
def load_rows(doc,conn):
 rows=[]
 for r in doc.get('candidates',doc.get('candidates_dry_run',[])):
  x=dict(r);x.setdefault('table','financial_data');x.setdefault('op','UPDATE');validate_row(x)
  if x.get('table')=='price_jump_audit':
   assert conn.execute('SELECT 1 FROM price_jump_audit WHERE stock_code=%s AND event_date=%s',(x['stock_code'],x['event_date'])).fetchone() is not None,'row_missing'
  elif not x.get('row_id'):
   q=conn.execute('SELECT id FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s',(x['stock_code'],x['year'],x['quarter'],x['report_type'])).fetchall(); assert len(q)==1,'row_id_ambiguous';x['row_id']=int(q[0][0])
  rows.append(x)
 return rows
def run(path,expected_hash,approval_ref,apply=False,batch_size=1000,resume=False):
 p=Path(path);doc=json.loads(p.read_text()); assert doc.get('summary',{}).get('candidate_hash','').startswith(expected_hash), 'candidate_hash_mismatch'
 source_rows=doc.get('candidates',doc.get('candidates_dry_run',[]));assert candidate_hash(source_rows)==doc['summary']['candidate_hash'],'candidate_hash_mismatch'
 if apply and not approval_exists(approval_ref):raise AssertionError('approval_not_found_or_not_approved')
 assert batch_size > 0, 'invalid_batch_size'
 run_id=new_run_id()
 c=connect_primary_db(readonly=False,timeout=900);locked=False
 try:
  if hasattr(c,'autocommit'): c.autocommit=False
  assert not getattr(c,'autocommit',False),'autocommit_must_be_false'
  acquire_global_write_lock(c);locked=True;rows=load_rows(doc,c)
  already=[]; start_batch=1
  if resume:
   ref_tail=re.sub('[^a-zA-Z0-9_]+','_',approval_ref)[-20:]
   date=datetime.now().strftime('%Y%m%d')
   prefixes={table:f'{table}_bk_{date}_{ref_tail}_b1' for table in {r['table'] for r in rows}}
   already,rows=resume_rows(c,rows,approval_ref,prefixes)
   assert len(already)==1000,'already_applied_count'
   assert len(rows)==2856,'resume_target_count'
   start_batch=2
  backup_names=[];batch_results=[]
  for batch_idx,batch in enumerate(iter_batches(rows,batch_size)):
   batch_no=start_batch+batch_idx
   c.execute('BEGIN')
   try:
    counts={}
    for r in batch:counts[r['table']]=counts.get(r['table'],0)+1
    for r in batch:
     wh,params=row_where(r);v=c.execute(f'SELECT {r["field"]} FROM {r["table"]} WHERE {wh} FOR UPDATE',params).fetchone();assert v is not None,'row_missing';assert null_eq(v[0],r['before']),'before_drift'
    ref_tail=re.sub('[^a-zA-Z0-9_]+','_',approval_ref)[-20:];date=datetime.now().strftime('%Y%m%d');names=[];outside_before={}
    for table in counts:
     name=f'{table}_bk_{date}_{ref_tail}_b{batch_no}'
     if apply and c.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s",(name,)).fetchone():raise AssertionError('backup_exists')
     c.execute(f"CREATE {'TABLE' if apply else 'TEMP TABLE'} {name} AS SELECT * FROM {table} WHERE false")
     ids=sorted({r['row_id'] for r in batch if r['table']==table and r.get('row_id') is not None});
     if table=='price_jump_audit':
      for r in [x for x in batch if x['table']==table]: c.execute(f'INSERT INTO {name} SELECT * FROM {table} WHERE stock_code=%s AND event_date=%s',(r['stock_code'],r['event_date']))
     else: c.execute(f'INSERT INTO {name} SELECT * FROM {table} WHERE id=ANY(%s)',(ids,))
     expected_backup_rows = len(ids) if table != 'price_jump_audit' else len({(r['stock_code'], r['event_date']) for r in batch if r['table'] == table})
     assert c.execute(f'SELECT count(*) FROM {name}').fetchone()[0] == expected_backup_rows
     names.append(name)
     outside_before[table]=ledger_fingerprint(c,table,ids if table!='price_jump_audit' else [(r['stock_code'],r['event_date']) for r in batch if r['table']==table])
    updated=0
    for r in batch:
     if r['table'] == 'price_jump_audit':
      wh,params=row_where(r)
      updated += c.execute(f'UPDATE {r["table"]} SET {r["field"]}=%s WHERE {wh} AND {r["field"]} IS NOT DISTINCT FROM %s',(r['after'],*params,r['before'])).rowcount
     else:
      if r['field'] == 'depreciation_amortization':
       guarded = da_evidence.guarded_update(
        c, r['table'], int(r['row_id']), field=r['field'],
        components=r.get('da_components', []), current_value=r['before'],
        candidate_value=r['after'], apply=apply, approval_ref=approval_ref,
        writer='scripts.review.apply_cell_fixes')
       if apply and not guarded.get('write', {}).get('updated'):
        raise AssertionError('da_write_protected_or_missing')
       guarded['updated'] = guarded.get('write', {}).get('updated', False)
      else:
       guarded = safe_update(c, r['table'], int(r['row_id']), {r['field']: r['after']}, approval_ref=approval_ref, writer='scripts.review.apply_cell_fixes')
      updated += int(bool(guarded.get('updated')))
    assert updated==len(batch),'rowcount_mismatch'
    for r in batch:
     wh,params=row_where(r);got=c.execute(f'SELECT {r["field"]} FROM {r["table"]} WHERE {wh}',params).fetchone()[0];assert null_eq(got,r['after']),'readback_fail'
    # Exercise the exact audit path in dry-run too; the surrounding transaction
    # is rolled back below when apply=False.
    for r in batch:c.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(%s,%s,%s,1,%s,%s,%s,%s,%s)",(datetime.now(timezone.utc).isoformat(),r['table'],row_scope(r),'apply_cell_fixes',str(r['before']),str(r['after']),f"{approval_ref}; source={r['source']}; backup={names[0]}",run_id))
    outside_after={table:ledger_fingerprint(c,table,ids if table!='price_jump_audit' else [(r['stock_code'],r['event_date']) for r in batch if r['table']==table]) for table,ids in ((table,sorted({r['row_id'] for r in batch if r['table']==table and r.get('row_id') is not None})) for table in counts)};assert outside_before==outside_after,'ledger_changed'
    batch_results.append({'batch':batch_no,'planned_cells':len(batch),'updated_rows':updated,'backup_tables':names,'readback':len(batch),'rollback':not apply,'ledger_unchanged':True});backup_names.extend(names)
    c.rollback() if not apply else c.commit()
   except Exception:c.rollback();raise
  return {'mode':'apply' if apply else 'dry-run','resume':resume,'run_id':run_id,'candidate_hash':doc['summary']['candidate_hash'],'approval_ref':approval_ref,'already_applied':len(already),'batch_size':batch_size,'batch_count':len(batch_results),'planned_cells':len(rows),'updated_rows':sum(x['updated_rows'] for x in batch_results),'backup_tables':backup_names,'readback':sum(x['readback'] for x in batch_results),'rollback':not apply,'db_writes':0 if not apply else len(rows)*2,'ledger_unchanged':all(x['ledger_unchanged'] for x in batch_results),'batches':batch_results}
 except Exception:c.rollback();raise
 finally:
  if locked:
   try:release_global_write_lock(c)
   except Exception:pass
  c.close()
if __name__=='__main__':
 ap=argparse.ArgumentParser();ap.add_argument('candidate_json');ap.add_argument('--candidate-hash',required=True);ap.add_argument('--approval-ref',required=True);ap.add_argument('--batch-size',type=int,default=1000);ap.add_argument('--resume',action='store_true');ap.add_argument('--apply',action='store_true');a=ap.parse_args()
 print(json.dumps(run(a.candidate_json,a.candidate_hash,a.approval_ref,a.apply,a.batch_size,a.resume),ensure_ascii=False))
