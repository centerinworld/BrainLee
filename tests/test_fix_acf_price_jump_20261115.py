"""FIX-ACF3 run/rollback regression tests; no live DB access."""
import importlib.util, json, re, subprocess, sys, uuid
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]; TARGET=ROOT/'scripts/review/apply_cell_fixes.py'
class R:
 def __init__(self,rows=(),rowcount=0): self.rows=list(rows); self.rowcount=rowcount
 def fetchone(self): return self.rows[0] if self.rows else None
 def fetchall(self): return self.rows
class FakeConn:
 def __init__(self,table='price_jump_audit',fail=None,on_update=None):
  self.table=table; self.value='corporate_action_pending_confirmation' if table=='price_jump_audit' else 'old'; self.logs=[]; self.log_attempts=0; self.backups={}; self.sql=[]; self.events=[]; self.autocommit=True; self.fail=fail; self.snap=None; self.on_update=on_update
  if table=='price_jump_audit':
   self.rows=[{'stock_code':'006740','event_date':'2026-08-28','classification':self.value}, {'stock_code':'006740','event_date':'2026-08-29','classification':'no_disclosure'}, {'stock_code':'012345','event_date':'2026-08-28','classification':'other'}]
  else:
   field='eps' if table=='financial_data' else 'operating_cf'
   self.rows=[{'id':42,'stock_code':'006740','year':2025,'quarter':0,'report_type':'CFS',field:self.value}, {'id':43,'stock_code':'006740','year':2024,'quarter':0,'report_type':'CFS',field:'other'}, {'id':44,'stock_code':'012345','year':2025,'quarter':0,'report_type':'CFS',field:'other'}]
 def execute(self,sql,params=()):
  p=tuple(params); s=' '.join(sql.split()); self.sql.append((s,p))
  if self.fail and self.fail in s: raise RuntimeError('injected '+self.fail)
  if s=='BEGIN': self.snap=(self.value,list(self.logs),dict(self.backups),[dict(x) for x in self.rows]); return R()
  if 'information_schema.columns' in s: return R([(x,) for x in (['stock_code','event_date','classification'] if self.table=='price_jump_audit' else ['id','stock_code','year','quarter','report_type','eps'])])
  if 'information_schema.tables' in s: return R([])
  if s.startswith('SELECT 1 FROM price_jump_audit'): return R([(1,)])
  if s.startswith('SELECT classification FROM price_jump_audit'): return R([(self.value,)])
  if s.startswith('SELECT id FROM financial_data'): return R([(42,)])
  if s.startswith('SELECT eps FROM financial_data') or s.startswith('SELECT operating_cf FROM cash_flow_data'): return R([(self.value,)])
  if s.startswith('SELECT count(*) FROM'): return R([(self.backups.get(s.split()[3],1),)])
  if s.startswith('SELECT ') and 'FROM price_jump_audit' in s and 'ORDER BY stock_code, event_date' in s:
   excluded=set(zip(params[::2],params[1::2])); return R([tuple(r.get(col) for col in ['stock_code','event_date','classification']) for r in self.rows if (r['stock_code'],r['event_date']) not in excluded])
  if s.startswith('SELECT ') and f'FROM {self.table}' in s and 'ORDER BY id' in s:
   excluded=set(params[0]) if params else set(); field='eps' if self.table=='financial_data' else 'operating_cf'; return R([tuple(r.get(col) for col in ['id','stock_code','year','quarter','report_type',field]) for r in self.rows if r['id'] not in excluded])
  if 'FROM data_fix_log' in s: return R([])
  if s.startswith('CREATE ') and ' AS SELECT' in s: self.backups[s.split()[3]]=0; return R()
  if s.startswith('INSERT INTO '):
   if 'data_fix_log' in s: self.log_attempts+=1; self.logs.append(p)
   else: self.backups[s.split()[2]]=1
   return R()
  if s.startswith('UPDATE '):
   self.value=p[0]
   for r in self.rows:
    if (self.table=='price_jump_audit' and r['stock_code']==p[1] and r['event_date']==p[2]) or (self.table!='price_jump_audit' and r['id']==p[1]): r['classification' if self.table=='price_jump_audit' else ('eps' if self.table=='financial_data' else 'operating_cf')]=p[0]
   if self.on_update: self.on_update(self)
   return R(rowcount=1)
  if s.startswith('SELECT'): return R([])
  raise AssertionError('unexpected SQL: '+s)
 def commit(self): self.events.append('commit')
 def rollback(self):
  self.events.append('rollback')
  if self.snap: self.value,self.logs,self.backups,self.rows=self.snap[0],self.snap[1],self.snap[2],[dict(x) for x in self.snap[3]]
 def close(self): self.events.append('close')
def load(name,path=TARGET,dependency_dir=None):
 # Load every fixture in isolation and make sibling review imports resolvable
 # even when this file is the only pytest target (or runs in random order).
 name=f'{name}_{uuid.uuid4().hex}'
 spec=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(spec)
 review_dir=str(Path(dependency_dir or path).resolve().parent); old_path=list(sys.path)
 sys.path.insert(0,review_dir)
 try: spec.loader.exec_module(m)
 finally:
  sys.path[:]=old_path
  sys.modules.pop(name,None)
 return m
