import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
 out={'read_only':True,'db_writes':0,'scope':'900250/008700 remaining unexplained','rows':[
 {'key':['900250',2025,4,'CFS','net_income'],'db_value':-13025635375.617334,'fnguide_value':-12738000000.0,'after_annual_fix':{'annual_parent_raw':-13313254,'annual_avg_fx':197.7760905349794,'q3_parent_ytd_raw':51682365,'q3_avg_fx':193.54292307692307,'d6_value':-12635799322.047638,'direct_q4_raw':-64995619,'q4_avg_fx':204.65133333333335,'direct_q4_value':-13301440089.175335},'classification':'still_unexplained','reason':'현재 Q4 DB는 #81 이전 연간 기준 또는 별도 저장 경로로 보이며, 새 연간 D-6와도 FnGuide와도 일치하지 않음'},
 {'key':['008700',2025,4,'CFS','net_income'],'db_value':1168748646.21,'fnguide_value':1177000000.0,'policy_d6':{'annual_parent_raw':4141982,'annual_avg_fx':1422.2168724279834,'q3_parent_ytd_raw':3288602,'q3_avg_fx':1385.284615384615,'value':1335146928.9699278},'direct_q4':{'raw_3m':853380,'q4_avg_fx':1450.9766666666665,'value':1238234467.8},'db_implied_fx':1369.5524223792447,'fx_table_matches':{'q3_avg':1385.284615384615,'q4_avg':1450.9766666666665,'annual_avg':1422.2168724279834,'nearest_monthly_2025_06':1366.9473684210527},'classification':'still_unexplained','reason':'DB 역산 환율 1369.5524가 fin_truth의 분기·누계·연간 평균과 일치하지 않음'}
 ],'assertions':{'count':2,'db_writes':0},'official_kpi_rerun':{'executed':False,'reason':'Claude 공식 측정 중; 이번 작업에서 재실행하지 않음'},'dart013_handoff':{'status':'대기','registration_not_run':True}}
 p=ROOT/'research_outputs/sessionA_isbs_residual7_v9_20261107.json'; p.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(p),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
