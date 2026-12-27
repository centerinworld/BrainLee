#!/usr/bin/env python3
"""PIT financial facts DDL; dry-run by default, public schema apply is gated."""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
DDL = """CREATE TABLE IF NOT EXISTS financial_facts_pit (
 stock_code TEXT NOT NULL, fiscal_year INTEGER NOT NULL, fiscal_quarter INTEGER NOT NULL,
 report_type TEXT NOT NULL CHECK (report_type IN ('CFS','OFS')),
 field TEXT NOT NULL, value NUMERIC, value_kind TEXT NOT NULL,
 available_at DATE NOT NULL, source_rcept_no TEXT NOT NULL,
 source_report TEXT NOT NULL, valid_until DATE, ingest_run_id TEXT NOT NULL,
 PRIMARY KEY(stock_code,fiscal_year,fiscal_quarter,report_type,field,available_at,source_rcept_no)
);
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS fiscal_year INTEGER;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS fiscal_quarter INTEGER;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS source_rcept_no TEXT;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS valid_until DATE;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS ingest_run_id TEXT;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS year INTEGER;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS quarter INTEGER;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS rcept_dt TEXT;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS available_basis TEXT;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS recorded_at TEXT;
ALTER TABLE financial_facts_pit ADD COLUMN IF NOT EXISTS run_id TEXT;
CREATE INDEX IF NOT EXISTS idx_fin_facts_pit_lookup
 ON financial_facts_pit(stock_code,fiscal_year,fiscal_quarter,field,available_at DESC);
"""
def main():
 p=argparse.ArgumentParser(); p.add_argument('--apply',action='store_true'); p.add_argument('--approval-ref'); a=p.parse_args()
 if a.apply and a.approval_ref != 'user_approved_20261030_pit_table': raise SystemExit('approval_ref required')
 if a.apply:
  from db_compat import connect_primary_db
  c=connect_primary_db(timeout=60)
  for stmt in DDL.split(';'):
   if stmt.strip(): c.execute(stmt)
  c.commit(); print(json.dumps({'mode':'apply','table':'financial_facts_pit','approval_ref':a.approval_ref},ensure_ascii=False)); return
 print(json.dumps({'mode':'dry-run','statements':DDL.split(';'),'apply_allowed':True},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
