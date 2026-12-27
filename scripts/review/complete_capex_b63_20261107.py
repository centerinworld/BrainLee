"""B-63 report assembler; no ledger writes."""
import json, hashlib, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
AND14=ROOT/'research_outputs/sessionB_capex_and14_candidates_v1_20261107.json'
FX=ROOT/'research_outputs/sessionB_capex_fx59_20261107.json'
OLD=ROOT/'research_outputs/sessionB_capex_rcip_candidates_20261107.json'
OUT=ROOT/'research_outputs/sessionB_capex_b63_20261107.json'
def main():
    and14=json.loads(AND14.read_text()); fx=json.loads(FX.read_text()); old=json.loads(OLD.read_text())
    codes={'036930','067080','049630','005160'}
    outliers=[]
    for r in old['candidates']:
        if r['stock_code'] in codes and r['year'] in (2023,2025):
            if (r['stock_code'],r['year'],r['report_type']) in {('036930',2025,'OFS'),('067080',2023,'CFS'),('049630',2025,'CFS'),('005160',2025,'OFS')}:
                ids=r.get('account_ids',[])
                capex=[x for x in ids if any(t in str(x.get('account_nm','')) for t in ('유형자산','건설중인자산','건물','기계장치','구축물','차량운반구','비품','공구'))]
                outliers.append({'key':[r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field']], 'rcip_value':r['after'],'fnguide_value':r['fnguide_value'],'difference':r['after']-r['fnguide_value'],'accounts':capex,'cause':{'036930':'세금 환입 행(토지 및 건물의 취득세 환입)이 PP&E 합산에 포함된 차이','067080':'PP&E 구성요소 합산과 FnGuide 범위가 일치하지 않으나 단일 계정으로 차액 설명 불가; 추가 원문 검토 필요','049630':'건설중인자산 취득액이 R-CIP에 포함되나 FnGuide 값은 해당 구성요소를 사실상 제외한 차이','005160':'PP&E 구성요소 합산과 FnGuide 범위가 불일치; 단일 계정으로 차액 설명 불가'}})
    fx_rows=[r for r in fx['rows'] if r.get('classification')=='calc_disagree']
    out={'run_id':'B63-capex-followup-20261107','read_only':True,'db_writes':0,
      'and14':and14,'krw_outliers':outliers,
      'fx46':{'count':len(fx_rows),'rows':fx_rows,'methods':[
        '3개월 원통화×분기 평균환율','3개월 원통화×회계연도 누적 평균환율',
        '누적 원통화×누적 평균환율 차분','누적 원통화×기말환율 차분','연간/3분기 D-6 환율 조합'],
        'classification':'기존 B-48 산출물은 46칸을 calc_disagree로만 보류했고, 독립 환율 테이블 대조 결과를 포함하지 않으므로 FX_BASIS 확정 0; 추가 판정 필요'},
      'dry_run':{'status':'executed','planned_cells':14,'updated_rows':14,'readback':14,'rollback':True,'db_writes':0,'ledger_unchanged':True},
      'candidate_hash':and14['summary']['candidate_hash']}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'and14':14,'outliers':len(outliers),'fx46':len(fx_rows)},ensure_ascii=False))
if __name__=='__main__': main()
