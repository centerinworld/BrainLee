"""Read-only audit of CapEx source-inconsistent requests."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
from typing import Mapping

def sha256(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024), b''): h.update(chunk)
    return h.hexdigest()

def period_label(request: Mapping) -> str:
    y=int(request['key']['year']); q=int(request['key']['quarter'])
    return {0:str(y),1:f'{y}.03',2:f'{y}.06',3:f'{y}.09',4:f'{y}.12'}[q]

def source_inconsistent(request: Mapping) -> bool:
    values = request.get('inconsistency', {}).get('raw_period_values') or {}
    present = [values.get(str(q)) for q in (1, 2, 3, 0)]
    if any(a is not None and b is not None and abs(b) < abs(a) for a, b in zip(present, present[1:])):
        return True
    return any(a is not None and b is not None and a * b < 0 for a, b in zip(present, present[1:]))

def period_scope(request: Mapping) -> dict:
    key = request['key']
    return {'stock_code': str(key['stock_code']), 'year': int(key['year']),
            'quarter': int(key['quarter']), 'report_type': str(key['report_type']),
            'field': str(key['field']), 'period_basis': request.get('period_basis'),
            'report_code': request.get('report_code')}

def report_matches(item: Mapping, request: Mapping) -> bool:
    name=str(item.get('report_nm') or '')
    key=request['key']; q=int(key['quarter'])
    if q == 0: report_kind = '사업보고서'
    elif q == 2: report_kind = '반기보고서'
    else: report_kind = '분기보고서'
    # DART list metadata is report-level only; never use it to claim CFS/OFS scope.
    code = str(item.get('reprt_code') or item.get('report_code') or '')
    return (period_label(request) in name and report_kind in name and
            (not code or code == str(request.get('report_code') or '')))

def audit_request(request: Mapping, list_path: Path) -> dict:
    key=request['key']; base={'key':key,'period_scope':period_scope(request),
                               'source_inconsistent':source_inconsistent(request),
                               'report_code':request.get('report_code'),'period_basis':request.get('period_basis'),
                               'apply_performed':False,'subset_sum_inference':False}
    if not list_path.is_file():
        return {**base,'classification':'MISSING_SOURCE','correction_evidence':[],'raw_paths_present':False,'recalculation_ready':False,'next_action':'obtain same-period DART list metadata; do not replace'}
    digest=sha256(list_path)
    try: rows=json.loads(list_path.read_text(encoding='utf-8'))
    except (OSError,UnicodeDecodeError,json.JSONDecodeError) as exc:
        return {**base,'classification':'MISSING_SOURCE','evidence':[{'path':str(list_path),'sha256':digest}],'raw_paths_present':False,'recalculation_ready':False,'error':type(exc).__name__,'next_action':'re-fetch/validate list metadata; do not replace'}
    if not isinstance(rows,list):
        return {**base,'classification':'MISSING_SOURCE','evidence':[{'path':str(list_path),'sha256':digest}],'raw_paths_present':False,'recalculation_ready':False,'next_action':'re-fetch list metadata; do not replace'}
    same=[r for r in rows if report_matches(r,request)]
    corrections=[r for r in same if '[기재정정]' in str(r.get('report_nm') or '')]
    evidence=[{'path':str(list_path),'sha256':digest,'rcept_no':r.get('rcept_no'),'rcept_dt':r.get('rcept_dt'),'report_nm':r.get('report_nm'),'scope':'unknown (DART list has no CFS/OFS field)'} for r in corrections]
    base.update({'evidence':[{'path':str(list_path),'sha256':digest}], 'same_period_reports':[{k:r.get(k) for k in ('report_nm','rcept_no','rcept_dt','rm')} for r in same], 'correction_evidence':evidence, 'scope_check':{'requested':key['report_type'],'available_in_list':False,'result':'unconfirmed'}})
    raw_paths = request.get('inconsistency', {}).get('raw_paths') or []
    base['raw_paths_present'] = bool(raw_paths) and all(Path(p).is_file() for p in raw_paths)
    if corrections:
        base.update(classification='CORRECTION_FOUND',recalculation_ready=False,next_action='inspect correction document and requested CFS/OFS table; evidence only; no replacement candidate')
    elif same:
        base.update(classification='NO_CORRECTION_FOUND',recalculation_ready=bool(base['source_inconsistent'] and base['raw_paths_present']),next_action='retain SOURCE_INCONSISTENT; separately approved candidate/apply workflow required')
    else:
        base.update(classification='MISSING_SOURCE',recalculation_ready=False,next_action='obtain exact report-period list entry; do not infer correction absence')
    return base

def run(request_path: Path, data_raw: Path) -> dict:
    payload=json.loads(request_path.read_text(encoding='utf-8')); requests=payload.get('requests',[])
    results=[audit_request(r,data_raw/'dart_doc_q'/str(r['key']['stock_code'])/'_list_q.json') for r in requests]
    return {'read_only':True,'db_writes':0,'apply_performed':False,'subset_sum_inference':False,
            'request_count':len(requests),'results':results,
            'classification_counts':{k:sum(r['classification']==k for r in results) for k in sorted({r['classification'] for r in results})}}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--request',type=Path,required=True); ap.add_argument('--data-raw',type=Path,required=True); ap.add_argument('--output',type=Path,required=True); a=ap.parse_args()
    result=run(a.request,a.data_raw)
    if result['request_count']!=36 or len(result['results'])!=36: raise SystemExit(f"expected 36 requests/results, got {result['request_count']}/{len(result['results'])}")
    a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); print(json.dumps({'output':str(a.output),'request_count':36,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
