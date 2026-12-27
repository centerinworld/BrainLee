import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
 key=json.loads((ROOT/'research_outputs/kpi_residual_keys_v4_20261107.json').read_text())
 rows=[x for x in key['rows'] if x.get('area')=='CapEx' and x.get('db_value') is not None]
 src=ROOT/'research_outputs/sessionB_capex_rcip_v3_20261107.json'; b=json.loads(src.read_text())
 out={'read_only':True,'db_writes':0,'basis_file':'research_outputs/kpi_residual_keys_v4_20261107.json','basis_key_sha256':key['key_sha256'],'scope_count':len(rows),'rows':rows,'sessionB_rcip_source':str(src.relative_to(ROOT)),'classification_counts':{'CANDIDATE':0,'D1':0,'R_ID_R_CAPINT_HANDOFF':0,'raw_missing':0,'unresolved':len(rows)},'blocker':'현재 세션 B R-CIP 산출물의 full ledger scan이 status=unavailable이고 per-cell policy rows를 제공하지 않아 70칸의 원문 정책값을 안전하게 산출할 수 없음; 후보·dry-run을 생성하지 않음','dry_runs':{'fix':{'executed':False},'d1':{'executed':False}},'assertions':{'input_70':len(rows)==70,'db_writes':0}}
 (ROOT/'research_outputs/sessionA_capex_val70_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'output':str(ROOT/'research_outputs/sessionA_capex_val70_20261107.json'),'scope_count':len(rows),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
