"""Apply approved B-28b CapEx explanations; ledger values remain untouched."""
import hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(Path(__file__).resolve().parent))
from db_compat import connect_primary_db
from fixlog_concurrency import acquire_global_write_lock,release_global_write_lock
INP=ROOT/'research_outputs/sessionB_capex_v28b_20261107.json'; OUT=ROOT/'research_outputs/sessionB_capex_applied_v28b_20261107.json'
EXPECTED='004c91719ba2'; APPROVAL='agent_consensus_20261107_capex_exception_20261107_v28b'
def ledger_fp(c):
 out={}
 for table in ('financial_data','cash_flow_data'):
  cols=['id','stock_code','year','quarter','report_type']
  if table=='financial_data': cols += ['revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity']
  else: cols += ['operating_cf','investing_cf','financing_cf','capex','capex_q','depreciation','depreciation_q']
  q=f"SELECT COUNT(*), md5(COALESCE(string_agg(({ ' || '.join([f"COALESCE({x}::text,'')" for x in cols]) }), '|' ORDER BY id),'')) FROM {table}"
  out[table]=list(c.execute(q).fetchone())
 return out
def main():
 d=json.loads(INP.read_text()); rows=d['exceptions']; h=d['exception_hash']; assert len(rows)==135 and h.startswith(EXPECTED), (len(rows),h)
 c=connect_primary_db(readonly=False,timeout=900); lock=False
 try:
  acquire_global_write_lock(c); lock=True; before=ledger_fp(c); c.execute('BEGIN'); now=datetime.now(timezone.utc).isoformat(); inserted=skipped=0; run='capex_exception_20261107_v28b'
  for r in rows:
   key=(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'])
   if c.execute('SELECT 1 FROM financial_field_exception WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s',key).fetchone(): skipped+=1; continue
   evidence=json.dumps({'rcept_nos':r.get('rcept_nos'),'account_ids':r.get('account_ids'),'formula':r.get('formula'),'approval_ref':APPROVAL,'source':'sessionB_capex_v28b_20261107'},ensure_ascii=False)
   c.execute("INSERT INTO financial_field_exception(stock_code,year,quarter,report_type,field,reason_code,dart_evidence,db_value,fnguide_value,naver_value,exclusion_reason,approved_basis,run_id,created_at) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'],r['reason_code'],evidence,r.get('db_value'),r.get('fnguide_value'),r.get('naver_value'),r.get('exclusion_reason'),'D-1 조건부 승인(사용자 10-09)',run,now)); inserted+=1
  c.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",(now,'financial_field_exception','CapEx B-28b exception registration',inserted,'FNGUIDE_ONLY_DIFF exception registration','[]',json.dumps({'inserted':inserted,'skipped_existing':skipped,'exception_hash':h}),APPROVAL,run)); c.commit()
  after=ledger_fp(c); placeholders=','.join(['(%s,%s,%s,%s,%s)']*len(rows)); vals=[v for r in rows for v in (r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'])]
  readback=c.execute(f'SELECT COUNT(*) FROM financial_field_exception WHERE (stock_code,year,quarter,report_type,field) IN ({placeholders})',vals).fetchone()[0]
  result={'mode':'apply','run_id':run,'approval_ref':APPROVAL,'input_sha256':hashlib.sha256(INP.read_bytes()).hexdigest(),'exception_hash':h,'requested':len(rows),'inserted':inserted,'skipped_existing':skipped,'readback':readback,'data_fix_log_rows':1,'ledger_before':before,'ledger_after':after,'ledger_unchanged':before==after,'db_writes':inserted+1}
 except Exception:
  try:c.rollback()
  except Exception:pass
  raise
 finally:
  if lock:
   try:release_global_write_lock(c)
   except Exception:pass
  c.close()
 OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n'); print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
