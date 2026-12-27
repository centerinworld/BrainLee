#!/usr/bin/env python3
"""Build Q3CMP9 FnGuide-primary external-direction evidence."""
import csv, json, math
from pathlib import Path
FIELDS=("stock_code","field","before","after","fnguide_value","abs_fnguide_minus_after","abs_fnguide_minus_before","closer_to_after","within_fnguide_rounding","naver_value","naver_url","naver_missing","ready","reason")
def _finite(v): return v is not None and math.isfinite(float(v))

def validate_non_candidate_evidence(records, minimum=5):
    """Validate saved, row-level evidence for rejected candidate samples.

    A non-candidate is useful review evidence only when its rejection reason is
    explicit and the DART raw lookup receipt is preserved alongside it.
    """
    if len(records) < minimum:
        raise ValueError(f"need at least {minimum} non-candidate records")
    for i, row in enumerate(records):
        if row.get('ready') is not False:
            raise ValueError(f"record {i} is not a rejected candidate")
        if not row.get('reason'):
            raise ValueError(f"record {i} has no rejection reason")
        for key in ('raw_path', 'raw_sha256', 'account_id', 'raw_match_count'):
            if not row.get(key):
                raise ValueError(f"record {i} missing {key}")
        if int(row['raw_match_count']) < 0:
            raise ValueError(f"record {i} has invalid raw_match_count")
        if 'raw_thstrm_amount' not in row:
            raise ValueError(f"record {i} missing raw_thstrm_amount receipt")
    return True

def build(rows):
    out=[]
    for r in rows:
        b,a,fg=r.get('before'),r.get('after'),r.get('fnguide_value',r.get('fnguide'))
        if fg is None: reason='fnguide_missing'
        elif not _finite(a): reason='after_missing'
        else:
            da=abs(float(fg)-float(a)); db=abs(float(fg)-float(b)) if _finite(b) else None; closer=db is None or da<db; within=da<=100_000_000.0
            reason='ready' if closer and within else ('fnguide_outside_rounding' if closer else 'fnguide_closer_to_before')
            out.append({**r,'fnguide_value':float(fg),'abs_fnguide_minus_after':da,'abs_fnguide_minus_before':db,'closer_to_after':closer,'within_fnguide_rounding':within,'ready':closer and within,'reason':reason}); continue
        out.append({**r,'fnguide_value':fg,'abs_fnguide_minus_after':None,'abs_fnguide_minus_before':None,'closer_to_after':False,'within_fnguide_rounding':False,'ready':False,'reason':reason})
    return out
def _write(path, rows):
    with Path(path).open('w', newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,extrasaction='ignore'); w.writeheader(); w.writerows(rows)
def main(inp,outp,ready_out=None):
    result=build([json.loads(x) for x in Path(inp).read_text().splitlines() if x.strip()]); _write(outp,result)
    if ready_out: _write(ready_out,[r for r in result if r['ready']])
    print(json.dumps({'candidate_checks':len(result),'ready':sum(r['ready'] for r in result),'no_external':sum(r['reason']=='fnguide_missing' for r in result),'disputed':sum(r['reason']=='fnguide_closer_to_before' for r in result),'db_writes':0},sort_keys=True))
if __name__=='__main__':
    import argparse; p=argparse.ArgumentParser(); p.add_argument('input'); p.add_argument('output'); p.add_argument('--ready-output'); a=p.parse_args(); main(a.input,a.output,a.ready_output)
