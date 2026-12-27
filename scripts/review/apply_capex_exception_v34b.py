import json,hashlib,sys,uuid
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from fixlog_concurrency import acquire_global_write_lock,release_global_write_lock
def main():
 p=ROOT/'research_outputs/sessionB_capex_v34b_20261107.json'; x=json.loads(p.read_text()); exp='fa9e4e21faaf98bdd5746baf1dbc42330f4fe4a2c895076c99558917fc13c800'
 got=hashlib.sha256(json.dumps(x['exceptions'],ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); assert got==exp
 c=connect_primary_db(readonly=False,timeout=900); acquire_global_write_lock(c); run='capex_exception_v34b_'+uuid.uuid4().hex[:12]; now=datetime.now().isoformat(timespec='seconds'); before=c.execute("select count(*) from financial_data").fetchone()[0]
 try:
  c.execute('BEGIN'); c.execute('''CREATE TABLE IF NOT EXISTS financial_field_exception (stock_code TEXT,year INT,quarter INT,report_type TEXT,field TEXT,reason_code TEXT,dart_evidence TEXT,db_value DOUBLE PRECISION,fnguide_value DOUBLE PRECISION,naver_value DOUBLE PRECISION,exclusion_reason TEXT,approved_basis TEXT,run_id TEXT,created_at TEXT,PRIMARY KEY(stock_code,year,quarter,report_type,field))''')
  inserted=0
  for r in x['exceptions']:
   k=r['key'].split('|'); q=c.execute('select 1 from financial_field_exception where stock_code=%s and year=%s and quarter=%s and report_type=%s and field=%s',(k[0],int(k[1]),int(k[2]),k[3],k[4])).fetchone()
   if q: continue
   c.execute('insert into financial_field_exception values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',(k[0],int(k[1]),int(k[2]),k[3],k[4],r['reason_code'],json.dumps(r['evidence'],ensure_ascii=False),r['db_value'],r['fnguide_value'],r.get('naver_value'),r['exclusion_reason'],r['approved_basis'],run,now)); inserted+=1
  c.execute("insert into data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)",(now,'financial_field_exception','CapEx exception v34b',inserted,'FNGUIDE_ONLY_DIFF','[]',json.dumps({'exception_hash':exp},ensure_ascii=False),'approval_ref=agent_consensus_20261107_capex_exception_20261107_v34b',run))
  rb=c.execute('select count(*) from financial_field_exception where run_id=%s',(run,)).fetchone()[0]; after=c.execute("select count(*) from financial_data").fetchone()[0]; assert rb==inserted and before==after
  c.commit(); print(json.dumps({'run_id':run,'exception_hash':got,'requested':len(x['exceptions']),'inserted':inserted,'readback':rb,'data_fix_log_rows':1,'ledger_rows_before':before,'ledger_rows_after':after,'ledger_unchanged':True},ensure_ascii=False))
 except Exception: c.rollback(); raise
 finally: release_global_write_lock(c); c.close()
if __name__=='__main__':main()
