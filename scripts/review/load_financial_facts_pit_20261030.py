#!/usr/bin/env python3
"""Load PIT DART facts; explicit approval required, idempotent by source key."""
import argparse,gzip,json,re,sys,uuid
from datetime import datetime
from datetime import date,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
import fin_norm
FIELDS=('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity','operating_cf','investing_cf','financing_cf','capex')
def n(v):
 try:return float(str(v).replace(',','')) if v not in (None,'','-') else None
 except:return None

def _dedupe(rows):
 # Matches financial_facts_pit_pkey1: later source_report/value_kind labels
 # must not make two rows for the same disclosure key.
 key=lambda x:(x[0],x[1],x[2],x[3],x[4],x[7],x[8])
 out={}
 for row in rows: out[key(row)]=row
 return list(out.values())

def _readback_keys(c, rows):
 c.execute('CREATE TEMP TABLE IF NOT EXISTS pit_readback_keys(stock_code text,fiscal_year int,fiscal_quarter int,report_type text,field text,available_at text,source_rcept_no text) ON COMMIT DROP')
 c.execute('TRUNCATE pit_readback_keys')
 keys=[(x[0],x[1],x[2],x[3],x[4],x[7],x[8]) for x in rows]
 c.executemany('INSERT INTO pit_readback_keys VALUES(%s,%s,%s,%s,%s,%s,%s)', keys)
 return c.execute('''SELECT count(*) FROM pit_readback_keys k JOIN financial_facts_pit p
   ON p.stock_code=k.stock_code AND p.fiscal_year=k.fiscal_year AND p.fiscal_quarter=k.fiscal_quarter
  AND p.report_type=k.report_type AND p.field=k.field
  AND p.available_at=k.available_at::date AND p.source_rcept_no IS NOT DISTINCT FROM k.source_rcept_no''').fetchone()[0]
