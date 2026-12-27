"""D-1 exception format and TOTAL_BASIS recheck; read-only."""
import json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
INP=ROOT/'research_outputs/sessionA_isbs_v7_20261106.json'; OUT=ROOT/'research_outputs/sessionA_isbs_v7b_20261106.json'
APPROVED='D-1 조건부 승인(사용자 10-09)'
def ok(a,b):
    if a is None or b is None:return False
    d=abs(float(a)-float(b)); return d<=2_000_000 or d/max(abs(float(b)),1)<=0.005
def main():
    d=json.loads(INP.read_text()); old=[r for r in d['exception_dry_run'] if r['reason_code'] in ('FNGUIDE_TOTAL_BASIS','FNGUIDE_ONLY_DIFF')]
    total=[r for r in old if r['reason_code']=='FNGUIDE_TOTAL_BASIS']; only=[r for r in old if r['reason_code']=='FNGUIDE_ONLY_DIFF']; kept=[]; moved=[]; excluded=[]
    for r in total:
        vals=[z for z in r.get('raw_values',[]) if z.get('account_id')=='ifrs-full_ProfitLoss']
        tv=vals[0].get('value') if vals else None; parent=next((z for z in r.get('raw_values',[]) if z.get('account_id')=='ifrs-full_ProfitLossAttributableToOwnersOfParent'),None); pv=parent.get('value') if parent else None
        base={'stock_code':r['stock_code'],'year':r['year'],'quarter':r['quarter'],'report_type':r['report_type'],'field':r['field'],'db_value':r.get('db_value'),'fnguide_value':r.get('fnguide_value'),'naver_value':r.get('naver_value'),'raw_total_value':tv,'raw_parent_value':pv,'rcept_no':(vals[0] if vals else parent or {}).get('rcept_no'),'account_id':(vals[0] if vals else parent or {}).get('account_id'),'raw_basis':r.get('raw_basis'),'approved_basis':APPROVED,'tolerance':{'absolute_krw':2000000,'relative':0.005}}
        if ok(r.get('fnguide_value'),tv): base['reason_code']='FNGUIDE_TOTAL_BASIS'; kept.append(base)
        elif r.get('db_value') is not None and pv is not None and abs(float(r['db_value'])-float(pv))<=2_000_000 and (r.get('naver_value') is None or not ok(r.get('naver_value'),r.get('fnguide_value'))): base['reason_code']='FNGUIDE_ONLY_DIFF'; moved.append(base); kept.append(base)
        else: base['reason_code']='EXCLUDED_TOTAL_BASIS_MISMATCH'; excluded.append(base)
    for r in only:
        raw=next((z for z in r.get('raw_values',[]) if ok(z.get('value'),r.get('db_value'))),None)
        kept.append({'stock_code':r['stock_code'],'year':r['year'],'quarter':r['quarter'],'report_type':r['report_type'],'field':r['field'],'db_value':r.get('db_value'),'fnguide_value':r.get('fnguide_value'),'naver_value':r.get('naver_value'),'raw_value':raw.get('value') if raw else None,'rcept_no':raw.get('rcept_no') if raw else None,'account_id':raw.get('account_id') if raw else None,'raw_basis':r.get('raw_basis'),'reason_code':'FNGUIDE_ONLY_DIFF','approved_basis':APPROVED,'tolerance':{'absolute_krw':2000000,'relative':0.005}})
    counts={'old_total_basis':len(total),'old_only_diff':len(only),'new_total_basis':sum(x['reason_code']=='FNGUIDE_TOTAL_BASIS' for x in kept),'new_only_diff':sum(x['reason_code']=='FNGUIDE_ONLY_DIFF' for x in kept),'moved_total_to_only':len(moved),'excluded_total_mismatch':len(excluded)}
    eh=hashlib.sha256(json.dumps(kept,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    obj={'mode':'read_only_dry_run','db_writes':0,'source':str(INP.relative_to(ROOT)),'exceptions_dry_run':kept,'excluded':excluded,'summary':{'counts':counts,'exception_hash':eh,'exception_cells':len(kept),'assert_source_total_basis':23,'approved_basis':APPROVED},'notes':['v7 파일 불변','D-1 approved_basis 형식 적용','원장·예외 테이블 쓰기 0']}
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); print(json.dumps(obj['summary'],ensure_ascii=False))
if __name__=='__main__':main()
