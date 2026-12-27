"""C-109 read-only diagnosis of rule-on CapEx NULLs."""
from __future__ import annotations
import gzip, json, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fin_truth import select_capex_with_cip_period
SRC=ROOT/'research_outputs/sessionA_capex_rule_on_v5_20261109.json'
OUT=ROOT/'research_outputs/sessionC_capex_rule_on_none_audit_20261109.json'
def load(path):
    try:
        with gzip.open(path,'rt',encoding='utf-8') as f: d=json.load(f)
        return d if isinstance(d,list) else d.get('rows',d.get('data',[]))
    except Exception: return None
def main():
    src=json.loads(SRC.read_text())
    targets=[r for r in src['rows'] if r.get('classification')=='other_existing_hold' and r.get('on_value') is None]
    out=[]
    for r in targets:
        code,y,q,fs,_=r['key']; paths=r['raw_paths']
        current=load(paths[0]); prior=load(paths[1]) if len(paths)>1 else None
        cf=[x for x in (current or []) if x.get('sj_div') in (None,'CF')]
        tokens=('취득','PurchaseOfProperty','유형자산','건설중','기계장치','비품','시설장치','차량운반구','공구')
        accounts=[{'account_id':x.get('account_id'),'account_nm':x.get('account_nm'),'thstrm_amount':x.get('thstrm_amount')} for x in cf if any(t in str(x.get('account_nm','')) or t in str(x.get('account_id','')) for t in tokens)]
        off=select_capex_with_cip_period(current or [],prior,quarter=q,allow_cip_addon=False,allow_capitalized_borrowing_cost=False) if current is not None else None
        on=select_capex_with_cip_period(current or [],prior,quarter=q,allow_cip_addon=True,allow_capitalized_borrowing_cost=True) if current is not None else None
        if current is None or (len(paths)>1 and prior is None): reason='② 필요한 기간 보고서 원문 누락'
        elif not accounts: reason='① 허용 계정 없음/계정명 변형'
        elif off is None and on is None:
            vals=[]
            for a in accounts:
                v=a.get('thstrm_amount')
                try: vals.append(float(str(v).replace(',','')) if v not in (None,'') else None)
                except Exception: vals.append(None)
            reason='④ 음수/0으로 제외' if vals and all(v is None or v <= 0 for v in vals) else '③ 합계·선택 계정 값 비어 있음'
        else: reason='⑤ 기타: 운영 함수 결과와 후보 메타 불일치'
        out.append({'key':r['key'],'raw_paths':paths,'raw_present':r.get('raw_present'),'accounts':accounts,'off_value':off,'on_value':on,'db_value':r.get('db_value'),'fnguide_value':r.get('fnguide_value'),'reason_class':reason,'function_lines':'fin_truth.py:27-146, 158-186','allow_flags':{'off':'allow_cip_addon=False, allow_capitalized_borrowing_cost=False','on':'allow_cip_addon=True, allow_capitalized_borrowing_cost=True'}})
    counts={k:sum(x['reason_class'].startswith(k) for x in out) for k in ('①','②','③','④','⑤')}
    obj={'read_only':True,'db_writes':0,'source':str(SRC),'target_count':len(out),'counts':counts,'rows':out,'simulation_candidate_count':0,'generated_at':datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'target_count':len(out),'counts':counts},ensure_ascii=False))
if __name__=='__main__': main()
