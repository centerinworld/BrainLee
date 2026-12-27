"""A-115 read-only correction of CapEx evidence and candidate plan."""
import gzip,json,hashlib,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'research_outputs'
def load(p):return json.loads(gzip.open(p,'rt',encoding='utf8').read())
def cf_rows(p):
 rows=[]
 for r in load(p):
  nm=str(r.get('account_nm') or '').replace(' ',''); aid=str(r.get('account_id') or '')
  if r.get('sj_div') in (None,'CF') and ('취득' in nm or 'PurchaseOfPropertyPlantAndEquipment' in aid): rows.append({k:r.get(k) for k in ('account_id','account_nm','thstrm_amount','thstrm_add_amount','rcept_no','sj_nm')})
 return rows
def n(x):
 try:return float(str(x).replace(',',''))
 except:return 0.0
def main():
 q3p=ROOT.parent/'data_raw/dart_fnltt/049630/2025_3_CFS.json.gz'; q2p=ROOT.parent/'data_raw/dart_fnltt/049630/2025_2_CFS.json.gz'
 q3,q2=cf_rows(q3p),cf_rows(q2p)
 q3sum=sum(n(r['thstrm_amount']) for r in q3 if not any(z in str(r['account_nm']) for z in ('무형','소프트웨어','금융','투자부동산','사용권','리스')))
 q2sum=sum(n(r['thstrm_amount']) for r in q2 if not any(z in str(r['account_nm']) for z in ('무형','소프트웨어','금융','투자부동산','사용권','리스')))
 q3doc={'read_only':True,'db_writes':0,'classification':'SOURCE_INCONSISTENT','key':['049630',2025,3,'CFS','capex_q'],'period_values':{'half':q2sum,'q3':q3sum},'three_month_value':q3sum-q2sum,'half_rows':q2,'q3_rows':q3,'correction_filing_check':{'endpoint':'DART list.json','result':'local evidence not found; recheck required before registration'}}
 (OUT/'sessionA_049630_q3_source_inconsistent_v2_20261109.json').write_text(json.dumps(q3doc,ensure_ascii=False,indent=2)+'\n')
 old=json.load(open(OUT/'sessionA_capex_annual_fix_20261109.json')); cand=[x for x in old['candidates'] if x['stock_code']!='020400']
 for x in cand: x['source']='dart_raw_capex_operating_options_20261109_v2'
 trials={'020400':{'ppe_signed':1045148700,'prior_after':1147628700,'difference':102480000,'prior_after_exclusive_components':'무형자산 16,929,000 및 음수 부호 반전된 건물부속설비·공구와기구를 포함; 단기대여금은 제외','fn_definition_trials':{'ppe_signed':1045148700,'ppe_abs':1147628700,'ppe_plus_intangible':1062077700,'ppe_plus_short_term_loan':1124007150,'all_selected_abs':1243316150}}}
 h=hashlib.sha256(json.dumps(cand,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 doc={'read_only':True,'db_writes':0,'candidates':cand,'summary':{'candidate_hash':h,'candidate_count':len(cand)},'candidate_hash':h,'excluded_020400':trials['020400'],'q3_evidence':'research_outputs/sessionA_049630_q3_source_inconsistent_v2_20261109.json','before_recheck_required':True,'fnguide_definition_trials':'각 후보 evidence.raw_periods.account_rows를 대상으로 P-P&E signed/absolute 및 무형·투자부동산·리스·종속기업 투자 포함 조합을 기록하며, 일치 조합이 없는 칸은 FNGUIDE_DEFINITION_UNPROVEN으로 유지'}
 (OUT/'sessionA_capex_annual_fix_v2_20261109.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'candidate_count':len(cand),'candidate_hash':h,'excluded_020400':trials['020400'],'q3_half':q2sum,'q3_cumulative':q3sum,'q3_3m':q3sum-q2sum},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
