"""Residual IS/BS cells after D-1 exception registration; read-only."""
import json,sys,hashlib
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(Path(__file__).resolve().parent))
from db_compat import connect_primary_db
import sessionA_isbs_unresolved_20261106_v7 as v7

KEY=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json';OUT=ROOT/'research_outputs/sessionA_isbs_v8_20261106.json'
APP='D-1 조건부 승인(사용자 10-09)'
def main():
 d=json.loads(KEY.read_text());c=connect_primary_db(readonly=True); exc={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])) for r in c.execute('select stock_code,year,quarter,report_type,field from financial_field_exception')}; residual=[]
 for x in d['areas']['손익·재무상태']['keys']:
  k=(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x['field']))
  if k not in exc:residual.append(x)
 rows=[];counts=Counter();cands=[];exceptions=[]
 for x in residual:
  code=str(x['stock_code']);y=int(x['year']);q=int(x['quarter']);fs=x['report_type'];f=x['field']
  if code.startswith('9'):
   rows.append(dict(x,reason_code='currency_unverified',scope='excluded',reason_detail='9xxxxx 해외상장·통화 단위 미검증'));counts['currency_unverified']+=1;continue
  ev,meta=v7.evidence(code,y,q,fs,f);db=x.get('db_value');fg=x.get('fnguide_value');nv=x.get('naver_value');raw=next((z for z in ev if v7.near(z.get('value'),db)),None);policy=ev[0] if ev else None
  if not ev:reason='raw_missing';detail='원문 파일 또는 정책 기간 계정 없음'
  elif f=='net_income':
   parent=next((z for z in ev if z.get('account_id')=='ifrs-full_ProfitLossAttributableToOwnersOfParent'),None);policy=parent or ev[0]
   reason='CANDIDATE' if policy and not v7.near(db,policy.get('value')) else ('FNGUIDE_ONLY_DIFF' if raw and fg is not None and not v7.near(fg,db) and not v7.near(nv,fg) else 'still_unexplained')
   detail='지배주주 원문과 DB 불일치' if reason=='CANDIDATE' else 'DB=DART 원문·FnGuide 단독 차이' if reason=='FNGUIDE_ONLY_DIFF' else '원문과 외부값의 관계 불명'
  else:
   reason='CANDIDATE' if policy and not v7.near(db,policy.get('value')) else ('FNGUIDE_ONLY_DIFF' if raw and fg is not None and not v7.near(fg,db) and not v7.near(nv,fg) else 'still_unexplained');detail='정책 원문과 DB 불일치' if reason=='CANDIDATE' else 'DB=DART 원문·FnGuide 단독 차이' if reason=='FNGUIDE_ONLY_DIFF' else '원문과 외부값의 관계 불명'
  if reason=='CANDIDATE':
   if not policy or not policy.get('rcept_no'):raise AssertionError('candidate rcept_no missing')
   z=dict(x,reason_code=reason,op='UPDATE',before=db,after=policy['value'],rcept_no=policy['rcept_no'],account_id=policy['account_id'],account_nm=policy['account_nm'],raw_basis=policy.get('raw_basis'),raw_paths=policy.get('paths'),source='dart_raw',as_of='2026-11-06',unit='DART 원문 단위',period_start=f'{y}-01-01',period_end=f'{y}-12-31');cands.append(z)
  elif reason=='FNGUIDE_ONLY_DIFF':
   if not raw or not raw.get('rcept_no'):raise AssertionError('exception rcept_no missing')
   exceptions.append(dict(x,reason_code=reason,approved_basis=APP,exclusion_reason=detail,rcept_no=raw['rcept_no'],account_id=raw['account_id'],raw_basis=raw.get('raw_basis')))
  rows.append(dict(x,reason_code=reason,reason_detail=detail,raw_values=ev,raw_file_paths=meta['paths'],raw_basis=meta['basis'],db_equals_raw=bool(raw)));counts[reason]+=1
 assert sum(counts.values())==len(residual)
 ch=hashlib.sha256(json.dumps(cands,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest();eh=hashlib.sha256(json.dumps(exceptions,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest();assert all(r.get('rcept_no') not in (None,'UNKNOWN') for r in cands+exceptions)
 obj={'mode':'read_only_dry_run','db_writes':0,'kpi_key_file':str(KEY.relative_to(ROOT)),'kpi_cells':len(d['areas']['손익·재무상태']['keys']),'exception_excluded':len(exc),'residual_cells':len(residual),'rows':rows,'candidates_dry_run':cands,'exceptions_dry_run':exceptions,'summary':{'counts':dict(counts),'assert_residual':len(residual),'candidate_hash':ch,'exception_hash':eh,'candidate_cells':len(cands),'new_exception_cells':len(exceptions),'rcept_null_or_unknown':0},'notes':['기존 financial_field_exception 키는 미처리','9xxxxx 제외','A-v7c 예외는 재분류하지 않음']}
 OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');print(json.dumps(obj['summary'],ensure_ascii=False));c.close()
if __name__=='__main__':main()