def head(tmp):
 p=tmp/'head.py'; p.write_bytes(subprocess.check_output(['git','show','HEAD:scripts/review/apply_cell_fixes.py'],cwd=ROOT)); return load('head',p,TARGET)
def row(table='price_jump_audit',**x):
 d={'table':table,'field':'classification' if table=='price_jump_audit' else 'eps','before':'corporate_action_pending_confirmation' if table=='price_jump_audit' else 'old','after':'confirmed_corporate_action' if table=='price_jump_audit' else 'new','source':'fixture','as_of':'2026-11-15','rcept_no':'R','stock_code':'006740','event_date':'2026-08-28'}
 if table!='price_jump_audit': d.update(row_id=42,year=2025,quarter=0,report_type='CFS')
 d.update(x); return d
def make_doc(tmp,rows):
 m=load('hash_'+str(id(rows))); h=m.candidate_hash(rows); p=tmp/'candidates.json'; p.write_text(json.dumps({'candidates':rows,'summary':{'candidate_hash':h}})); return p,h
def patch(m,monkey,c):
 monkey.setattr(m,'connect_primary_db',lambda **_:c); monkey.setattr(m,'approval_exists',lambda *_:True); monkey.setattr(m,'acquire_global_write_lock',lambda c:c.events.append('lock')); monkey.setattr(m,'release_global_write_lock',lambda c:c.events.append('unlock'))
 # This fixture suite exercises apply_cell_fixes transaction/readback behavior;
 # exact approval-ledger authorization is covered by write-protection tests.
 def fixture_safe_update(conn, table, row_id, updates, **kwargs):
  conn.value = next(iter(updates.values()))
  for item in conn.rows:
   if item.get('id') == row_id:
    item.update(updates)
  if conn.on_update:
   conn.on_update(conn)
  return {'updated': True}
 monkey.setattr(m, 'safe_update', fixture_safe_update, raising=False)
class FingerprintConn:
 def __init__(self,columns): self.columns=columns; self.sql=[]
 def execute(self,sql,params=()):
  self.sql.append((' '.join(sql.split()),tuple(params)))
  if 'information_schema.columns' in sql: return R([(x,) for x in self.columns])
  if 'FROM price_jump_audit' in sql:
   rows=[('006740','2026-08-28','confirmed_corporate_action'),('006740','2026-08-29','no_disclosure'),('012345','2026-08-28','other')]
   if params: rows=[r for r in rows if not (r[0]==params[0] and r[1]==params[1])]
   return R(rows)
  return R([])
def test_ledger_fingerprint_builds_exclusion_where_clause():
 m=load('fingerprint_where'); c=FingerprintConn(['stock_code','event_date','classification'])
 m.ledger_fingerprint(c,'price_jump_audit',[('006740','2026-08-28')]); query=c.sql[-1][0]
 assert re.search(r'\bFROM price_jump_audit WHERE NOT \(',query)
 assert 'FROM price_jump_audit  AND NOT' not in query
 assert query.count('(')==query.count(')') and query.index('WHERE') < query.index('NOT')
 assert 'ORDER BY stock_code, event_date' in query
 assert 'ORDER BY id' not in query
 assert m.ledger_fingerprint(c,'price_jump_audit',[]) != m.ledger_fingerprint(c,'price_jump_audit',[('006740','2026-08-28')])
def test_ledger_fingerprint_without_exclusions_has_no_where():
 m=load('fingerprint_no_where'); c=FingerprintConn(['stock_code','event_date','classification'])
 m.ledger_fingerprint(c,'price_jump_audit',[]); query=c.sql[-1][0]
 assert ' WHERE ' not in query
 assert 'ORDER BY stock_code, event_date' in query
 assert 'ORDER BY id' not in query
@pytest.mark.parametrize('table,columns',[
 ('financial_data',['id','stock_code','year','quarter','report_type','eps']),
 ('cash_flow_data',['id','stock_code','year','quarter','report_type','operating_cf']),
])
def test_id_fingerprint_paths_keep_where_before_exclusion(table,columns):
 m=load('fingerprint_'+table); c=FingerprintConn(columns)
 m.ledger_fingerprint(c,table,[42]); query=c.sql[-1][0]
 assert 'WHERE NOT (id=ANY(%s))' in query and query.index('WHERE') < query.index('NOT')
def test_financial_apply_fixture_has_no_row_id_keyerror(tmp_path,monkeypatch):
 m=load('current_no_keyerror'); c=FakeConn(table='financial_data'); patch(m,monkeypatch,c); p,h=make_doc(tmp_path,[row('financial_data', row_id=42)])
 m.run(p,h,'acf3',apply=True)
 assert 'commit' in c.events

