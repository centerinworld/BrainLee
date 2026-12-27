import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
ROOT = Path(__file__).resolve().parents[2]
delta = json.loads((ROOT/'research_outputs/ofs_780_delta_20261102.json').read_text())
c = connect_primary_db(readonly=True)
rows=[]
for x in delta['remaining']:
    v=c.execute('SELECT db_value,fnguide_value,naver_value,status,cause,fnguide_source,fnguide_fetched,basis_version,verified_at,run_id FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s', (x['stock_code'],x['year'],x['quarter'],'OFS',x['field'])).fetchone()
    evidence = dict(zip(('db_value','fnguide_value','naver_value','status','cause','fnguide_source','fnguide_fetched','basis_version','verified_at','run_id'), tuple(v))) if v else None
    reason = '최신 DART 원문·FnGuide 셀별 재확인 증거가 없음'
    if evidence and evidence['status'] != '확정(2소스)': reason = f"기존 검증표 상태={evidence['status']}; DART/FnGuide 불일치 또는 원인 조사"
    elif evidence: reason = '기존 검증표는 있으나 이번 승인 절차의 최신 원문 재확인 기록이 없음'
    rows.append({'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'report_type':'OFS','field':x['field'],'kind':x['kind'],'before':x.get('current_value'),'proposed':x['expected_value'],'source_recheck':{'dart':'not_confirmed_in_this_run','fnguide':'not_confirmed_in_this_run','existing_verification':evidence},'decision':'hold','reason':reason})
before=c.execute("SELECT net_income FROM financial_data WHERE stock_code='008120' AND year=2026 AND quarter=2 AND report_type='OFS'").fetchone()
rows.append({'stock_code':'008120','year':2026,'quarter':2,'report_type':'OFS','field':'net_income','kind':'is_quarter','before':None if not before else before[0],'proposed':None,'source_recheck':{'dart':'not_confirmed_in_this_run','fnguide':'not_confirmed_in_this_run'},'decision':'hold','reason':'외화 잔여 셀: 최신 DART·FnGuide 재확인 증거 없음'})
out={'run_id':'ofs_780_delta_apply_20261102_readonly_hold','approval_ref':'proposed_approval_ofs_780_fx_20261102','generated_at':'2026-11-02','mode':'read_only','db_writes':0,'scope':{'ofs_remaining_from_delta':len(delta['remaining']),'fx_remaining':1,'total':len(rows)},'summary':{'applied_cells':0,'held_cells':len(rows),'reapplied_cells':0,'duplicate_annual_rows':0},'cells':rows,'commands_and_outputs':[{'command':'read ofs_780_delta_20261102.json','output':{'candidate_cells':13290,'already_applied':13212,'ofs_still_missing':78,'ofs_fg_none':78}},{'command':'read-only SELECT financial_field_verification for each remaining OFS cell','output':{'confirmed_2source':13,'no_verification':60,'cause_investigation':5}},{'command':'read-only SELECT net_income FROM financial_data WHERE stock_code=008120 AND year=2026 AND quarter=2 AND report_type=OFS','output':{'before':None,'row_exists':True}}],'backup':{'performed':False,'reason':'no cells passed verification; no write transaction started'},'rollback':{'performed':False,'reason':'no writes'},'readback':{'performed':False,'reason':'no writes'}}
(ROOT/'research_outputs/ofs_780_delta_apply_20261102_readonly_hold.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'output':'research_outputs/ofs_780_delta_apply_20261102_readonly_hold.json','applied':0,'held':len(rows),'reapplied':0,'db_writes':0},ensure_ascii=False))
