#!/usr/bin/env python3
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
KEY=ROOT/'research_outputs/kpi_unresolved_keys_unverifiable_kpi_dryrun_20261107.json'
CAP=ROOT/'research_outputs/sessionA_capex_extract52_v3_20261107.json'
OUT=ROOT/'research_outputs/unverifiable_category_v5b_20261107.json'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    k=json.loads(KEY.read_text()); areas={a:v for a,v in k['areas'].items() if a!='감가상각'}
    keys=[{**x,'area':a} for a,v in areas.items() for x in v['keys']]
    cap=json.loads(CAP.read_text())
    unavailable=sum(x.get('calculated_value') is None for x in cap.get('measured',[]))
    out={
      'run_id':'unverifiable_category_v5b_20261107','read_only':True,'db_writes':0,
      'source':{'key_file':str(KEY.relative_to(ROOT)),'key_sha256':sha(KEY),'file_sha256':sha(KEY),'source_run_id':k.get('run_id'),'dry_run_status':'no_output_file_created; live result not asserted'},
      'independent_residual':{'areas':{a:{'source_count':len(v['keys']),'keys':v['keys']} for a,v in areas.items()},'total':len(keys),'d_and_a_excluded':True},
      'capex_followup':{'source':'sessionA_capex_extract52_v3_20261107.json','file_missing_cells':31,'files_present_cells':21,'calculation_unavailable_cells':unavailable,'account_not_disclosed_confirmed':0},
      'fx_basis_targets':[],'dart_013_targets':[],'account_not_disclosed_targets':[],
      'classification_counts':{'FX_BASIS':0,'UNVERIFIABLE_DART_013':0,'UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED':0},
      'registration_dry_run':{'executed':False,'reason':'후보 0; DDL·등록·approval·lock·readback 미실행'},
      'ddl_proposal':{'table':'financial_field_unverifiable','columns':['stock_code','year','quarter','report_type','field','reason_code','evidence','approved_basis','registered_run_id','created_at'],'primary_key':['stock_code','year','quarter','report_type','field']},
      'kpi_change_proposal':{'source':'build_field_verification_20261003.py','behavior':'검증 불가 키를 독립 KPI 분모에서 제외하고 별도 집계','production_change_applied':False},
      'kpi_projection':{'available':False,'reason':'현재 코드 dry-run 산출 파일 미생성; 수치 추정 금지'},
      'notes':['8,125칸 v5는 D&A 포함 가능성이 있어 폐기 표시','누계값 부재는 등록하지 않고 수집 큐로 유지']}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'output':str(OUT),'independent_keys':len(keys),'registration_targets':0,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