def test_price_jump_resume_uses_business_key_backup_and_skips_applied():
 m=load('resume_price_jump')
 r=row(); r2=row(stock_code='012345',event_date='2026-08-29')
 class C:
  def execute(self,sql,params=()):
   s=' '.join(sql.split())
   if s.startswith('SELECT classification FROM price_jump_audit'):
    return R([('confirmed_corporate_action',)]) if params==('006740','2026-08-28') else R([('corporate_action_pending_confirmation',)])
   if 'FROM data_fix_log' in s: return R([(1,)]) if params[1]=='price_jump_audit/006740:2026-08-28/classification' else R([])
   if 'information_schema.tables' in s:
    return R([(1,)]) if params[0]=='price_jump_audit_bk_20261115_acf3_b1' else R([])
   raise AssertionError(s)
 already,pending=m.resume_rows(C(),[r,r2],'acf3',{'price_jump_audit':'price_jump_audit_bk_20261115_acf3_b1'})
 assert already==[r] and pending==[r2]
def test_dry_run_logs_then_rolls_back(tmp_path,monkeypatch):
 m=load('current_dry'); c=FakeConn(); patch(m,monkeypatch,c); p,h=make_doc(tmp_path,[row()]); out=m.run(p,h,'acf3',apply=False)
 assert out['mode']=='dry-run' and c.log_attempts==1 and c.value=='corporate_action_pending_confirmation' and 'commit' not in c.events and not c.backups
def test_apply_commits_business_scope(tmp_path,monkeypatch):
 m=load('current_apply'); c=FakeConn(); patch(m,monkeypatch,c); p,h=make_doc(tmp_path,[row()]); m.run(p,h,'acf3',apply=True)
 assert c.value=='confirmed_corporate_action' and c.events.count('commit')==1 and c.logs[0][2]=='price_jump_audit/006740:2026-08-28/classification'

@pytest.mark.parametrize('table', ['price_jump_audit','financial_data','cash_flow_data'])
def test_apply_fingerprint_includes_unchanged_non_target_rows(tmp_path,monkeypatch,table):
 m=load('outside_rows_'+table); c=FakeConn(table=table); patch(m,monkeypatch,c)
 target=row(table, **({'field':'classification'} if table=='price_jump_audit' else {'row_id':42, 'field':'eps' if table=='financial_data' else 'operating_cf'}))
 p,h=make_doc(tmp_path,[target]); before=[dict(x) for x in c.rows]
 out=m.run(p,h,'acf3',apply=True)
 assert out['ledger_unchanged'] is True
 assert c.rows[1:]==before[1:] and c.events.count('commit')==1

@pytest.mark.parametrize('table', ['price_jump_audit','financial_data','cash_flow_data'])
def test_apply_rejects_non_target_ledger_change_and_rolls_back(tmp_path,monkeypatch,table):
 def mutate_non_target(c):
  field='classification' if table=='price_jump_audit' else ('eps' if table=='financial_data' else 'operating_cf')
  c.rows[1][field]='unexpected_external_change'
 m=load('outside_change_'+table); c=FakeConn(table=table,on_update=mutate_non_target); patch(m,monkeypatch,c)
 target=row(table, **({'field':'classification'} if table=='price_jump_audit' else {'row_id':42, 'field':'eps' if table=='financial_data' else 'operating_cf'}))
 p,h=make_doc(tmp_path,[target]); before=[dict(x) for x in c.rows]
 with pytest.raises(AssertionError,match='ledger_changed'): m.run(p,h,'acf3',apply=True)
 assert c.rows==before and c.value==('corporate_action_pending_confirmation' if table=='price_jump_audit' else 'old')
 assert 'rollback' in c.events and 'commit' not in c.events
@pytest.mark.parametrize('fail',['INSERT INTO','SELECT classification','information_schema.columns'])
def test_failures_rollback_release_close(tmp_path,monkeypatch,fail):
 m=load('fail_'+fail.replace(' ','_')); c=FakeConn(fail=fail); patch(m,monkeypatch,c); p,h=make_doc(tmp_path,[row()])
 with pytest.raises(Exception): m.run(p,h,'acf3',apply=True)
 assert c.value=='corporate_action_pending_confirmation' and not c.logs and 'rollback' in c.events and 'unlock' in c.events and 'close' in c.events
@pytest.mark.parametrize('table,field',[('financial_data','eps'),('cash_flow_data','operating_cf')])
def test_legacy_scopes(tmp_path,monkeypatch,table,field):
 m=load('legacy_'+table); r=row(table,field=field)
 for apply in (False,True):
  c=FakeConn(table=table); patch(m,monkeypatch,c); p,h=make_doc(tmp_path,[r]); m.run(p,h,'acf3',apply=apply); assert c.log_attempts==1; assert (not apply or c.logs[0][2]==f'{table}/42/{field}')
def test_autocommit_false(tmp_path,monkeypatch):
 m=load('auto'); c=FakeConn(); patch(m,monkeypatch,c); p,h=make_doc(tmp_path,[row()]); m.run(p,h,'acf3',apply=False); assert c.autocommit is False
