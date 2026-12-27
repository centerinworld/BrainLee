"""Recheck only v7 candidates with strict parent-NI and sign rules."""
import gzip,json,sys,hashlib
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from db_compat import connect_primary_db
import sessionA_isbs_unresolved_20261106_v7 as v7

INP=ROOT/'research_outputs/sessionA_isbs_v7_20261106.json';OUT=ROOT/'research_outputs/sessionA_isbs_v8_20261106.json'
PARENT_NAMES=('지배기업 소유주','지배주주 귀속','지배기업의 소유주','owners of parent','ownersofparent')
NONCONTROL_NAMES=('비지배','non-controlling','noncontrolling')
def all_rows(paths):
 out=[]
 for p in paths:
  try: out += json.loads(gzip.decompress(Path(p).read_bytes()))
  except Exception: pass
 return out
def parent_candidates(rows):
 direct=[r for r in rows if r.get('account_id')=='ifrs-full_ProfitLossAttributableToOwnersOfParent']
 named=[r for r in rows if any(s in str(r.get('account_nm','')).lower() for s in PARENT_NAMES)]
 return direct or named
def raw_num(r):
 for col in ('thstrm_q_amount','thstrm_amount','thstrm_add_amount'):
  v=v7.num(r.get(col))
  if v is not None:return v,col
 return None,None
def account_value(code,y,q,fs,account_id,field):
    def pick(rows, col):
        for r in rows:
            if r.get('account_id')==account_id:return v7.num(r.get(col)),r
        return None,None
    if q==0:
        cur,_=v7.load(code,y,0,fs); nxt,_=v7.load(code,y+1,0,fs)
        v,r=pick(nxt or [],'frmtrm_amount')
        if v is None:v,r=pick(cur or [],'thstrm_amount')
        return v,r
    if q==4:
        av,ar=account_value(code,y,0,fs,account_id,field); q3,_=v7.load(code,y,3,fs); qv,qr=pick(q3 or [],'thstrm_add_amount')
        return (av-qv if av is not None and qv is not None else None),ar
    cur,_=v7.load(code,y,q,fs); v,r=pick(cur or [],'thstrm_amount'); return v,r
def main():
 d=json.loads(INP.read_text()); cand=d['candidates_dry_run']; out=[]; counts=Counter()
 for x in cand:
  paths=x.get('raw_paths') or x.get('raw_file_paths') or []
  raw=all_rows(paths); f=x['field']; evidence=[]; status='parent_not_found'; after=None; sign_rule=None
  if f=='net_income':
   pr=parent_candidates(raw); total=[r for r in raw if r.get('account_id')=='ifrs-full_ProfitLoss' or str(r.get('account_nm','')) in ('당기순이익','분기순이익','순이익','순손실','분기순손실')]
   non=[r for r in raw if any(s in str(r.get('account_nm','')).lower() for s in NONCONTROL_NAMES)]
   for r in pr:
    val,src=account_value(x['stock_code'],int(x['year']),int(x['quarter']),x['report_type'],r.get('account_id'),'net_income'); col='frmtrm_amount' if int(x['quarter'])==0 else ('thstrm_add_amount' if int(x['quarter'])==4 else 'thstrm_amount'); evidence.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'value':val,'column':col,'rcept_no':(src or r).get('rcept_no'),'report_code':(src or r).get('reprt_code') or (src or r).get('report_code')})
    if val is not None: after=val; status='parent_found'
   if status!='parent_found' and total and not non: 
    val,col=raw_num(total[0]); after=val; status='total_allowed_no_noncontrol'; evidence.append({'account_id':total[0].get('account_id'),'account_nm':total[0].get('account_nm'),'value':val,'column':col})
   if after is not None:
    names=' '.join(str(r.get('account_nm','')) for r in pr+total).lower()
    if any(s in names for s in ('순손실','손실')) and after>0:
     fg=x.get('fnguide_value');nv=x.get('naver_value')
     if (fg is not None and fg<0) or (nv is not None and nv<0): after=-after; sign_rule='loss_label_positive_amount_and_external_negative -> negate'
     else: sign_rule='loss_label_positive_amount; external sign unavailable'
    else: sign_rule='no sign inversion'
  else:
   # Non-NI candidates keep the v7 raw value; only the NI account-selection
   # defect is re-opened in this pass.
   after=x.get('after');status='non_ni_candidate';sign_rule='not_applicable';evidence=x.get('raw_values',[])
  newreason='CANDIDATE' if status in ('parent_found','total_allowed_no_noncontrol','non_ni_candidate') and after is not None else 'still_unexplained'
  rec=dict(x,after=after,reason_code=newreason,parent_status=status,sign_rule=sign_rule,raw_evidence=evidence,source='dart_raw',db_writes=0)
  out.append(rec);counts[newreason]+=1
 obj={'mode':'read_only_dry_run','db_writes':0,'input_candidates':len(cand),'rows':out,'summary':{'counts':dict(counts),'assert_input':len(cand),'candidate_hash':hashlib.sha256(json.dumps([r for r in out if r['reason_code']=='CANDIDATE'],ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(),'exception_141_untouched':True},'notes':['v7 정정 후보만 재검증','예외 141칸 재분류·변경 없음','still_unexplained/raw_missing 모집단 영향은 없음(후보 재검증 전용)']}
 OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');print(json.dumps(obj['summary'],ensure_ascii=False))
if __name__=='__main__':main()
