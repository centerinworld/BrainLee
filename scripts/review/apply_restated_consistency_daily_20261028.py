#!/usr/bin/env python3
"""Daily unified restatement planner. Dry-run only until separately approved.

The future apply path must discover new DART receipt dates, require a complete
company-year-FS restated set, use fin_truth.financial_target_rows, preserve the
existing FnGuide/Naver confirmation gate, and write one audited transaction.
This file intentionally performs no DB writes in its current review phase.
"""
import argparse,json
def main():
    p=argparse.ArgumentParser(); p.add_argument('--apply',action='store_true'); a=p.parse_args()
    if a.apply: raise SystemExit('daily unified apply is review-only; approval and activation are pending')
    print(json.dumps({'dry_run':True,'db_writes':0,'status':'review_only','policy':'company-year-fs atomic restated consistency'}))
if __name__=='__main__': main()
