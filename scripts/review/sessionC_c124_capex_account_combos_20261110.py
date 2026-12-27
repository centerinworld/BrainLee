"""C-124: account-subset comparison only; policy/DB/FnGuide values are fixed inputs."""
import gzip, hashlib, itertools, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'research_outputs/sessionC_c124_capex_account_combos_20261110.json'
SOURCES=[('research_outputs/sessionF_f29_capex_expected_krw_recalc_20261110.json','③ 모두 불일치'),('research_outputs/sessionF_f26_capex_policy_recalc_20261110.json','② 정책값과 DB 일치·FnGuide만 다름')]
EXCLUDE=('처분','매각','조정','순증감','금융','차입','자기주식','Proceeds','Sales','Disposition','Adjustments','IncreaseDecrease')

def load(p):
    if not p.exists(): return None
    with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)
def amount(x):
    try:return float(str(x).replace(',','')) if x not in (None,'') else None
    except ValueError:return None
def path(code,y,q,fs):return ROOT.parent/'data_raw/dart_fnltt'/str(code)/f'{y}_{q}_{fs}.json.gz'
def accounts(paths):
    by={}; excluded=[]
    for p in paths:
        raw=load(Path(p))
        if raw is None: continue
        for r in raw:
            if r.get('sj_div') not in (None,'CF'):continue
            nm=str(r.get('account_nm') or ''); aid=str(r.get('account_id') or '')
            if not ('취득' in nm or '증가' in nm or 'Purchase' in aid or 'Increase' in aid):continue
            rec={k:r.get(k) for k in ('account_id','account_nm','thstrm_amount','currency','rcept_no')}; rec['path']=str(p)
            if any(t in nm or t in aid for t in EXCLUDE):excluded.append(rec)
            else: by.setdefault((aid,nm),[]).append(rec)
    return by,excluded
def main():
    rows=[]
    for f,cls in SOURCES:
        d=json.loads((ROOT/f).read_text())
        rows += [r for r in d['rows'] if r.get('classification')==cls]
    assert len(rows)==23
    out=[]
    for r in rows:
        code,y,q,fs=r['stock_code'],r['year'],r['quarter'],r['report_type']
        paths=[path(code,y,0 if q==0 else q,fs)]
        if q in (2,3):paths.append(path(code,y,q-1,fs))
        if q==4:paths.append(path(code,y,3,fs))
        by,excluded=accounts(paths); candidates=[]
        for key,vals in by.items():
            nums=[amount(v['thstrm_amount']) for v in vals]; nums=[n for n in nums if n is not None]
            if not nums:continue
            # Current-period account value; for q2/q3/q4 use current minus prior by path order.
            val=nums[0] if q==0 or q==1 else nums[0] - (nums[1] if len(nums)>1 else 0)
            candidates.append({'account_id':key[0],'account_nm':key[1],'amount':val,'source_rows':vals})
        delta=float(r['fnguide_value'])-float(r['policy_value'])
        combos=[]
        for n in range(1,min(4,len(candidates))+1):
            for idxs in itertools.combinations(range(len(candidates)),n):
                for signs in itertools.product((1,-1),repeat=n):
                    total=sum(signs[j]*candidates[i]['amount'] for j,i in enumerate(idxs))
                    if abs(total-delta)<=2_000_000:
                        combos.append({'items':[{'account_id':candidates[i]['account_id'],'account_nm':candidates[i]['account_nm'],'amount':candidates[i]['amount'],'sign':signs[j],'source_rows':candidates[i]['source_rows']} for j,i in enumerate(idxs)],'adjustment':total,'target_delta':delta})
        out.append({'key':[code,y,q,fs,'capex'],'db_value':r.get('db_value'),'policy_value':r.get('policy_value'),'fnguide_value':r.get('fnguide_value'),'difference_fnguide_minus_policy':delta,'raw_paths':[str(p) for p in paths],'raw_exists':[p.exists() for p in paths],'candidate_accounts':candidates,'excluded_accounts':excluded,'reproduction_combinations':combos,'status':'reproduced' if combos else '재현 불가','fx_note':'9xxxxx 종목은 원문 통화·환율 기준 확인 대상; 이 산출물은 정책 판단을 하지 않음.' if str(code).startswith('9') else None})
    counts={}
    for r in out:counts[r['status']]=counts.get(r['status'],0)+1
    assert len(out)==23 and sum(counts.values())==23
    doc={'task':'C-124','read_only':True,'db_access':False,'api_calls':0,'fixed_inputs':SOURCES,'input_count':len(out),'classification_counts':counts,'rows':out,'candidate_file':None,'approval_request':None}
    doc['result_hash']=hashlib.sha256(json.dumps(out,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest();OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'count':len(out),'counts':counts,'result_hash':doc['result_hash'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
