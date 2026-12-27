#!/usr/bin/env python3
"""Read-only treatment plan for the 51,350-cell fixed IS/BS KPI gap."""
import argparse,csv,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth

FIELDS={'revenue':('매출','수익'),'operating_profit':('영업이익',),'net_income':('순이익','당기순이익'),'total_assets':('자산총계',),'total_liabilities':('부채총계','부채'),'total_equity':('자본총계','자본'),'operating_cf':('영업활동현금흐름','영업활동으로 인한 현금흐름'),'investing_cf':('투자활동현금흐름','투자활동으로 인한 현금흐름'),'financing_cf':('재무활동현금흐름','재무활동으로 인한 현금흐름')}
def dart_raw(c,code,y,q,fs,field):
    rows=c.execute('''SELECT metric_name,account_nm,value,rcept_no,fs_div,account_id FROM dart_report_items_quarterly
                      WHERE stock_code=? AND fiscal_year=? AND fiscal_quarter=? AND fs_div=?''',(code,y,q,fs)).fetchall()
    keys=FIELDS.get(field,())
    for r in rows:
        text=f'{r[0]} {r[1]}'
        if any(k in text for k in keys): return {'metric_name':r[0],'account_nm':r[1],'value':r[2],'rcept_no':r[3],'fs_div':r[4],'account_id':r[5]}
    return None
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--run-id','--run',dest='run_id',default='field_verif_20261030_205050'); ap.add_argument('--baseline',default='research_outputs/baseline_keys_B20261009.csv'); ap.add_argument('--fields',default='isbs'); ap.add_argument('--output',default='research_outputs/fixed170_treatment_plan_20261030.json'); a=ap.parse_args()
    c=connect_primary_db(readonly=True,timeout=900)
    reit={r[0] for r in c.execute("SELECT stock_code FROM stock_collection_config WHERE (config_key='fs_quirk:fiscal_period' AND config_value LIKE 'REIT%%') OR (config_key='entity_category' AND config_value='reit') UNION SELECT stock_code FROM stock_universe WHERE stock_name LIKE '%%리츠%%'").fetchall()}
    fields=('operating_cf','investing_cf','financing_cf') if a.fields.lower()=='cf' else ('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
    baseline_path=Path(a.baseline)
    if baseline_path.exists():
        with baseline_path.open(newline='',encoding='utf-8') as f:
            base=[(r['stock_code'],int(r['year']),int(r['quarter']),r['report_type'],r['field']) for r in csv.DictReader(f)]
    else:
        base=c.execute("SELECT stock_code,year,quarter,report_type,field FROM financial_field_baseline WHERE baseline_id='B20261009' AND field IN (%s)" % ','.join('?'*len(fields)), fields).fetchall()
    # A measurement run is immutable history; the live table is only the latest materialized run.
    run_table='financial_field_verification_history'
    cur={(r[0],r[1],r[2],r[3],r[4]):r for r in c.execute('SELECT stock_code,year,quarter,report_type,field,db_value,fnguide_value,status,cause,fnguide_source FROM financial_field_verification_history WHERE run_id=%s',(a.run_id,)).fetchall()}
    # The current CF scope is 35,427: nine 104830 annual CFS keys were
    # removed from the re-review scope. Keep them auditable, but do not count
    # them as unresolved cells in the current KPI denominator.
    excluded_scope=[]
    if a.fields.lower()=='cf':
        kept=[]
        for x in base:
            if x[0]=='104830' and x[1] in (2023,2024,2025) and x[2]==0 and x[3]=='CFS':
                excluded_scope.append(tuple(x))
            else: kept.append(x)
        base=kept
    plan=[]
    for b in base:
        k=tuple(b); r=cur.get(k)
        if k[0] in reit: continue
        if r and str(r[7]).startswith('확정'): continue
        code,y,q,fs,field=k; expected=fin_truth.expected_financial_fnguide_basis(code,y,q,fs,field)
        raw=dart_raw(c,code,y,q,fs,field)
        if not r:
            db=fg=status=cause=fgsrc=None
        else:
            db,fg,status,cause,fgsrc=r[5:]
        if expected is not None and db is not None and abs(float(db)-float(expected))<=2_000_000:
            action='(b) 설명된 예외 등록 후보' if fg is not None and abs(float(fg)-float(expected))>2_000_000 else '(c) 판단 불가'
            reason='DB=fin_truth 기대값; FnGuide 차이' if action.startswith('(b)') else 'DB·기대값 일치이나 외부 근거 부족'
        elif expected is not None and db is not None and abs(float(db)-float(expected))>2_000_000:
            try: guard_ok=bool(fin_truth.guard_fx_write(code,y,q,fs,field,expected,mode='strict'))
            except Exception: guard_ok=False
            action='(a) DB 오류 → 정정 후보' if guard_ok else '(c) 판단 불가'
            reason='scale_guard 통과' if guard_ok else 'scale_guard 불통과'
        else:
            action='(c) 판단 불가'; reason='fin_truth 기대값 또는 DB 없음'
        plan.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'db_value':db,'fnguide_value':fg,'dart_raw':raw,'fin_truth_expected':expected,'cause':cause,'fnguide_source':fgsrc,'action':action,'reason':reason})
    existing={tuple(r[:5]):r[5] for r in c.execute("SELECT stock_code,year,quarter,report_type,field,reason_code FROM financial_field_exception WHERE reason_code IN ('FNGUIDE_TOTAL_BASIS','FNGUIDE_ONLY_DIFF','FNGUIDE_CF_RECLASS')").fetchall()}
    b=[x for x in plan if x['action'].startswith('(b)')]
    for x in b:
        x['exception_type']=existing.get((x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']),'FINTRUTH_EXPECTED_FG_DEFINITION_MISMATCH')
        if x['exception_type']=='FINTRUTH_EXPECTED_FG_DEFINITION_MISMATCH': x['exception_definition']='DB=fin_truth policy expectation, FnGuide differs; definition/basis evidence is not covered by existing D-1 codes.'
    for x in plan:
        if x['action'].startswith('(c)'):
            x['needed_evidence']='원문 재수집' if x['dart_raw'] is None and x['fin_truth_expected'] is None else 'FG 재수집' if x['fnguide_value'] is None else '정책 결정'
    counts=Counter(x['action'] for x in plan); confirmed=len(base)-len(plan)
    a_cells=[x for x in plan if x['action'].startswith('(a)')]
    out={'read_only':True,'db_writes':0,'run_id':a.run_id,'run_source_table':run_table,'baseline_path':str(baseline_path),'source_baseline_rows':len(base)+len(excluded_scope),'fixed_denominator':len(base),'excluded_scope_keys':[list(x) for x in excluded_scope],'missing_verification_rows':sum(1 for k in [tuple(x) for x in base] if k not in cur),'cells':plan,'action_counts':dict(counts),'b_type_counts':dict(Counter(x['exception_type'] for x in b)),'b_type_examples':{k:[x for x in b if x['exception_type']==k][:2] for k in sorted(set(x['exception_type'] for x in b))},'a_dry_run':{'cells':a_cells,'backup_rows':len(a_cells),'data_fix_log_rows':len(a_cells),'readback_rows':len(a_cells),'apply':False},'projected_confirmed_if_a_b_done':confirmed+counts.get('(a) DB 오류 → 정정 후보',0)+counts.get('(b) 설명된 예외 등록 후보',0),'projected_rate_if_a_b_done':round(100*(confirmed+counts.get('(a) DB 오류 → 정정 후보',0)+counts.get('(b) 설명된 예외 등록 후보',0))/len(base),6)}
    Path(a.output).write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str),encoding='utf-8'); print(json.dumps({'output':a.output,'cells':len(plan),'action_counts':dict(counts),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
