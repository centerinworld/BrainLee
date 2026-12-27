"""A-110: reclassify prior CapEx source inconsistencies by raw period semantics."""
import gzip,json,sys,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import fin_truth
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'
FOREIGN={'008700','900070','900140','900250','900260','900310','950220'}
def load(p):
 try:return json.loads(gzip.open(p,'rt',encoding='utf-8').read())
 except:return None
def path(code,y,q,fs):return ROOT.parent/'data_raw'/'dart_fnltt'/str(code)/f'{y}_{q}_{fs}.json.gz'
def pick(rows):return fin_truth.select_cf_total(rows,'capex',allow_cip_addon=True,allow_component_id_reclassification=True,allow_capitalized_borrowing_cost=True) if rows else None
def num(row,col='thstrm_amount'):
 try:return None if row is None or row.get(col) in (None,'') else float(str(row[col]).replace(',',''))
 except:return None
def main():
 old=json.load(open(OUT/'sessionA_capex_rule_on_v5_20261109.json'))
 evidence_by={tuple(r[k] for k in ('stock_code','year','quarter','report_type','field')):r for r in json.load(open(OUT/'sessionA_unverifiable_source_inconsistent_v5_20261108.json'))['registration_targets']}
 rows=[r for r in old['rows'] if r['classification']=='source_inconsistent_confirmed']
 out=[]; counts={}
 for r in rows:
  code,y,q,fs,field=r['key']; code=str(code); paths=r['raw_paths']; raw=[load(Path(p)) for p in paths]
  if code in FOREIGN: cls='fx_basis_foreign_unit'; reason='외화 종목: 환율 기준 분리 필요'; basis='foreign'
  else:
   target=raw[0] if raw else None; hit=pick(target)
   sample=[z for z in (target or []) if z.get('sj_div')=='CF' and ('취득' in str(z.get('account_nm')) or 'PurchaseOfPropertyPlantAndEquipment' in str(z.get('account_id')))]
   cols=[{'account_id':z.get('account_id'),'account_nm':z.get('account_nm'),'thstrm_amount':z.get('thstrm_amount'),'thstrm_add_amount':z.get('thstrm_add_amount'),'frmtrm_amount':z.get('frmtrm_amount'),'sj_nm':z.get('sj_nm')} for z in sample]
   basis='unknown'
   for z in sample:
    if z.get('thstrm_add_amount') not in (None,''): basis='thstrm_and_thstrm_add_present'
    elif q in (2,3): basis='thstrm_amount_only_ambiguous'
   # If the raw row is a standalone 3M value, do not call a cumulative decline an inconsistency.
   if basis=='thstrm_amount_only_ambiguous': cls='period_basis_rule_candidate'
   elif hit is None: cls='source_inconsistent_unresolved'
   else: cls='source_inconsistent_confirmed'
   reason={'period_basis_rule_candidate':'분기 CF에 thstrm_amount만 있고 thstrm_add_amount가 없어 단독/누계 의미를 추가 판정해야 함','source_inconsistent_confirmed':'보고서 컬럼 의미를 확인해도 원문 정합성 불일치','source_inconsistent_unresolved':'취득 계정 또는 필요한 원문 값이 없어 판정 불가'}[cls]
   basis=basis
  out.append({**r,'classification':cls,'period_basis':basis,'reason':reason,'raw_account_rows':cols if code not in FOREIGN else [],'absolute_value_check':None if code in FOREIGN else True})
  counts[cls]=counts.get(cls,0)+1
 assert sum(counts.values())==29
 confirmed=[]
 for x in out:
  if x['classification']!='source_inconsistent_confirmed': continue
  ev=evidence_by.get(tuple(x['key']))
  if ev: confirmed.append({**ev,'reason_code':'UNVERIFIABLE_SOURCE_INCONSISTENT','approved_basis':'사용자 결정 2026-11-08','approval_ref':'unverifiable_srcincon_20261109_v3','methods_tested':{'period_basis':x['period_basis'],'off_value':x['off_value'],'on_value':x['on_value'],'db_value':x['db_value'],'fnguide_value':x['fnguide_value']}})
 raw=json.dumps(confirmed,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); h=hashlib.sha256(raw).hexdigest()
 doc={'read_only':True,'db_writes':0,'input_count':29,'classification_counts':counts,'sum_assert':sum(counts.values())==29,'rows':out,'registration_targets':confirmed,'registration_hash':h,'prior_hashes_discarded':['94255c8161c7','57d18112a076','956a483df3f8']}
 (OUT/'sessionA_source_inconsistent_reclass_20261109.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n')
 (OUT/'sessionA_unverifiable_source_inconsistent_v3_20261109.json').write_text(json.dumps({'read_only':True,'db_writes':0,'registration_targets':confirmed,'registration_hash':h},ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'classification_counts':counts,'registration_count':len(confirmed),'registration_hash':h},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
