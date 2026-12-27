"""A-106 read-only rebase and CapEx residual inventory."""
import gzip, hashlib, json
import sys
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
def keyof(x): return (str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x['field']))
def main():
    v5=json.loads((OUT/'kpi_residual_keys_v5_20261108.json').read_text())
    req=json.loads((OUT/'sessionA_source_inconsistent36_request_20261108.json').read_text())
    chk=json.loads((OUT/'session1_capex_source_inconsistent36_20261108.json').read_text())
    reqidx={keyof(x['key']):x for x in req['requests']}
    no_rect={keyof(x['key']) for x in chk['results'] if x.get('status')=='NO_RECTIFICATION'}
    # v4 artifact is retained only to identify the three removed keys.
    v4=json.loads((OUT/'sessionA_unverifiable_source_inconsistent_20261108.json').read_text())
    old={keyof(x) for x in v4['registration_targets']}
    new={keyof(x) for x in v5['rows']}
    targets=[]
    for x in req['requests']:
        k=keyof(x['key'])
        if k not in new or k not in no_rect: continue
        ev=x['inconsistency']; paths=ev.get('raw_paths',[]); rcepts=[]
        for p in paths:
            try:
                rcepts += [str(z.get('rcept_no')) for z in json.loads(gzip.open(p,'rt',encoding='utf-8').read()) if z.get('rcept_no')]
            except Exception: pass
        targets.append({**x['key'],'reason_code':'UNVERIFIABLE_SOURCE_INCONSISTENT','evidence':{'raw_paths':paths,'rcept_nos':sorted(set(rcepts)),'period_values':ev.get('raw_period_values',{}),'inconsistency_type':ev.get('description',''),'correction_filing_check':{'queried_at':'2026-11-08','endpoint':'DART list.json','result_count':0,'result':'NO_RECTIFICATION'},'db_value':ev.get('db_value'),'fnguide_value':ev.get('fnguide_value')},'approved_basis':'사용자 결정 2026-11-08','approval_ref':'unverifiable_srcincon_20261108_v1'})
    raw=json.dumps(targets,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
    h=hashlib.sha256(raw).hexdigest()
    out={'read_only':True,'db_writes':0,'basis_file':'research_outputs/kpi_residual_keys_v5_20261108.json','basis_key_sha256':v5['key_sha256'],'basis_file_sha256':v5['file_sha256'],'input_count':36,'official_residual_intersection':len(targets),'removed_from_prior_registration':sorted(old-new),'removed_status_note':'현재 잔여 밖 키는 확정 또는 기존 예외 상태로 확인 대상; 검증 불가로 재등록하지 않음','registration_targets':targets,'registration_hash':h}
    (OUT/'sessionA_unverifiable_source_inconsistent_v5_20261108.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    c=connect_primary_db(readonly=True)
    removed_status=[]
    for k in sorted(old-new):
        row=c.execute('SELECT status,cause,run_id FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s',k).fetchone()
        removed_status.append({'key':list(k),'verification':None if row is None else {'status':row[0],'cause':row[1],'run_id':row[2]}})
    out['removed_status']=removed_status
    (OUT/'sessionA_unverifiable_source_inconsistent_v5_20261108.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    cap=[x for x in v5['rows'] if x['area']=='CapEx']
    rows=[]; counts={'db_null':0,'db_value':0,'raw_file_missing':0,'raw_present':0,'account_not_disclosed':0,'fnguide_definition_difference':0,'rule_target':0,'other':0}
    for x in cap:
        table='cash_flow_data'; field='capex'; r=c.execute('SELECT id,capex FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id DESC LIMIT 1',(x['stock_code'],x['year'],x['quarter'],x['report_type'])).fetchone()
        dbv=None if not r else r[1]; counts['db_null' if dbv is None else 'db_value']+=1
        paths=[]
        for code in (0,1,2,3):
            p=ROOT.parent/'data_raw'/'dart_fnltt'/str(x['stock_code'])/f'{x["year"]}_{code}_{x["report_type"]}.json.gz'
            if p.exists(): paths.append(str(p))
        if paths: counts['raw_present']+=1
        else: counts['raw_file_missing']+=1
        cls='raw_file_missing' if not paths else ('db_null' if dbv is None else 'db_value')
        if paths:
            any_ppe=False
            for p in paths:
                try:
                    for z in json.loads(gzip.open(p,'rt',encoding='utf-8').read()):
                        if z.get('sj_div')=='CF' and ('PropertyPlantAndEquipment' in str(z.get('account_id')) or '유형자산' in str(z.get('account_nm'))): any_ppe=True
                except Exception: pass
            if not any_ppe: counts['account_not_disclosed']+=1; cls='account_not_disclosed'
        rows.append({'key':x,'row_id':None if not r else int(r[0]),'db_value':dbv,'raw_paths':paths,'classification':cls,'source_note':'v5 annual CapEx residual; detailed option/rule attribution requires the corresponding operational calculation artifact'})
    counts['sum_assert']=sum(counts[k] for k in ('db_null','db_value'))
    capout={'read_only':True,'db_writes':0,'basis_file':'research_outputs/kpi_residual_keys_v5_20261108.json','basis_key_sha256':v5['key_sha256'],'counts':counts,'rows':rows}
    (OUT/'sessionA_capex_residual_v5_inventory_20261108.json').write_text(json.dumps(capout,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'source_inconsistent':{'planned_rows':len(targets),'registration_hash':h,'removed':out['removed_from_prior_registration']},'capex_counts':counts},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