def avail(s):
 d=date.fromisoformat(str(s)[:10]); return d+timedelta(days=1) if d.weekday()<4 else d+timedelta(days=7-d.weekday())
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--dry-run',action='store_true');p.add_argument('--approval-ref');p.add_argument('--run-id');a=p.parse_args()
 if not a.dry_run and (not a.apply or a.approval_ref!='user_approved_20261030_pit_table'):raise SystemExit('apply+approval or --dry-run required')
 run=a.run_id or 'pit_load_'+uuid.uuid4().hex[:12]; root=Path(__file__).resolve().parents[2]; raw=root.parent/'data_raw'/'dart_fnltt'; c=connect_primary_db(timeout=120)
 disc={(r[0],str(r[1])):(str(r[2])[:10],str(r[3] or '')) for r in c.execute('select stock_code,rcept_no,rcept_dt,report_nm from dart_disclosures').fetchall()}
 files={};
 for pth in raw.glob('*/20[2][1-6]_[0-3]_[CO]FS.json.gz'):
  m=re.match(r'(\d{6})/(20\d\d)_([0-3])_(CFS|OFS)\.json\.gz$',str(pth.relative_to(raw)))
  if m:files[(m[1],int(m[2]),int(m[3]),m[4])]=pth
 rows=[];errors=0
 for (code,y,q,fs),pth in files.items():
  try:data=json.loads(gzip.open(pth,'rt',encoding='utf-8').read())
  except Exception:errors+=1;continue
  ids={f:fin_norm.preferred_financial_account_ids(f,fs) for f in FIELDS}; rno=next((str(x.get('rcept_no')) for x in data if x.get('rcept_no')),''); meta=disc.get((code,rno));
  if not meta: continue
  at=avail(meta[0]); report='정정' if '기재정정' in meta[1] else '최초'; kind='연간' if q==0 else '3개월'
  nxt=files.get((code,y+1,q,fs)); data2=[]; rno2=None; at2=None
  if nxt:
   try:data2=json.loads(gzip.open(nxt,'rt',encoding='utf-8').read());rno2=next((str(x.get('rcept_no')) for x in data2 if x.get('rcept_no')),None);m2=disc.get((code,rno2));at2=avail(m2[0]) if m2 else None
   except Exception:errors+=1
  for f in FIELDS:
   field_ids=fin_norm.preferred_financial_account_ids(f,fs)
   if f == 'revenue': field_ids=('dart_Revenue','ifrs-full_Revenue')
   if f in ('total_assets','total_liabilities','total_equity'):
    field_ids={'total_assets':('ifrs-full_Assets',),'total_liabilities':('ifrs-full_Liabilities',),'total_equity':('ifrs-full_Equity',)}[f]
   if f in ('operating_cf','investing_cf','financing_cf'):
    base={'operating_cf':'CashFlowsFromUsedInOperatingActivities','investing_cf':'CashFlowsFromUsedInInvestingActivities','financing_cf':'CashFlowsFromUsedInFinancingActivities'}[f]
    field_ids=('ifrs-full_'+base+'ContinuingOperations','ifrs-full_'+base)
   if f == 'capex':
    field_ids=fin_norm.preferred_financial_account_ids('capex',fs)
   def get(ds,aid):
    for wanted in field_ids:
     for x in ds:
      if x.get('account_id')==wanted and x.get('sj_div') in ('IS','CIS','BS','CF'):
       v=n(x.get(aid));
       if v is not None:return v
    return None
   v1=get(data,'thstrm_amount');
   is_cf=f in ('operating_cf','investing_cf','financing_cf','capex')
   if v1 is not None:
    rows.append((code,y,q,fs,f,v1,('연간' if q==0 else '누적') if is_cf else kind,at,rno,report,None,run))
    if is_cf and q in (1,2,3):
     prev=files.get((code,y,q-1,fs)); pv=None
     if prev:
      try: pv=get(json.loads(gzip.open(prev,'rt',encoding='utf-8').read()),'thstrm_amount')
      except Exception: errors+=1
     if q==1 or pv is not None:
      rows.append((code,y,q,fs,f,v1 if q==1 else v1-pv,'3개월',at,rno,report,None,run))
    if is_cf and q==0:
     q3=files.get((code,y,3,fs))
     if q3:
      try:
       q3v=get(json.loads(gzip.open(q3,'rt',encoding='utf-8').read()),'thstrm_amount')
       if q3v is not None: rows.append((code,y,4,fs,f,v1-q3v,'3개월',at,rno,'Q4 D-6',None,run))
      except Exception: errors+=1
   amount='frmtrm_amount' if q==0 else 'frmtrm_q_amount';v2=get(data2,amount)
   if v1 is not None and v2 is not None and abs(v1-v2)>2000000 and at2 and rno2:
    rows.append((code,y,q,fs,f,v2,kind,at2,rno2,'다음해 frmtrm 재작성',None,run))
 if a.dry_run:
  rows=_dedupe(rows)
  from collections import Counter
  print(json.dumps({'mode':'dry-run','planned_rows':len(rows),'by_field':dict(Counter(x[4] for x in rows)),'by_year':dict(Counter(x[1] for x in rows)),'error_files':errors},ensure_ascii=False)); return
 rows=_dedupe(rows)
 for i in range(0,len(rows),2000):
  c.executemany('insert into financial_facts_pit(stock_code,year,quarter,fiscal_year,fiscal_quarter,report_type,field,value,value_kind,available_at,rcept_dt,source_rcept_no,source_report,valid_until,run_id,ingest_run_id,available_basis,recorded_at) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing',[(x[0],x[1],x[2],x[1],x[2],x[3],x[4],x[5],x[6],x[7],x[7],x[8],x[9],x[10],x[11],x[11],'exact_disclosure',datetime.now().isoformat(timespec='seconds')) for x in rows[i:i+2000]]); c.commit()
 count=c.execute('select count(*) from financial_facts_pit where ingest_run_id=%s',(run,)).fetchone()[0]; total=c.execute('select count(*) from financial_facts_pit').fetchone()[0]
 present=_readback_keys(c,rows); c.commit()
 print(json.dumps({'run_id':run,'planned_rows':len(rows),'inserted_rows':count,'table_rows':total,'readback_rows':present,'error_files':errors,'readback_ok':present==len(rows)},ensure_ascii=False))
if __name__=='__main__':main()
