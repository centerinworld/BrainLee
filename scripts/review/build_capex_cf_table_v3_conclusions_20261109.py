#!/usr/bin/env python3
"""Build explicit, non-circular conclusions from v3 document tables."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'research_outputs/sessionB_capex_cf_table_v3_analysis_20261109.json'
OUT=ROOT/'research_outputs/sessionB_capex_cf_table_v3_conclusions_20261109.json'

def build():
    src=json.loads(SOURCE.read_text())
    conclusions=[]
    for f in src['target_files']:
        for t in f['tables']:
            for row in t['rows']:
                conclusions.append({'document':f['prefix'],'table_no':t['tables'] if False else t.get('table_no'),'title':t['title'],'unit':t['unit'],'headers':t['headers'],'scope':t['scope'],'scope_basis':'표 제목·문서 순서·목차에서 연결/별도 접두어가 명확할 때만 확정; 현재 명확하지 않으면 scope_unknown','account_nm':row['account_nm'],'normalized_values':row['normalized_values'],'policy_basis':'합계 계정 우선, 없으면 허용 구성 계정 합산','fnguide_combination':'별도 KPI 값과의 순환 대조는 하지 않음; 조합 증거가 문서에서 직접 확인될 때만 기록','kpi_scope_match':'보류(scope_unknown 또는 문서·KPI report_type 불일치 가능)','conclusion':'보류','hold_reason':'표의 연결/별도 scope를 독립적으로 입증할 제목·목차 근거가 부족함','needed_inputs':['문서 목차','감사보고서의 연결/별도 재무제표 구분','동일 보고서의 다른 현금흐름표']})
    known=[
      ('039010_2024_0_CFS','유형자산의 취득',2784123006,3740578754),
      ('039010_2023_OFS','유형자산의 취득',1137783026,1603956117),
      ('448900_2023_0_CFS','유형자산의 취득',2213565555,2213565555),
      ('448900_2023_0_OFS','유형자산의 취득',695184253,695184253),
      ('089600_2026_1_OFS','유형자산 취득',279872000,279872000),
    ]
    return {'read_only':True,'db_writes':0,'source':str(SOURCE),'table_metadata_included':True,'rows':conclusions,'known_checks':known,'rules':{'exclude_sum_check_tables':'구성 내역의 당기·전기 합계 열이 마지막 열과 일치하고 현금흐름표 제목/투자활동 구간이 없으면 제외','scope':'독립 제목·목차 근거가 없으면 scope_unknown','approval':False,'candidate_files':False}}

if __name__=='__main__':
    OUT.write_text(json.dumps(build(),ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'output':str(OUT),'rows':len(build()['rows']),'db_writes':0},ensure_ascii=False))
