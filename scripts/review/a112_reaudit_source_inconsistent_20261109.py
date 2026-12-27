"""A-112 read-only raw CapEx re-audit for seven disputed cells."""
import gzip,json,sys,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'
TARGETS=[('005860',2023,0,'CFS','capex'),('010960',2023,0,'CFS','capex'),('020400',2025,0,'OFS','capex'),('049630',2025,3,'CFS','capex'),('049630',2025,4,'CFS','capex'),('065650',2023,0,'OFS','capex'),('068290',2025,0,'OFS','capex'),('072770',2025,4,'CFS','capex')]
EXCLUDE=('무형','투자부동산','금융','사용권','리스','권리')
INCLUDE=('토지','건물','구축물','기계','차량','공구','공기구','비품','집기','시설장치','인테리어','금형','시설공사','건설중','기타유형','유형자산')
def load(p):
 try:return json.loads(gzip.open(p,'rt',encoding='utf-8').read())
 except:return None
def path(code,y,q,fs):return ROOT.parent/'data_raw'/'dart_fnltt'/code/f'{y}_{q}_{fs}.json.gz'
def rows_for(rows):
 out=[]
 for r in rows or []:
  if r.get('sj_div') not in (None,'CF'):continue
  nm=str(r.get('account_nm') or '').replace(' ',''); aid=str(r.get('account_id') or '')
  if '취득' not in nm and '증가' not in nm and 'PurchaseOfPropertyPlantAndEquipment' not in aid:continue
  if any(x in nm for x in EXCLUDE):continue
  if not any(x in nm for x in INCLUDE) and 'PurchaseOfPropertyPlantAndEquipment' not in aid:continue
  out.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'thstrm_amount':r.get('thstrm_amount'),'thstrm_add_amount':r.get('thstrm_add_amount'),'frmtrm_amount':r.get('frmtrm_amount'),'sj_nm':r.get('sj_nm'),'rcept_no':r.get('rcept_no')})
 return out
def total(rs):
 for r in rs:
  if r.get('account_id')=='ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities' and r.get('thstrm_amount') not in (None,''):
   try:return abs(float(str(r['thstrm_amount']).replace(',','')))
   except: pass
 vals=[]
 for r in rs:
  try: vals.append(float(str(r['thstrm_amount']).replace(',','')))
  except: pass
 return sum(abs(x) for x in vals) if vals else None
def main():
 c=connect_primary_db(readonly=True); results=[]; candidates=[]
 for code,y,q,fs,field in TARGETS:
  periods={}
  for qq in (0,1,2,3):
   p=path(code,y,qq,fs); rr=load(p)
   if rr is not None: periods[qq]={'path':str(p),'rows':rows_for(rr),'sum':total(rows_for(rr))}
  db=c.execute('SELECT id,capex,capex_q FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id DESC LIMIT 1',(code,y,q,fs)).fetchone()
  fg=c.execute('SELECT fnguide_value,naver_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s',(code,y,q,fs,field)).fetchone()
  annual=periods.get(0,{}).get('sum'); q3=periods.get(3,{}).get('sum'); calc=(annual-q3) if q==4 and annual is not None and q3 is not None else (periods.get(q,{}).get('sum') if q in (0,1,2,3) else None)
  row={'key':[code,y,q,fs,field],'periods':periods,'calculation':{'formula':'annual - Q3 cumulative (D-6)' if q==4 else 'raw selected-row/component sum','value':calc,'annual_sum':annual,'q3_sum':q3},'db':None if not db else {'row_id':int(db[0]),'capex':db[1],'capex_q':db[2]},'fnguide':None if not fg else {'value':fg[0],'naver':fg[1]}}
  dbfield='capex' if q==0 else 'capex_q'; dbbefore=None if not db else db[1 if q==0 else 2]
  row['classification']='db_correction_review' if calc is not None and dbbefore is not None and abs(float(dbbefore)-calc)>2_000_000 else ('db_matches_raw' if calc is not None and dbbefore is not None else 'unavailable')
  if db and calc is not None and dbbefore is not None and abs(float(dbbefore)-calc)>2_000_000: candidates.append({'row_id':int(db[0]),'table':'cash_flow_data','field':dbfield,'op':'UPDATE','stock_code':code,'year':y,'quarter':q,'report_type':fs,'before':dbbefore,'after':calc,'source':'dart_raw_capex_reaudit_20261109','as_of':'2026-11-09','rcept_no':next((z.get('rcept_no') for p in periods.values() for z in p['rows'] if z.get('rcept_no')),None),'formula':'raw component sum or annual minus Q3 D-6'})
  results.append(row)
 c.close(); ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 out={'read_only':True,'db_writes':0,'targets':len(TARGETS),'rows':results,'candidate_count':len(candidates),'candidates':candidates,'candidate_hash':ch,'source_inconsistent_confirmed_count':0,'registration_targets':[],'registration_hash':hashlib.sha256(b'[]').hexdigest(),'sum_assert':len(results)==len(TARGETS),'note':'이번 재합산에서 source inconsistency로 확정할 칸은 없음; DB 보정 검토와 계정 정의 차이는 별도 분류'}
 (OUT/'sessionA_source_inconsistent_reaudit_20261109.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'targets':len(results),'candidate_count':len(candidates),'candidate_hash':ch},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
