#!/usr/bin/env python3
"""D&A FnGuide 직접 후보 적용기 골격. 현재는 dry-run만 허용한다."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / 'research_outputs/da_fnguide_direct_candidates_v2_20261030.json'

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    obj = json.loads(INPUT.read_text())
    if a.apply:
        raise SystemExit('--apply is disabled pending Claude review')
    print(json.dumps({'mode':'dry-run','input_sha256':hashlib.sha256(INPUT.read_bytes()).hexdigest(),
                      'approval_ref':obj.get('approval_ref'),'candidate_rows':len(obj.get('rows',[])),
                      'planned_changes':0,'group_failures':0,'db_writes':0}, ensure_ascii=False))

if __name__ == '__main__':
    main()
