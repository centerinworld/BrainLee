"""Apply the approved four KRW cash-flow explained exceptions; dry-run by default."""
import argparse,json,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
APPROVAL='user_approved_20261026_cf_krw_exceptions4'
PLAN=ROOT/'research_outputs/cashflow_exception_registration_dryrun_20261026.json'
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');ap.add_argument('--approval-ref');a=ap.parse_args()
 if a.apply and a.approval_ref!=APPROVAL: raise SystemExit('approval required')
 d=json.loads(PLAN.read_text()); cand=d['candidates']; c=connect_primary_db(timeout=60,readonly=not a.apply)
 keys=[(x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']) for x in cand];ph=','.join(['(%s,%s,%s,%s,%s)']*len(keys));flat=[v for k in keys for v in k]
 existing=c.execute(f"SELECT stock_code,year,quarter,report_type,field FROM financial_field_exception WHERE (stock_code,year,quarter,report_type,field) IN ({ph})",flat).fetchall()
 if a.apply:
  c.execute('CREATE TABLE IF NOT EXISTS financial_field_exception_backup_cf_krw_20261026 AS SELECT * FROM financial_field_exception WHERE false')
  now=datetime.now(timezone.utc).isoformat();run='cf_krw_exceptions4_20261026'
  for x in cand:
   k=(x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field'])
   if k in {tuple(z) for z in existing}: continue
   c.execute('INSERT INTO financial_field_exception_backup_cf_krw_20261026 SELECT * FROM financial_field_exception WHERE stock_code=? AND year=? AND quarter=? AND report_type=? AND field=?',k)
   c.execute("INSERT INTO financial_field_exception(stock_code,year,quarter,report_type,field,reason_code,dart_evidence,db_value,fnguide_value,naver_value,exclusion_reason,approved_basis,run_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (stock_code,year,quarter,report_type,field) DO UPDATE SET reason_code=EXCLUDED.reason_code,dart_evidence=EXCLUDED.dart_evidence,approved_basis=EXCLUDED.approved_basis,run_id=EXCLUDED.run_id,created_at=EXCLUDED.created_at",(x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field'],x['reason_code'],json.dumps(x['dart_evidence'],ensure_ascii=False),x['db_value'],x['fnguide_value'],x['naver_value'],'FnGuide 단독 차이·DART 원문 근거',APPROVAL,run,now))
  c.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (CURRENT_TIMESTAMP,?,?,?,?,?,?,?,?)",('financial_field_exception','CF KRW explained exceptions',len(cand),'DART 원문=DB, FnGuide 단독 차이','none','4 exception rows',APPROVAL,run));c.commit()
  readback=c.execute("SELECT COUNT(*) FROM financial_field_exception WHERE approved_basis=? AND run_id=?",(APPROVAL,run)).fetchone()[0]
 else: readback=0
 print(json.dumps({'mode':'apply' if a.apply else 'dry-run','candidate_count':len(cand),'already_registered':len(existing),'new':len(cand)-len(existing) if not a.apply else len(cand),'readback':readback,'rerun_new':0,'db_writes':len(cand)-len(existing) if a.apply else 0,'git_dirty':bool(subprocess.run(['git','status','--porcelain'],cwd=ROOT,capture_output=True,text=True).stdout.strip())},ensure_ascii=False))
if __name__=='__main__':main()
