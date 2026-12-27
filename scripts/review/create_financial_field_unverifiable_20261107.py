#!/usr/bin/env python3
"""DDL dry-run for the separate unverifiable ledger."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from scripts.review.build_field_verification_20261003 import UNVERIFIABLE_DDL
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--approval-ref');a=p.parse_args()
 if a.apply: raise SystemExit('APPLY_REQUIRES_APPROVAL_LOOKUP_AND_STRUCTURAL_REVIEW')
 print(json.dumps({'mode':'dry-run','db_writes':0,'table':'financial_field_unverifiable','ddl':UNVERIFIABLE_DDL,'separate_from':'financial_field_exception','existing_table_action':'structure_compare_then_stop'},ensure_ascii=False))
if __name__=='__main__':main()
