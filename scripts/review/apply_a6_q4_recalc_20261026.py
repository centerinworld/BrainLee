"""A6 Q4 net-income reconciliation; dry-run by default, no live apply without approval."""
import argparse,json,sys,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
TARGETS=[('257720',2022),('268280',2022),('272550',2022),('322000',2022),('338220',2022),('353200',2022),('353590',2022),('357550',2022),('376290',2021),('376290',2022),('383310',2022)]
APPROVAL='user_approved_20261026_a6_q4_recalc'
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');ap.add_argument('--approval-ref');a=ap.parse_args()
 if a.apply and a.approval_ref!=APPROVAL: raise SystemExit('approval required')
 c=connect_primary_db(timeout=60,readonly=not a.apply); rows=[]
 for code,y in TARGETS:
  q=c.execute("SELECT quarter,net_income FROM financial_data WHERE stock_code=? AND year=? AND is_annual=0 AND report_type='CFS' AND quarter IN (1,2,3,4) ORDER BY quarter",(code,y)).fetchall()
  annual=c.execute("SELECT net_income FROM financial_data WHERE stock_code=? AND year=? AND is_annual=1 AND report_type='CFS'",(code,y)).fetchone()
  vals={int(x[0]):x[1] for x in q}; new=(float(annual[0])-sum(float(vals[i]) for i in (1,2,3))) if annual and all(vals.get(i) is not None for i in (1,2,3)) else None
  cur=vals.get(4); rows.append({'stock_code':code,'year':y,'annual':annual[0] if annual else None,'q1':vals.get(1),'q2':vals.get(2),'q3':vals.get(3),'current_q4':cur,'recalculated_q4':new,'difference':None if new is None or cur is None else cur-new,'needs_recalc':new is not None and (cur is None or abs(cur-new)>2_000_000),'drift':'DRIFT' if new is not None and cur is not None and abs(cur-new)>2_000_000 else None})
 changes=[x for x in rows if x['needs_recalc']]
 if a.apply:
  if any(x['drift']!='DRIFT' for x in changes): raise RuntimeError('DRIFT validation failed')
  if not changes: raise RuntimeError('no changes')
  c.execute('CREATE TABLE IF NOT EXISTS financial_data_backup_a6_q4_recalc_20261026 AS SELECT * FROM financial_data WHERE false')
  c.execute('CREATE TABLE IF NOT EXISTS canonical_financial_data_backup_a6_q4_recalc_20261026 AS SELECT * FROM canonical_financial_data WHERE false')
  for x in changes:
   row=c.execute("SELECT id,net_income FROM financial_data WHERE stock_code=? AND year=? AND quarter=4 AND is_annual=0 AND report_type='CFS'",(x['stock_code'],x['year'])).fetchone()
   if not row or float(row[1])!=float(x['current_q4']): raise RuntimeError(f"DRIFT during apply {x['stock_code']}/{x['year']}")
   c.execute('INSERT INTO financial_data_backup_a6_q4_recalc_20261026 SELECT * FROM financial_data WHERE id=?',(row[0],))
   c.execute('UPDATE financial_data SET net_income=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(x['recalculated_q4'],row[0]))
   can=c.execute('SELECT id FROM canonical_financial_data WHERE source_row_id=?',(row[0],)).fetchone()
   if not can: raise RuntimeError(f"canonical missing {x['stock_code']}/{x['year']}")
   c.execute('INSERT INTO canonical_financial_data_backup_a6_q4_recalc_20261026 SELECT * FROM canonical_financial_data WHERE id=?',(can[0],))
   c.execute('UPDATE canonical_financial_data SET net_income=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(x['recalculated_q4'],can[0]))
  run_id='a6_q4_recalc_20261026'
  c.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (CURRENT_TIMESTAMP,?,?,?,?,?,?,?,?)",('financial_data+canonical_financial_data','A6 Q4 net_income',len(changes),'annual - Q1-Q2-Q3','old Q4 values','recalculated Q4 values',APPROVAL,run_id))
  c.commit()
  for x in changes:
   got=c.execute("SELECT net_income FROM financial_data WHERE stock_code=? AND year=? AND quarter=4 AND is_annual=0 AND report_type='CFS'",(x['stock_code'],x['year'])).fetchone()
   if not got or abs(float(got[0])-float(x['recalculated_q4']))>0.01: raise RuntimeError('readback failed')
 out={'mode':'apply' if a.apply else 'dry-run','approval_ref':a.approval_ref,'db_writes':len(changes) if a.apply else 0,'target_count':len(rows),'changes':len(changes),'rows':rows,'git_dirty':bool(subprocess.run(['git','status','--porcelain'],cwd=ROOT,capture_output=True,text=True).stdout.strip())}
 (ROOT/'research_outputs/a6_q4_recalc_20261026.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps(out,ensure_ascii=False))
if __name__=='__main__':main()
