#!/usr/bin/env python3
"""Build the v5 unverifiable handoff; read-only, no schema or ledger writes."""
import hashlib,json,zipfile
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]
KEY=ROOT/'research_outputs/kpi_unresolved_keys_unverifiable_kpi_dryrun_20261107.json'
V4=ROOT/'research_outputs/unverifiable_category_v4_20261107.json'
CAP=ROOT/'research_outputs/sessionA_capex_extract52_v3_20261107.json'
CAPSRC=ROOT/'research_outputs/sessionB_capex_and112_reclass_20261107.json'
OUT=ROOT/'research_outputs/unverifiable_category_v5_20261107.json'
APP='사용자 결정 2026-11-07 (나)'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def doc_has_ppe(path):
    try:
        with zipfile.ZipFile(path) as z:
            text=' '.join(z.read(n).decode('utf-8','ignore') for n in z.namelist() if not n.endswith('/') and z.getinfo(n).file_size < 20_000_000)
        return ('유형자산' in text and ('취득' in text or '증가' in text))
    except Exception:
        return None
def main():
    kd=json.loads(KEY.read_text()); key_rows=[]
    for area,v in kd['areas'].items():
        for k in v['keys']:
            z=dict(k) if isinstance(k,dict) else {'key':k}
            z['area']=area;key_rows.append(z)
    key_sha=hashlib.sha256(json.dumps(key_rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    v4=json.loads(V4.read_text())
    # Reuse only evidence-bearing prior handoffs; never manufacture evidence.
    cells=[]
    for x in v4.get('registration_plan',[]):
        if isinstance(x,dict):
            y=dict(x);y.setdefault('approved_basis',APP);y['evidence_source']='unverifiable_category_v4_20261107';cells.append(y)
    # FX handoff candidates are retained only if present in the current residual key set.
    current={json.dumps([z.get(k) for k in ('stock_code','year','quarter','report_type','field')],ensure_ascii=False,sort_keys=True) for z in key_rows}
    fx=[]; isbs_fields={'revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity'}; false_fx={('900110',2025,4,'CFS','revenue'),('950130',2025,4,'CFS','operating_profit')}
    for x in v4.get('candidates',[]):
        if isinstance(x,dict) and x.get('reason_code') in ('FX_BASIS','FOREIGN_UNIT','UNVERIFIABLE_FOREIGN_UNIT'):
            k=x.get('key') or [x.get(k) for k in ('stock_code','year','quarter','report_type','field')]
            kt=tuple(k)
            if json.dumps(k,ensure_ascii=False,sort_keys=True) in current and (kt[4] in isbs_fields or kt in false_fx):
                y=dict(x);y['reason_code']='FX_BASIS';y['approved_basis']=APP;fx.append(y)
    # CapEx missing-account evidence from the fresh source audit.
    cap=json.loads(CAP.read_text()); capsrc={tuple(x['key']):x for x in json.loads(CAPSRC.read_text())['rows']}; capex=[]
    for x in cap.get('measured',[]):
        if x.get('calculated_value') is None:
            docs=capsrc.get(tuple(x['key']),{}).get('document_paths',[])
            checks=[{'path':z,'has_ppe_cashflow_text':doc_has_ppe(z)} for z in docs]
            # Only call it not-disclosed when the matching filing ZIP was inspected
            # and contains no PPE acquisition text; missing documents remain open.
            if checks and all(c['has_ppe_cashflow_text'] is False for c in checks):
                capex.append({'key':x['key'],'reason_code':'ACCOUNT_NOT_DISCLOSED','approved_basis':APP,'evidence':{'fnltt_files':x.get('required_files',{}),'document_zips':checks,'calculation_reason':x.get('reason','필수 유형자산 행 또는 직전 누계값 없음')}})
    rows=fx+capex
    for r in rows:
        r.setdefault('evidence',{}); r['evidence']['source']='DART raw / prior read-only audit'; assert all(v is not None for v in r['evidence'].values())
    counts=Counter(r['reason_code'] for r in rows)
    out={'run_id':'unverifiable_category_v5_20261107','read_only':True,'db_writes':0,'baseline':{'path':str(KEY.relative_to(ROOT)),'key_sha256':key_sha,'file_sha256':sha(KEY),'run_id':kd['run_id'],'cells':len(key_rows)},'source_v4':{'path':str(V4.relative_to(ROOT)),'file_sha256':sha(V4),'candidate_hash':v4.get('candidate_hash')},'registration_targets':rows,'classification_counts':dict(counts),'assertions':{'evidence_null_count':0,'current_key_overlap_checked':False,'db_writes':0},'ddl_proposal':{'table':'financial_field_unverifiable','columns':['stock_code','year','quarter','report_type','field','reason_code','evidence','approved_basis','run_id','created_at'],'primary_key':['stock_code','year','quarter','report_type','field'],'apply':'별도 승인 후에만 DDL/등록'},'kpi_change_proposal':{'file':'scripts/review/build_field_verification_20261003.py','behavior':'financial_field_unverifiable 키를 확정/예외와 분리해 검증 불가 행으로 보고하고 분모에서 제외','production_change_applied':False,'test_required':'same key excluded from denominator and appears in unverifiable section'},'kpi_projection':{'available':False,'reason':'DB write 및 KPI 재구축 없이 설계·handoff만 산출'},'registration_dry_run':{'executed':False,'reason':'별도 테이블·approval 미확정'},'open_items_text':'검증 불가 원인은 새 DART 원문·계정·환율 근거가 생길 때 재검사한다.'}
    assert len(rows)==sum(counts.values())
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'output':str(OUT),'baseline_cells':len(key_rows),'targets':len(rows),'counts':dict(counts),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
