"""Build the A-101 NULL-only FnGuide D&A fill plan; never writes the DB."""
import json, hashlib, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db

ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'
SRC=OUT/'kpi_unresolved_keys_field_verif_20261108_063719.json'
def h(rows): return hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
def main():
    keys=json.loads(SRC.read_text())['areas']['감가상각']['keys']
    c=connect_primary_db(readonly=True); cand=[]; held=[]; counts={'input':len(keys),'candidate':0,'row_missing':0,'snapshot_missing':0,'snapshot_value_missing':0,'non_null_guard':0,'apply_whitelist_hold':0}
    for k in keys:
        table='cash_flow_data' if k['field'] in ('depreciation','depreciation_q') else 'financial_data'
        col=k['field']
        row=c.execute(f'SELECT id,{col} FROM {table} WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id DESC LIMIT 1',(k['stock_code'],k['year'],k['quarter'],k['report_type'])).fetchone()
        if not row: counts['row_missing']+=1; continue
        if row[1] is not None: counts['non_null_guard']+=1; continue
        snaps=c.execute('SELECT id,fetched_at,source_url,raw_data_json FROM financial_source_snapshot WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY fetched_at DESC NULLS LAST,id DESC',(k['stock_code'],k['year'],k['quarter'],k['report_type'])).fetchall()
        chosen=None; value=None
        for s in snaps:
            obj=s[3] if isinstance(s[3],dict) else json.loads(s[3]) if s[3] else {}
            # Snapshot values are 3M for *_q and annual/YTD for the non-q target.
            keys2=['depreciation_q','depreciation_amortization','depreciation'] if k['field'] in ('depreciation_q','depreciation') else ['depreciation_amortization','depreciation_q','depreciation']
            for kk in keys2:
                if obj.get(kk) is not None:
                    chosen=s;value=float(obj[kk]);break
            if chosen: break
        if not chosen: counts['snapshot_missing' if not snaps else 'snapshot_value_missing']+=1; continue
        x={'row_id':int(row[0]),'table':table,'field':col,'op':'UPDATE','stock_code':k['stock_code'],'year':k['year'],'quarter':k['quarter'],'report_type':k['report_type'],'before':None,'after':value,'source':'fnguide_direct_da_fill_20261108','as_of':str(chosen[1]),'rcept_no':'SNAPSHOT','snapshot_id':int(chosen[0]),'snapshot_source_url':chosen[2],'evidence':{'policy':'user_approved_20261029_da_fnguide_direct','snapshot_row_id':int(chosen[0]),'fetched_at':str(chosen[1]),'period_basis':'3M' if col=='depreciation_q' else 'annual_or_ytd'}}
        cand.append(x)
    counts['candidate']=len(cand)
    sample=[]
    for x in cand[:5]:
        s=c.execute('SELECT raw_data_json FROM financial_source_snapshot WHERE id=%s',(x['snapshot_id'],)).fetchone()
        obj=s[0] if isinstance(s[0],dict) else json.loads(s[0])
        rawv=obj.get('depreciation_q') if x['field']=='depreciation_q' else obj.get('depreciation',obj.get('depreciation_amortization',obj.get('depreciation_q')))
        sample.append({'row_id':x['row_id'],'field':x['field'],'snapshot_id':x['snapshot_id'],'fetched_at':x['as_of'],'after':x['after'],'raw_recheck':rawv,'recheck_equal':rawv is not None and abs(float(rawv)-float(x['after']))<0.01,'period_rule':'quarter=depreciation_q; annual=depreciation'})
    ch=h(cand);doc={'read_only':True,'db_writes':0,'source_run':'field_verif_20261108_063719','source_file':str(SRC),'source_file_sha256':hashlib.sha256(SRC.read_bytes()).hexdigest(),'counts':counts,'summary':{'candidate_hash':ch},'snapshot_recheck_sample_5':sample,'candidates':cand,'held_rows':held}
    (OUT/'da_null_fill_20261108.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n')
    for name, subset in (
        ('da_null_fill_cf_20261108.json', [x for x in cand if x['table']=='cash_flow_data' and x['field']=='depreciation']),
        ('da_null_fill_fd_20261108.json', [x for x in cand if x['table']=='financial_data' and x['field']=='depreciation_amortization']),
    ):
        split_hash=h(subset)
        split={'read_only':True,'db_writes':0,'source_run':doc['source_run'],'source_file':doc['source_file'],'source_file_sha256':doc['source_file_sha256'],'counts':{'planned_cells':len(subset)},'summary':{'candidate_hash':split_hash},'candidate_hash':split_hash,'candidates':subset}
        (OUT/name).write_text(json.dumps(split,ensure_ascii=False,indent=2)+'\n')
    cap=json.loads((OUT/'sessionA_capex_xbrl14_20261108.json').read_text())
    cap078=[r for r in cap['rows'] if r['key']['stock_code']=='078930']
    final={'read_only':True,'db_writes':0,'da_null_fill_plan':doc,'code_evidence':{'fnguide_extraction':'collectors/fnguide_financial_collector.py:793,821,845,868','cashflow_write':'collectors/fnguide_financial_collector.py:1061-1115','candidate_builder':'scripts/review/build_sessionC_da_fnguide_v8_20261106.py:43-67','apply_whitelist':'scripts/review/apply_cell_fixes.py:8 (financial_data.depreciation_amortization added)'},'capex_078930_reclass':{'classification':'원인 미상','reason':'기존 산출물의 단위/스케일 단정은 취소; 4칸의 원문 계정 줄을 별도 재대조해야 함','rows':cap078}}
    (OUT/'sessionA_da_null_fill_20261108.json').write_text(json.dumps(final,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'counts':counts,'candidate_hash':ch,'output':str(OUT/'da_null_fill_20261108.json')},ensure_ascii=False,indent=2))
if __name__=='__main__': main()
